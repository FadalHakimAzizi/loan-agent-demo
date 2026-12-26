#!/usr/bin/env bash
# Build one image from main and deploy both services to Cloud Run.
#
#   PROJECT_ID=your-project deploy/deploy.sh
#
# Run it in Google Cloud Shell after the one-time setup in deploy/README.md. It holds no secrets:
# the services read them from Secret Manager.
set -euo pipefail

: "${PROJECT_ID:?Set PROJECT_ID to the ID of your Google Cloud project}"
REGION="${REGION:-asia-southeast1}"
cd "$(dirname "$0")/.."

# What runs in the cloud can always be found again in the repository.
if [[ "$(git branch --show-current)" != main || -n "$(git status --porcelain)" ]]; then
  echo "Deploy from a clean checkout of main." >&2
  exit 1
fi

image="$REGION-docker.pkg.dev/$PROJECT_ID/loan-agent/app:$(git rev-parse --short HEAD)"

# Only committed files leave this machine.
source_folder="$(mktemp -d)"
trap 'rm -rf "$source_folder"' EXIT
git archive HEAD | tar -x -C "$source_folder"
gcloud builds submit "$source_folder" --project "$PROJECT_ID" --tag "$image"

# --no-cpu-throttling: agent runs and the sending of traces happen outside requests.
# --max-instances 1: the cost has a ceiling.
deploy() {
  local service="$1"
  shift
  gcloud run deploy "$service" --image "$image" --project "$PROJECT_ID" --region "$REGION" \
    --service-account "$service@$PROJECT_ID.iam.gserviceaccount.com" \
    --cpu 1 --memory 512Mi --min-instances 0 --max-instances 1 --no-cpu-throttling \
    --allow-unauthenticated --quiet "$@"
}

address_of() {
  gcloud run services describe "$1" --project "$PROJECT_ID" --region "$REGION" \
    --format "value(status.url)"
}

tracing="OTEL_EXPORTER_OTLP_ENDPOINT=https://telemetry.googleapis.com"
tracing+=",OTEL_RESOURCE_ATTRIBUTES=gcp.project_id=$PROJECT_ID"

# Open to the internet, but it refuses every call without its access key (feature 002).
deploy credit-bureau \
  --command python --args=-m,mcp_bureau,--transport,http,--host,0.0.0.0,--port,8080 \
  --update-env-vars "$tracing" \
  --set-secrets BUREAU_ACCESS_KEY=bureau-access-key:latest
bureau="$(address_of credit-bureau)"

# --update-env-vars keeps limits that somebody has changed (see deploy/README.md).
settings="PUBLIC_DEMO=true,AGENT_MAX_RUNS=1,BUREAU_URL=$bureau/mcp"
# Cloud Run is the one proxy in front of the app: it adds the visitor's address and ends HTTPS.
settings+=",TRUSTED_PROXIES=1,FORWARDED_ALLOW_IPS=*"
secrets="DATABASE_URL=database-url:latest,REDIS_URL=redis-url:latest"
secrets+=",GROQ_API_KEY=groq-api-key:latest,BUREAU_ACCESS_KEY=bureau-access-key:latest"
secrets+=",OFFICER_KEYS=officer-keys:latest,SESSION_SECRET=session-secret:latest"
deploy loan-agent \
  --startup-probe httpGet.path=/health,httpGet.port=8080,periodSeconds=5,timeoutSeconds=3,failureThreshold=24 \
  --update-env-vars "$settings,$tracing" \
  --set-secrets "$secrets"
app="$(address_of loan-agent)"

# 000 when there is no answer at all.
status_of() { curl --silent --output /dev/null --max-time 60 --write-out "%{http_code}" "$@" || true; }
health="$(status_of "$app/health")"
without_key="$(status_of --request POST "$bureau/mcp")"
echo "App: $app (health check: $health, expected 200)"
echo "Credit bureau without its key: $without_key, expected 401"
[[ "$health" == 200 && "$without_key" == 401 ]]
