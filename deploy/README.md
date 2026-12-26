# Deploy the public demo

> **Not run yet.** These steps were written from the documentation of Google Cloud on 2026-12-26 and checked
> with a stand-in for `gcloud`. The same image runs and was tested with Docker Compose. Correct this page
> during the first real deployment.

| Part | Service | Why |
|---|---|---|
| Lending app and credit bureau | Google Cloud Run, Singapore | one image, two services, asleep without visitors |
| Applications | [Neon](https://neon.com) PostgreSQL, Singapore | free plan, asleep when idle |
| Daily counters | [Upstash](https://upstash.com) Redis, Singapore | free plan, survives restarts |
| Secrets | Secret Manager | never in the code, the image, or the logs |
| Traces | Cloud Trace | same protocol as Jaeger on a laptop |

Use [Google Cloud Shell](https://shell.cloud.google.com): it has `gcloud`, `git`, and `openssl`.

## Once

**1. Accounts.** Make a Google Cloud project with billing, an empty Neon database (PostgreSQL 17), and an Upstash
Redis database, all in Singapore. Get a key at [console.groq.com/keys](https://console.groq.com/keys).

**2. A budget alert, before anything else.** Open [Budgets & alerts](https://console.cloud.google.com/billing/budgets),
choose **Create budget** and **Alerts only**, select this project, and enter an amount worth about US$5 a month.
The alert sends an email. It does not stop the services.

**3. Services and accounts.**

```bash
export PROJECT_ID=your-project
gcloud config set project "$PROJECT_ID"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  secretmanager.googleapis.com telemetry.googleapis.com cloudtrace.googleapis.com
gcloud artifacts repositories create loan-agent --repository-format=docker --location=asia-southeast1

grant() { gcloud projects add-iam-policy-binding "$PROJECT_ID" --member "serviceAccount:$1" --role "$2" --condition None; }
for service in loan-agent credit-bureau; do
  gcloud iam service-accounts create "$service"
  grant "$service@$PROJECT_ID.iam.gserviceaccount.com" roles/telemetry.tracesWriter
  grant "$service@$PROJECT_ID.iam.gserviceaccount.com" roles/serviceusage.serviceUsageConsumer
done

# The account that builds images in new projects.
number="$(gcloud projects describe "$PROJECT_ID" --format 'value(projectNumber)')"
grant "$number-compute@developer.gserviceaccount.com" roles/cloudbuild.builds.builder
```

**4. Secrets.** The last three ask for a value and do not show it.

```bash
random() { openssl rand -hex 24 | tr -d '\n'; }
random | gcloud secrets create bureau-access-key --data-file=-
random | gcloud secrets create session-secret --data-file=-
printf '{"officer-a":"%s","officer-b":"%s"}' "$(random)" "$(random)" | gcloud secrets create officer-keys --data-file=-

ask() { read -rsp "$1: " value; echo; printf '%s' "$value" | gcloud secrets create "$1" --data-file=-; unset value; }
ask groq-api-key
ask database-url   # postgresql+psycopg://user:password@host/database?sslmode=require
ask redis-url      # rediss://default:password@host:6379
```

Neon shows its address with `postgresql://`. Write `postgresql+psycopg://` instead, and take the direct address, not
the pooled one.

Each service may read only its own secrets:

```bash
allow() { gcloud secrets add-iam-policy-binding "$2" --member "serviceAccount:$1@$PROJECT_ID.iam.gserviceaccount.com" --role roles/secretmanager.secretAccessor; }
allow credit-bureau bureau-access-key
for secret in bureau-access-key session-secret officer-keys groq-api-key database-url redis-url; do
  allow loan-agent "$secret"
done
```

## Every new version

```bash
git clone https://github.com/FadalHakimAzizi/loan-agent-demo && cd loan-agent-demo   # or: git pull
PROJECT_ID=your-project deploy/deploy.sh
```

The script refuses uncommitted work and other branches than `main`. It builds the image, deploys the bureau and then
the app, and checks two answers: the app is healthy, and the bureau refuses a call without its key. The app updates
the database by itself when it starts. Data and counters stay.

After the first deployment, put the address in the README and check one trace in
[Trace Explorer](https://console.cloud.google.com/traces/explorer).

## Changes without a new version

```bash
# Limits: submissions per visitor, and the AI budget per day.
gcloud run services update loan-agent --region asia-southeast1 --update-env-vars VISITOR_DAILY_LIMIT=5

# A new value for a secret, then a restart. Destroy the old version: 6 active versions are free.
printf '%s' "$NEW_KEY" | gcloud secrets versions add groq-api-key --data-file=-
gcloud run services update loan-agent --region asia-southeast1 --update-env-vars RESTARTED="$(date +%s)"
gcloud secrets versions destroy 1 --secret groq-api-key
```

## Back to an earlier version

```bash
gcloud run revisions list --service loan-agent --region asia-southeast1
gcloud run services update-traffic loan-agent --region asia-southeast1 --to-revisions REVISION=100
```

The next `deploy.sh` does not send visitors to its new version until you run the last command with `--to-latest`.
The database is not turned back, so go back only over versions without a new migration.

## Cost

An instance costs about US$0.08 an hour (1 vCPU, 512 MiB, Singapore) while it is awake, and it stays awake up to 15
minutes after the last request. The free allowance covers about 55 hours a month and US$5 pays for about 60 more.
Both services share these hours, so a few visitors a day fit and a bot that never stops does not. That is what the
budget alert is for.

To stop everything: `gcloud run services delete loan-agent --region asia-southeast1`, and the same for
`credit-bureau`.
