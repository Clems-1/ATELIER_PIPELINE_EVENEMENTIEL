#!/usr/bin/env bash
# Crée les ressources AWS du contrat dans Floci. IDEMPOTENT : peut être relancé sans erreur.
# Exécuté par le service `init` (image amazon/aws-cli) avec AWS_ENDPOINT_URL=http://floci:4566.
set -euo pipefail

BUCKET_NAME="${BUCKET_NAME:-uploads}"
QUEUE_NAME="${QUEUE_NAME:-jobs}"
DLQ_NAME="${QUEUE_NAME}-dlq"
TABLE_NAME="${TABLE_NAME:-results}"

# En mode Swarm, les identifiants arrivent par Docker secrets (comme pour l'API et le worker)
[ -f /run/secrets/aws_access_key_id ] && AWS_ACCESS_KEY_ID="$(cat /run/secrets/aws_access_key_id)"
[ -f /run/secrets/aws_secret_access_key ] && AWS_SECRET_ACCESS_KEY="$(cat /run/secrets/aws_secret_access_key)"
export AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_PAGER=""

echo "==> Attente de Floci sur ${AWS_ENDPOINT_URL}"
floci_ready=false
for _ in $(seq 1 30); do
  if aws s3api list-buckets >/dev/null 2>&1; then
    floci_ready=true
    break
  fi
  sleep 2
done

if [ "$floci_ready" != true ]; then
  echo "ERREUR : Floci est inaccessible après 60 secondes (${AWS_ENDPOINT_URL})." >&2
  exit 1
fi

echo "==> Vérification du bucket ${BUCKET_NAME}"
if ! aws s3api head-bucket --bucket "$BUCKET_NAME" >/dev/null 2>&1; then
  echo "==> Création du bucket ${BUCKET_NAME}"
  aws s3api create-bucket --bucket "$BUCKET_NAME" >/dev/null
fi

queue_url() {
  aws sqs get-queue-url --queue-name "$1" --query QueueUrl --output text
}

ensure_queue() {
  local name=$1 url
  if ! url=$(queue_url "$name" 2>/dev/null); then
    echo "==> Création de la queue ${name}" >&2
    aws sqs create-queue --queue-name "$name" >/dev/null
    url=$(queue_url "$name")
  fi
  printf '%s\n' "$url"
}

echo "==> Vérification de la DLQ ${DLQ_NAME}"
DLQ_URL=$(ensure_queue "$DLQ_NAME")
DLQ_ARN=$(aws sqs get-queue-attributes \
  --queue-url "$DLQ_URL" \
  --attribute-names QueueArn \
  --query 'Attributes.QueueArn' \
  --output text)

echo "==> Vérification de la queue ${QUEUE_NAME}"
QUEUE_URL=$(ensure_queue "$QUEUE_NAME")
REDRIVE_POLICY=$(printf '{"deadLetterTargetArn":"%s","maxReceiveCount":"3"}' "$DLQ_ARN")
aws sqs set-queue-attributes \
  --queue-url "$QUEUE_URL" \
  --attributes "RedrivePolicy=$REDRIVE_POLICY"

echo "==> Vérification de la table ${TABLE_NAME}"
if ! aws dynamodb describe-table --table-name "$TABLE_NAME" >/dev/null 2>&1; then
  echo "==> Création de la table ${TABLE_NAME}"
  aws dynamodb create-table \
    --table-name "$TABLE_NAME" \
    --attribute-definitions AttributeName=job_id,AttributeType=S \
    --key-schema AttributeName=job_id,KeyType=HASH \
    --billing-mode PAY_PER_REQUEST \
    >/dev/null
fi

TABLE_STATUS=""
for _ in $(seq 1 30); do
  TABLE_STATUS=$(aws dynamodb describe-table \
    --table-name "$TABLE_NAME" \
    --query 'Table.TableStatus' \
    --output text)
  if [ "$TABLE_STATUS" = ACTIVE ]; then
    break
  fi
  sleep 2
done

if [ "$TABLE_STATUS" != ACTIVE ]; then
  echo "ERREUR : la table ${TABLE_NAME} n'est pas ACTIVE (état : ${TABLE_STATUS})." >&2
  exit 1
fi

echo "==> Init terminée"
