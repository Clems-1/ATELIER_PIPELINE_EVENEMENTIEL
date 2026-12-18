# 📜 Contrat d'interface — v1

> Source de vérité partagée par l'API, le worker, la plateforme et la CI.
> À remplir **ensemble** en séquence 0, puis à valider dans l'issue « Contrat d'interface v1 »
> (template `📜 Contrat d'interface`). Toute modification ultérieure passe par une PR relue
> par les rôles concernés.
>
> Validé par : API ☐ · Worker ☐ · Plateforme ☑ · CI & Ops ☐

## Ressources AWS (Floci)

| Élément | Valeur |
|---|---|
| Endpoint (dans le réseau Docker) | `http://floci:4566` |
| Région | `us-east-1` |
| Bucket S3 | `uploads` |
| Queue SQS | `jobs` |
| Dead-letter queue | `jobs-dlq`, `maxReceiveCount=3` |
| Table DynamoDB | `results`, clé de partition `job_id` (String) |
| Clé S3 d'un fichier | `<job_id>/<filename>` (`filename` est nettoyé par `secure_filename`, ou `fichier` si vide) |

## Message SQS (JSON, publié par l'API)

Tous les champs sont des chaînes. `job_id` est un UUID v4, et `submitted_at` est un horodatage ISO 8601 en UTC.

```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "bucket": "uploads",
  "key": "550e8400-e29b-41d4-a716-446655440000/rapport.txt",
  "submitted_at": "2026-12-18T15:00:00+00:00"
}
```

## Item DynamoDB (`results`)

| Attribut | Type | Écrit par | Remarque |
|---|---|---|---|
| `job_id` | S | API | clé de partition, UUID v4 |
| `status` | S | API puis worker | `PENDING`, `DONE` ou `FAILED` |
| `filename` | S | API | nom de fichier nettoyé |
| `submitted_at` | S | API | horodatage ISO 8601 UTC |
| `processed_at` | S | Worker | horodatage ISO 8601 UTC, présent pour `DONE` |
| `lines` | N | Worker | nombre de lignes, présent pour `DONE` |
| `words` | N | Worker | nombre de mots, présent pour `DONE` |
| `bytes` | N | Worker | taille du contenu en octets, présent pour `DONE` |
| `sha256` | S | Worker | empreinte SHA-256 hexadécimale, présente pour `DONE` |
| `error` | S | Worker | description de l'échec, présente pour `FAILED` |

## API HTTP (port 8000)

| Route | Requête | Réponses |
|---|---|---|
| `POST /upload` | multipart/form-data, champ `file` (10 MiB maximum) | `202 {"job_id":"<UUID>"}` après dépôt S3, écriture `PENDING` et publication SQS; `400 {"error":"..."}` si le fichier manque |
| `GET /status/<job_id>` | aucune | `200` avec l'item DynamoDB; `404 {"error":"..."}` si le job n'existe pas |
| `GET /healthz` | aucune | `200 {"status":"ok","version":"<APP_VERSION>"}` si Floci répond; sinon `503 {"status":"error"}` |
| `GET /metrics` | aucune | `200`, exposition Prometheus au format texte |

## Gestion des erreurs du worker

| Cas | Décision |
|---|---|
| Succès | Écrire `DONE` et les statistiques dans DynamoDB, puis supprimer le message SQS |
| Fichier S3 absent | Écrire `FAILED` avec `error` dans DynamoDB, puis supprimer le message SQS (pas de retry) |
| Message illisible ou erreur transitoire | Ne pas arrêter le worker; remettre le message en visibilité immédiate pour retry. Après 3 réceptions, SQS le déplace dans `jobs-dlq` |

## Métriques Prometheus

| Service | Port | Métriques |
|---|---|---|
| API | `8000` (`GET /metrics`) | Counter `uploads_total`; Counter `http_requests_total` avec labels `route` et `code`; Histogram `upload_bytes` (taille en octets, buckets couvrant 100 o à 10 MiB) |
| Worker | `9100` | Counters `jobs_processed_total` et `jobs_failed_total`; Histogram `job_processing_seconds` (durée en secondes) |

## Configuration commune

| Variable | Défaut |
|---|---|
| `AWS_ENDPOINT_URL` | `http://floci:4566` |
| `AWS_DEFAULT_REGION` | `us-east-1` |
| `BUCKET_NAME` | `uploads` |
| `QUEUE_NAME` | `jobs` |
| `TABLE_NAME` | `results` |
| `METRICS_PORT` | `9100` (worker) |
| `SECRETS_DIR` | `/run/secrets` |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | `test` en Compose local; en Swarm, lire les secrets Docker |

**Secrets** : `aws_access_key_id` et `aws_secret_access_key`, montés respectivement sous `/run/secrets/aws_access_key_id` et `/run/secrets/aws_secret_access_key`. L'application lit d'abord le fichier secret, puis utilise la variable d'environnement correspondante si le fichier est absent; Compose local fournit les valeurs factices `test`.
