#!/bin/bash
set -euo pipefail

cd /app/prod

set -a
source /app/prod/.env
set +a

echo "======== ETL RUN START ========"

echo
echo "[1/5] Run pipeline.etl (extract, Postgres, galaxy)"
docker compose --profile cron run --rm pipeline python -u -m pipeline.etl

echo
echo "[2/5] GitHub installation token"
TOKEN=$(python3 /app/prod/pipeline/github_app_token.py)

echo
echo "[3/5] Update /app/etl worktree"
cd /app/etl
git remote set-url origin "https://x-access-token:${TOKEN}@github.com/NaelAqel/PyPIMap.git"
git pull --ff-only origin daily_parquet_after_etl

echo
echo "[4/5] rsync raw_data -> /app/etl"
rsync -a --delete /app/prod/pipeline/staging/raw_data/ /app/etl/pipeline/staging/raw_data/

echo
echo "[5/5] commit/push daily_parquet_after_etl"
git add pipeline/staging/raw_data/

if git diff --cached --quiet; then
    echo "No new data."
    echo
    echo "======== ETL RUN END ========"
    echo
    echo
    exit 0
fi

git commit -m "ETL for $(date -d 'yesterday' +%Y-%m-%d)"
git push origin daily_parquet_after_etl

echo "Push OK."
echo
echo "======== ETL RUN END ========"
echo
echo
