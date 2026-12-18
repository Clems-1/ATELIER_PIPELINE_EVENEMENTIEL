# 📜 Contrat d'interface — v1

> Source de vérité partagée par l'API, le worker, la plateforme et la CI.
> À remplir **ensemble** en séquence 0, puis à valider dans l'issue « Contrat d'interface v1 »
> (template `📜 Contrat d'interface`). Toute modification ultérieure passe par une PR relue
> par les rôles concernés.
>
> Validé par : API ☑ · Worker ☑ · Plateforme ☑ · CI & Ops ☐

## Ressources AWS (Floci)

| Élément | Valeur |
|---|---|
| Endpoint (dans le réseau Docker) | `http://floci:4566` |
| Région | `us-east-1` |
| Bucket S3 | `uploads` |
| Queue SQS | `jobs` |
| Dead-letter queue | `jobs-dlq`, `maxReceiveCount=3` |
| Table DynamoDB | `results`, clé de partition `job_id` (type S), facturation `PAY_PER_REQUEST` |
| Clé S3 d'un fichier | `<job_id>/<filename>` |

`job_id` est un UUID v4 généré par l'API. `filename` est le nom du fichier nettoyé par `secure_filename`, ou `fichier` si le nom obtenu est vide.

## Message SQS (JSON, publié par l'API)

```json
{
  "job_id": "3f2b8c1e-5d4a-4e7b-9c60-1a2b3c4d5e6f",
  "bucket": "uploads",
  "key": "3f2b8c1e-5d4a-4e7b-9c60-1a2b3c4d5e6f/rapport.txt",
  "submitted_at": "2026-12-18T14:30:00.123456+00:00"
}
```

Les quatre champs sont des chaînes, toujours envoyées par l'API. `submitted_at` est une date ISO 8601 en UTC.
L'API écrit dans cet ordre : fichier dans S3, item `PENDING` dans DynamoDB, puis message SQS.

## Item DynamoDB (`results`)

| Attribut | Type | Écrit par | Remarque |
|---|---|---|---|
| `job_id` | S | API, worker | clé de partition |
| `status` | S | API, worker | valeurs possibles : `PENDING` (API), `DONE` ou `FAILED` (worker) |
| `filename` | S | API, worker | nom du fichier déposé |
| `submitted_at` | S | API, worker | date de dépôt ; le worker recopie celle du message |
| `processed_at` | S | worker | date de fin de traitement, ISO 8601 en UTC |
| `lines` | N | worker | nombre de lignes, si `DONE` |
| `words` | N | worker | nombre de mots, si `DONE` |
| `bytes` | N | worker | taille du fichier en octets, si `DONE` |
| `sha256` | S | worker | empreinte hexadécimale du fichier, si `DONE` |
| `error` | S | worker | raison de l'échec, si `FAILED` |

Le worker remplace l'item entier (`put_item`) : il doit donc réécrire `filename` et `submitted_at`.

## API HTTP (port 8000)

| Route | Requête | Réponses |
|---|---|---|
| `POST /upload` | multipart, champ `file`, 10 MiB maximum | `202 {"job_id": "…"}` · `400 {"error": "…"}` si le fichier manque · `413` si trop gros |
| `GET /status/<job_id>` | aucune | `200` avec l'item DynamoDB en JSON · `404 {"error": "…"}` si le job est inconnu |
| `GET /healthz` | aucune | `200 {"status": "ok", "version": "…"}` · `503 {"status": "error"}` si Floci ou le bucket est injoignable |
| `GET /metrics` | aucune | `200`, format texte Prometheus |

## Gestion des erreurs du worker

| Cas | Décision |
|---|---|
| Succès | item `DONE`, puis suppression du message |
| Fichier S3 absent | erreur définitive : item `FAILED` avec `error` (contient « introuvable »), puis suppression du message |
| Message illisible | pas de suppression, visibilité remise à 0 : nouvel essai, puis `jobs-dlq` après 3 réceptions |
| Erreur passagère (Floci injoignable…) | même traitement qu'un message illisible |

Le worker ne s'arrête jamais à cause d'un message.

## Métriques Prometheus

| Service | Port | Métriques |
|---|---|---|
| API | 8000, `/metrics` | `uploads_total` (counter) · `http_requests_total{route,code}` (counter) · `upload_bytes` (histogram) |
| Worker | 9100, `/metrics` | `jobs_processed_total` (counter) · `jobs_failed_total` (counter, compte chaque tentative en échec) · `job_processing_seconds` (histogram) |

## Configuration commune

| Variable | Défaut |
|---|---|
| `AWS_ENDPOINT_URL` | aucun dans le code ; `http://floci:4566` dans compose et Swarm |
| `AWS_DEFAULT_REGION` | `us-east-1` |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | aucun dans le code ; `test` dans compose, absents en Swarm (secrets) |
| `BUCKET_NAME` | `uploads` |
| `QUEUE_NAME` | `jobs` |
| `TABLE_NAME` | `results` |
| `SECRETS_DIR` | `/run/secrets` |
| `METRICS_PORT` (worker) | `9100` |
| `APP_VERSION` (API) | `dev` dans le code ; `1.0.0` dans l'image |

**Secrets** : noms des Docker secrets `aws_access_key_id` et `aws_secret_access_key`, lus dans
`/run/secrets/<nom>`. Si le fichier est absent, repli sur les variables `AWS_ACCESS_KEY_ID` et `AWS_SECRET_ACCESS_KEY`.
