"""Worker du pipeline : consomme la queue SQS, analyse le fichier S3, écrit le résultat dans DynamoDB.

Contrat : voir docs/CONTRAT.md (source de vérité partagée avec l'API).
"""

import hashlib
import json
import logging
import os
import signal
import time
from datetime import UTC, datetime

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from prometheus_client import Counter, Histogram, start_http_server

BUCKET_NAME = os.environ.get("BUCKET_NAME", "uploads")
QUEUE_NAME = os.environ.get("QUEUE_NAME", "jobs")
TABLE_NAME = os.environ.get("TABLE_NAME", "results")
METRICS_PORT = int(os.environ.get("METRICS_PORT", "9100"))
SECRETS_DIR = os.environ.get("SECRETS_DIR", "/run/secrets")

logging.basicConfig(level=logging.INFO, format="%(asctime)s worker %(levelname)s %(message)s")
log = logging.getLogger("worker")

JOBS_PROCESSED = Counter("jobs_processed_total", "Jobs traités avec succès (item DONE écrit)")
JOBS_FAILED = Counter("jobs_failed_total", "Tentatives en échec (item FAILED, ou message renvoyé vers retry/DLQ)")
PROCESSING_SECONDS = Histogram("job_processing_seconds", "Durée de traitement d'un message SQS, en secondes")


class PermanentError(Exception):
    """Erreur définitive (fichier absent...) : inutile de réessayer le message."""


running = True


def stop(signum, _frame):
    """SIGTERM (docker stop, rolling update) : on finit le message en cours puis on sort."""
    global running
    log.info("signal %s reçu, arrêt après le message en cours", signum)
    running = False


def read_secret(name, env_var):
    """Lit un Docker secret (/run/secrets/<name>), sinon la variable d'environnement."""
    try:
        with open(os.path.join(SECRETS_DIR, name), encoding="utf-8") as f:
            return f.read().strip()
    except FileNotFoundError:
        return os.environ.get(env_var)


def aws(service, kind="client"):
    """Crée un client (ou une ressource) boto3 pointant vers Floci."""
    factory = boto3.client if kind == "client" else boto3.resource
    return factory(
        service,
        endpoint_url=os.environ.get("AWS_ENDPOINT_URL"),
        region_name=os.environ.get("AWS_DEFAULT_REGION", "us-east-1"),
        aws_access_key_id=read_secret("aws_access_key_id", "AWS_ACCESS_KEY_ID"),
        aws_secret_access_key=read_secret("aws_secret_access_key", "AWS_SECRET_ACCESS_KEY"),
        config=Config(connect_timeout=2, read_timeout=15, retries={"max_attempts": 2}),
    )


def compute_stats(data):
    """Calcule les statistiques du contrat pour le contenu `data` (bytes)."""
    # errors="replace" : un fichier binaire ou mal encodé ne fait jamais planter le worker
    text = data.decode("utf-8", errors="replace")
    return {
        "lines": len(text.splitlines()),
        "words": len(text.split()),
        "bytes": len(data),  # taille réelle du fichier, pas du texte décodé
        "sha256": hashlib.sha256(data).hexdigest(),  # calculée sur les octets bruts : preuve d'intégrité
    }


def process(body, s3, table):
    """Traite un message SQS. Lève PermanentError si le job ne pourra jamais réussir."""
    # JSON invalide ou champ manquant : l'exception remonte => retry puis DLQ (maxReceiveCount=3)
    msg = json.loads(body)
    job_id, key = msg["job_id"], msg["key"]
    bucket = msg.get("bucket", BUCKET_NAME)
    try:
        data = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404", "NotFound"):
            raise PermanentError(f"fichier introuvable : s3://{bucket}/{key}") from exc
        raise  # autre erreur S3 (Floci indisponible...) : transitoire, on retentera
    item = {
        "job_id": job_id,
        "status": "DONE",
        "filename": key.rsplit("/", 1)[-1],  # clé du contrat : <job_id>/<filename>
        "processed_at": datetime.now(UTC).isoformat(timespec="seconds"),
        **compute_stats(data),
    }
    if "submitted_at" in msg:
        item["submitted_at"] = msg["submitted_at"]  # put_item remplace l'item PENDING : on garde la date de dépôt
    table.put_item(Item=item)
    log.info("job %s DONE (%d octets)", job_id, item["bytes"])
    return item


def handle(message, sqs, queue_url, s3, table):
    """Traite un message et décide de son sort : supprimé, FAILED, ou retenté (→ DLQ)."""
    receipt = message["ReceiptHandle"]
    body = message.get("Body", "")
    try:
        with PROCESSING_SECONDS.time():
            process(body, s3, table)
        sqs.delete_message(QueueUrl=queue_url, ReceiptHandle=receipt)
        JOBS_PROCESSED.inc()
    except PermanentError as exc:
        # Échec définitif : on l'enregistre (l'étudiant voit FAILED) et on retire le message de la queue
        JOBS_FAILED.inc()
        log.warning("job en échec définitif : %s", exc)
        try:
            msg = json.loads(body)
            item = {
                "job_id": msg["job_id"],
                "status": "FAILED",
                "error": str(exc),
                "filename": msg["key"].rsplit("/", 1)[-1],
                "processed_at": datetime.now(UTC).isoformat(timespec="seconds"),
            }
            if "submitted_at" in msg:
                item["submitted_at"] = msg["submitted_at"]
            table.put_item(Item=item)
            sqs.delete_message(QueueUrl=queue_url, ReceiptHandle=receipt)
        except Exception:  # noqa: BLE001
            log.exception("impossible d'enregistrer l'échec, le message sera retenté")
    except Exception as exc:  # noqa: BLE001
        # Message illisible ou erreur transitoire : visibilité à 0 => re-livré tout de suite ;
        # après 3 réceptions, la redrive policy de la queue l'envoie dans la DLQ.
        JOBS_FAILED.inc()
        log.error("message non traité (%s: %s), retry puis DLQ", type(exc).__name__, exc)
        try:
            sqs.change_message_visibility(QueueUrl=queue_url, ReceiptHandle=receipt, VisibilityTimeout=0)
        except Exception:  # noqa: BLE001
            log.exception("change_message_visibility a échoué, le message reviendra après son timeout")


def get_queue_url(sqs):
    """Attend que la queue existe (l'init infra peut être en retard au démarrage)."""
    while running:
        try:
            return sqs.get_queue_url(QueueName=QUEUE_NAME)["QueueUrl"]
        except Exception as exc:  # noqa: BLE001
            log.warning("queue %s indisponible (%s), nouvel essai dans 2 s", QUEUE_NAME, exc)
            time.sleep(2)
    return None


def main():
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    start_http_server(METRICS_PORT)
    sqs, s3 = aws("sqs"), aws("s3")
    table = aws("dynamodb", "resource").Table(TABLE_NAME)
    queue_url = get_queue_url(sqs)
    log.info("en écoute sur %s, métriques sur :%d", queue_url, METRICS_PORT)
    while running:
        # Long polling : attend jusqu'à 10 s qu'un message arrive. Après un SIGTERM, on sort
        # au plus tard à la fin de cette attente (< stop_grace_period de 15 s).
        try:
            resp = sqs.receive_message(QueueUrl=queue_url, WaitTimeSeconds=10, MaxNumberOfMessages=5)
        except Exception as exc:  # noqa: BLE001
            log.warning("receive_message a échoué (%s), nouvel essai dans 2 s", exc)
            time.sleep(2)
            continue
        for message in resp.get("Messages", []):
            handle(message, sqs, queue_url, s3, table)
    log.info("arrêt propre")


if __name__ == "__main__":
    main()
