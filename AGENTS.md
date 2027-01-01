# Agent notes

Read this file first. It is for any coding agent. Cursor is not required.

This repo must be understandable in two cases:

- GitHub clone only
- this local folder, which can have extra local files

## Read order on GitHub

These files are in the repo:

1. [`README.md`](./README.md) - what the product is
2. [`docs/project-map.md`](./docs/project-map.md) - how the code is built
3. [`docs/etl-daily-design.md`](./docs/etl-daily-design.md) - daily ETL design
4. [`CONTRIBUTING.md`](./CONTRIBUTING.md) - local setup
5. [`mcp/README.md`](./mcp/README.md) - MCP connect docs
6. [`backend/seo/guide.md`](./backend/seo/guide.md) - public Guide copy

This file has the hard rules. A GitHub clone is enough.

Do not look for Cursor rules on GitHub. They are not in the clone.

## Extra files in this local folder

If they exist, read them too:

- `docs/product-specs.md` - product baseline
- `docs/git.md` - branch and release flow
- `docs/deploy.md` - production deploy runbook
- `docs/next-level-brainstorm.md` - next work
- `.cursor/rules/` - local Cursor copy of the hard rules

These local files may be missing on GitHub. Do not depend on them.

Follow the hard rules in this file even if `.cursor/rules/` is missing.

## Ripwire

If `.tools/ripwire` exists, use it first in every session and task before grep, read, or broad search.

Start with:

```bash
.tools/ripwire . --for="<task>"
```

Use `--recall`, `--exemplar`, `--situ`, `--edit-check`, and `--quality-delta` as needed.

If `.tools/ripwire` is missing, for example on a GitHub clone, use normal tools.

## Product snapshot

PyPIMap is a Galaxy map of PyPI packages.

Search or click to pin a package. The pin panel shows Depends on and Used by.

Keep `/explore/{name}` as an app URL. It stays noindex.

The Explorer force-graph is retired. The live UI is Galaxy plus the pin panel.

Repo license is MITNC-1.0. The Kaggle dataset stays CC BY 4.0.

## Local first run

A new local clone needs an empty Postgres filled from parquet already in the repo.

`postgres_db` creates the schema and users.

`db_seeder` then runs `pipeline.etl --seed-only`. That skips BigQuery extract and loads parquet into Postgres.

Compose starts `db_seeder` on a bare `docker compose up` because `backend` depends on it. That is for local first run.

`--seed-only` is the daily fill path. A full rebuild uses `--recreate-tables`. Do not run a recreate unless the user asks.

Galaxy tiles live in `pipeline/artifacts/galaxy`. A fresh clone may miss tiles until Galaxy is built or copied.

## Production rules

Production app: `/app/prod` on branch `main`.

ETL data copy: `/app/etl` on branch `daily_parquet_after_etl`.

Hard bans on the server:

- Never start `db_seeder`.
- Never run bare `docker compose up` or `up --build -d` without a service list.
- Never run `git clean -fd`.
- Never run `docker compose down -v`.

`backend` `depends_on: db_seeder`. A bare `up` starts the seeder. That can seed or run ETL against prod.

Name the services you want, for example:

```bash
cd /app/prod
docker compose up --build -d postgres_db backend frontend mcp caddy
```

Rebuild or restart a subset the same way. List the services.

Prefer `--no-deps` on prod so Compose does not start `db_seeder`.

Prefer `docker compose run --no-deps` for one-off pipeline jobs.

If `db_seeder` is already running, do not start it again. Warn once. Give the service-list `up`. Follow the user if they already started it and still want it.

Prod trees are often dirty from ETL parquet. Use `git reset --hard origin/main` in `/app/prod`. Do not use `git clean -fd`.

Soft fills, renames, and smoke curls are fine. Seeding the DB is not part of a normal deploy.

After a report run overwrites fixed `/report-files/*` files, Nael manually purges the changed URLs in Cloudflare. Manual dashboard purge is the only purge path.

## Git rules

A new clone starts on `main`. Switch to `dev` before new work:

```bash
git clone https://github.com/naelaqel/pypimap.git
cd pypimap
git checkout dev
git pull origin dev
```

Start a branch from `dev`:

```bash
git checkout -b fix/my-change
```

Flow: feature or fix branch -> `dev` -> release -> `main`.

Do not push a feature or fix branch. Merge into `dev` locally. Then push `dev`.

Before release, merge `daily_parquet_after_etl` into `dev`. Then push `dev`.

Put the parquet sync last in the release points.

After release, align `dev` and `daily_parquet_after_etl` to `main`.

Feature, fix, merge-to-`dev`, and ETL commit messages are one line.

Only a release commit on `main` may have a subject and a short body.

Do not commit unless the user asks.

Do not push unless the user asks.

Before commit, merge, PR, or deploy, run Ruff on the whole repo:

```bash
ruff check .
ruff format --check .
```

Fix every Ruff failure before you ship. Do not ship if Ruff still fails.

## Writing rules

User-facing docs use short STE100-style English. That includes README, Guide, MCP pages, and product copy.

Use short sentences. Write for readers who use English as a second language. One idea per sentence.

Use ASCII hyphen `-`. Do not use em dash or en dash.

When you suggest a commit or merge message, use the same short English. Keep branch messages to one line. Do not commit unless the user asks.

## Local-only files

These can exist in this folder and still be absent on GitHub:

- `docs/product-specs.md`
- `docs/git.md`
- `docs/deploy.md`
- `docs/next-level-brainstorm.md`
- `.cursor/rules/`
- `.tools/ripwire`

If a local file is missing on GitHub, use the tracked docs and this file.
