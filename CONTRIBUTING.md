# Contributing to PyPIMap

Thanks for helping with PyPIMap ([pypimap.com](https://pypimap.com)).

Agents: read [`AGENTS.md`](./AGENTS.md) first.

Read this before you send a change. It keeps the project easy to maintain.

## How Can I Contribute?

### 1. Reporting Bugs

- Check **Issues** first. Someone may have reported the same bug.
- If not, open a new issue. Use a clear title. Describe the problem. List steps to reproduce. Add screenshots or terminal errors when you can.

### 2. Suggesting Features

- We welcome ideas for dependency maps and tools.
- Open an issue with the `enhancement` label. Say what you want, who it helps, and how you picture it.

### 3. Submitting Changes (Pull Requests)

- **Fork** the repo. Create your branch from `dev` (example: `git checkout -b feature/awesome-new-view dev`).
- Follow normal style (PEP 8 for Python, Prettier for frontend).
- Keep commits focused. Use a one-line message on a feature or fix branch.
- Use a detailed message only for a release commit on `main`.
- Add or update tests when it makes sense.
- Open the Pull Request against `dev`. Describe what the change does.
- A pull request uses the same license as this repo: [MITNC-1.0](./LICENSE).

## Branching Strategy

```text
feature/fix branch
        ↓
       dev
        ↓
     release
        ↓
      main
```

- **`dev`** is the integration branch.
- Create **feature/fix** branches from `dev`. Merge them back into `dev`.
- **`main`** holds stable releases.
- Promote from `dev` to `main` when a release is ready.
- **`daily_parquet_after_etl`** holds latest ETL Parquet files only. It is not for feature or fix work.

The Kaggle dataset also uses that data branch. App releases can pick up dataset updates through the normal `dev` → `main` path.

## Development Setup

1. **Clone, then switch to `dev`:**

```bash
git clone https://github.com/naelaqel/pypimap.git
cd pypimap
git checkout dev
git pull origin dev
```

A new clone starts on `main`. Start new work from `dev`.

2. **Build and start the stack:**

```bash
cp .env.example .env
docker compose up --build
```

On a first local run, Compose starts `db_seeder` and fills Postgres from parquet in the repo. This is for local use. Do not run a bare `docker compose up` on production. See [`AGENTS.md`](./AGENTS.md).

Baseline report files are already in `pipeline/artifacts/report/`. A fresh clone can open `/report` without running the report generator first.

3. **Check the app:** open `http://localhost:3000` (or the port in your `.env`).

4. **Stop containers:**

```bash
docker compose down
```

## Pipeline / ETL Development

The `pipeline/` folder holds ETL and database load code.

Daily ETL writes Parquet to `daily_parquet_after_etl`. That branch is for data distribution. It is separate from app feature work.

When you change the pipeline, test data and pipeline code on their own. Do not mix that with frontend or backend UI checks unless you need an end-to-end test.

## Report Generation (Local)

The report generator reads `pipeline/templates/` and the report SQL files, then writes fixed files under `pipeline/artifacts/report/`:

- `report-data.json`
- `report.md`
- `monthly.pdf`, `monthly.png`
- `yearly.pdf`, `yearly.png`

Generate a manual month or year:

```bash
docker compose --profile cron run --rm --no-deps pipeline python -u -m pipeline.scripts.build_report --period-type month --period-start 2026-11-01 --snapshot-source parquet
docker compose --profile cron run --rm --no-deps pipeline python -u -m pipeline.scripts.build_report --period-type year --period-start 2025-01-01 --snapshot-source parquet
```

- Use `--snapshot-source db` only on the expected run date after daily ETL.
- Re-render Markdown, PDF, and PNG from existing `report-data.json` without SQL:

```bash
docker compose --profile cron run --rm --no-deps pipeline python -u -m pipeline.scripts.build_report --render-only
```

- Report runs overwrite the fixed files. There are no archive files.
- Commit only `pipeline/artifacts/report/` baseline files. Do not commit `pipeline/artifacts/galaxy/`.
- If local `pipeline/artifacts/` is excluded, use `git add -f pipeline/artifacts/report/` only when updating the baseline.
- After production overwrites, Nael manually purges the fixed `/report-files/*` URLs in Cloudflare. Manual purge is the only purge path.
- Optional local email signup env: `SENDER_API_TOKEN` and `SENDER_GROUP_ID`. Do not put real tokens in tracked files.

## Local Frontend Development (Hot Reload)

Default Docker serves a **production** frontend build. Edits do not hot-reload in that container.

For hot reload:

1. **Galaxy tiles:** the backend mounts `pipeline/artifacts/galaxy`. That path must be a real directory (not a broken symlink). You need at least `tiles/meta.json` and `tiles/overview.json` (copy from prod or rebuild). Without them, Galaxy shows a load error.
2. **Start support services (no local frontend container):**

```bash
docker compose up -d postgres_db
docker compose up -d --no-deps db_seeder
docker compose up -d --no-deps backend caddy
docker compose stop frontend
```

Run `db_seeder` when Postgres is empty. Skip it later if the local DB already has data.

3. **Run the frontend on your machine:**

```bash
cd frontend
npm install
npm run dev -- --host
```

4. Open the URL Vite prints (often `http://localhost:3000`).

> Note: Caddy talks to `frontend:3000` inside Compose. If the `frontend` container is stopped, `pypimap.com` through Caddy will not show your local Vite app. Use the Vite URL directly.

## Code of Conduct

We want a safe and welcoming place for everyone. Respect other people. Use clear, constructive words. Focus on solving problems together.
