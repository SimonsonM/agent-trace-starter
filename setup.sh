#!/usr/bin/env bash
# Writes .env with fresh random secrets (once), then starts the stack.
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -f .env ]]; then
  r() { openssl rand -hex "${1:-24}"; }
  cat > .env <<ENV
LANGFUSE_PORT=3417
POSTGRES_PASSWORD=$(r)
CLICKHOUSE_PASSWORD=$(r)
MINIO_ROOT_PASSWORD=$(r)
REDIS_AUTH=$(r)
SALT=$(r)
NEXTAUTH_SECRET=$(r)
ENCRYPTION_KEY=$(r 32)
LANGFUSE_PUBLIC_KEY=pk-lf-$(r 16)
LANGFUSE_SECRET_KEY=sk-lf-$(r 16)
LANGFUSE_USER_EMAIL=admin@example.com
LANGFUSE_USER_PASSWORD=$(r 12)
LANGFUSE_HOST=http://localhost:3417
ENV
  chmod 600 .env
  echo "wrote .env"
fi

docker compose up -d
set -a; source .env; set +a
echo -n "waiting for Langfuse on :$LANGFUSE_PORT "
for _ in $(seq 1 90); do
  curl -sf "http://localhost:$LANGFUSE_PORT/api/public/health" >/dev/null && { echo " up"; break; }
  echo -n "."; sleep 2
done
cat <<MSG

Langfuse:  http://localhost:$LANGFUSE_PORT
login:     $LANGFUSE_USER_EMAIL / $LANGFUSE_USER_PASSWORD   (also in .env)

next:      pip install -r requirements.txt
           python -m agent "Why is the VPN slow for the Madison office?"
MSG
