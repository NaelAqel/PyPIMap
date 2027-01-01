# PyPIMap project map

This file explains how the project is built and where to look in the code.

Agents: start with [`AGENTS.md`](../AGENTS.md).

For live code details (hotspots, callers), use Ripwire if `.tools/ripwire` exists. Do not paste those reports here.

## Purpose

PyPIMap helps people explore Python packages on PyPI.

Main parts of the site:

- **Galaxy** - a zoomable map of many packages. Search or click to pin one. The pin panel shows **Depends on** and **Used by**.
- **Report** - year and month PyPI ecosystem report with web page, Markdown, PDF, and PNG outputs.
- **Guide** and **MCP docs** - help for people and for AI agents.

Repo code and docs use MITNC-1.0. See [`LICENSE`](../LICENSE).
The Kaggle dataset stays CC BY 4.0.

| Part | What it does | Where |
|---|---|---|
| Frontend | Galaxy, pin panel, search, package info, Report page | `frontend/src/` |
| Backend | API, database queries, HTML shells, report routes, Galaxy files | `backend/main.py` |
| Pipeline | Daily data from BigQuery into Parquet and Postgres; Galaxy tiles; report generation | `pipeline/` |
| MCP | Tools for AI agents over the public API and generated report data | `mcp/` |
| Infra | Docker Compose, Caddy, Cloudflare | `docker-compose.yml`, `Caddyfile` |

## Engineering note

Most heavy data work lives in the pipeline and SQL.

We do hard work once (BigQuery, cleaning, name rules, dependency lists). Then the website and the Kaggle dataset reuse that data.

Prefer small daily updates and clear SQL. Change that only when a measurement says you must.

## End-to-end flow

```mermaid
flowchart TB
    BQ[PyPI data in BigQuery] --> ETL[Python and DuckDB ETL]
    PYPI[PyPI Simple API checks] --> ETL
    ETL --> PQ[Parquet files]
    PQ --> LOAD[Load into PostgreSQL]
    PQ --> KAGGLE[Kaggle dataset]
    LOAD --> DB[(PostgreSQL)]
    ETL --> GALAXY[Galaxy layout and tiles]
    GALAXY --> ART[pipeline/artifacts/galaxy]

    DB --> API[FastAPI backend]
    ART --> API
    API --> FE[React frontend]
    FE --> MAP[Galaxy map and pin panel]

    CADDY[Caddy] --> API
    CADDY --> FE
    CADDY --> MCP[mcp service]
```

1. ETL reads package data from BigQuery. It also checks which packages are active.
2. It writes daily Parquet files under `pipeline/staging/raw_data/`.
3. DuckDB loads data into PostgreSQL (metadata and Depends on / Used by lists).
4. A Galaxy job rebuilds package positions and map tiles from Postgres. If Galaxy fails, the main ETL can still succeed (**fail-open**).
5. FastAPI serves the API, HTML pages for search engines, and `/galaxy/*` files.
6. The site opens on Galaxy. Search or click pins a package and opens the pin panel on the same map.
7. The same Parquet files also feed the public Kaggle dataset.
8. On the 1st, `pipeline/run_etl.sh` generates the last-month report after the ETL step. On Jan 1 it also generates the previous year. It writes JSON, Markdown, PDF, and PNG under `pipeline/artifacts/report/`.

## Kaggle dataset

[PyPI Daily Package Profiles & Analytics Graph](https://www.kaggle.com/datasets/naelaqel/pypi-daily-metadata-and-analytics-base-dataset) (CC BY 4.0).

It updates from the `daily_parquet_after_etl` branch.

- Raw files: `raw_data/year={year}/month={month}/{day}.parquet`
- Snapshot file: `pypi_package_snapshot.parquet`

Useful fields in the snapshot:

- stable package IDs
- `active_version` (PEP 440; prefer a final release)
- `last_upload_date` (latest upload time)
- `importance_score` = core Used by + `0.3 ×` optional Used by
- precomputed Depends on / Used by ID lists

## Deploy

Public path: Cloudflare, then Caddy, then Docker.

Compose services: `postgres_db`, `db_seeder`, `backend`, `frontend`, `mcp`, `caddy`, `pipeline` (cron profile).

Local first run and production bans live in [`AGENTS.md`](../AGENTS.md). If local `docs/deploy.md` exists, that runbook is the server guide.

Caddy routing:

- `www.pypimap.com` **301** → `https://pypimap.com{uri}` (ACME cert for www)
- Trailing `/` (except bare `/`) **301** to the slashless path on apex and `api` before proxy (keeps https)
- These paths go to FastAPI: `/` (home only), `/package/*`, `/explore*`, `/guide`, `/guide.md`, `/index.md`, `/report`, `/report.md`, `/report-data.json`, `/report-files/*`, `/report/subscribe`, `/mcp`, `/galaxy/*`, sitemap, crawler files
- Other `pypimap.com` paths go to the frontend (`serve` without SPA fallback). Caddy replaces upstream 404 bodies with `frontend/public/404.html` (titled page, status 404)
- `api.pypimap.com` → FastAPI
- `mcp.pypimap.com` → MCP service
- Caddy blocks the named Anthropic User-Agents on `pypimap.com`, `api.pypimap.com`, and `mcp.pypimap.com`
- Backend uvicorn uses `--proxy-headers` so any remaining absolute redirects stay https

## Pipeline

Cron: `pipeline/run_etl.sh` → extract → Postgres load → Galaxy (fail-open) → rsync/push `raw_data/` to `daily_parquet_after_etl`.

Daily load is inductive (Postgres + one day’s parquet). That keeps DuckDB inside about 1 GB. Design and per-stage logic: **[etl-daily-design.md](etl-daily-design.md)**.

| Table | Role |
|---|---|
| `pypi.indecies` | Numeric IDs for package names |
| `pypi.metadata_cdc` | History of metadata |
| `pypi.metadata` | Current metadata and scores (`author`, `source_url`, …) |
| `pypi.package_connections` | Depends on / Used by IDs and counts |

The spelling `indecies` is old on purpose. Rename only with a careful migration.

Galaxy after ETL: `run_galaxy_post_etl.py` → `build_galaxy_from_pg.py` / `galaxy_layout.py` (see **Galaxy node placement**) → tiles under `pipeline/artifacts/galaxy/`. The graph file stores **nodes only**. Pin edges come from the live `/graph` API.

Report generation: `pipeline/scripts/build_report.py` reads `pipeline/templates/`, runs the report SQL files, and writes `report-data.json`, `report.md`, `monthly.pdf`, `monthly.png`, `yearly.pdf`, and `yearly.png` under `pipeline/artifacts/report/`. `pipeline/run_etl.sh` runs it on the 1st after the ETL step. The baseline report files are committed for fresh clones. Do not commit `pipeline/artifacts/galaxy/`. Each report run overwrites fixed files. After production overwrites, Nael manually purges the fixed `/report-files/*` URLs in Cloudflare.

## Backend

Main file: `backend/main.py`.

- SEO HTML pages: `/`, `/guide`, `/report`, `/mcp` (noscript on `/` and `/guide` includes live UTC ecosystem stats)
- Markdown mirrors: `/guide.md`, `/index.md`, `/report.md` (`text/markdown; charset=utf-8`)
- App links (not for Google index): `/explore`, `/explore/{name}` (`noindex`); legacy `/package/{name}` **301** → `/explore/{name}`
- Report data and files: `/report-data.json`, `/report-files/{monthly,yearly}.{pdf,png}` from `REPORT_ARTIFACT_ROOT`
- Email signup: `POST /report/subscribe` validates email and calls Sender API v2. No email storage or logging.
- API: `/search`, `/package/api/{name}`, `/graph/.../depends-on`, `/graph/.../used-by`, `/last_update`, `/stats`
- Small sitemap (home, Guide, Report, MCP) plus `robots.txt`, `ai.txt`, `llms.txt`
- Caddy returns 403 for Anthropic bots: ClaudeBot, Claude-Web, Claude-User, Claude-SearchBot, Claude-Agent, anthropic-ai
- `/galaxy/*` serves tile files from `GALAXY_ARTIFACT_ROOT`

## Frontend

- Default screen: Galaxy
- Galaxy map: canvas overview + tiles (`GalaxyView.jsx`, `galaxyMapEngine.js`)
  - Wheel zoom is overview-relative (smooth lerp; zoom-out eases back to Full view)
  - Far zoom uses LOD (fewer ambient dots); closer zoom shows more detail
  - First visit: short spotlight tour (`GalaxyTour.jsx`, localStorage dismiss)
  - Mobile: pin panel is a bottom sheet; landscape uses a slim side column
- Guide (`/guide`, also `/guide.md`) is the crawlable how-to page. The tour is SPA-only. It is not part of SEO HTML shells.
- Report (`/report`): long responsive report page, Last Year default and Last Month with `?period=month`, chart, tables, health, FAQ, custom Sender signup form, and nav/tour links (`components/report/`, `report.css`).
- Pin panel: metadata plus Depends on / Used by on the same map (`GalaxyPinPanel.jsx`, `PinPackageCard.jsx`, `pin-card.css`)
- App shell and state: `App.jsx`, `AppShell.jsx`, `appStore.js`
- Pin edges: live `/graph` API

## Galaxy node placement

Code: `pipeline/scripts/galaxy_layout.py`.

Idea: group packages around important hubs, then place them on a soft oval shape.

```mermaid
flowchart LR
  Hubs[Pick top Used-by hubs] --> BFS[BFS clusters on core edges]
  BFS --> Place[Sunflower place hubs and members]
  Place --> Collide[Light within-cluster collision]
  Collide --> Oval[Stretch X oval_aspect and center]
  Oval --> Tiles[build_map_tiles.py artifacts]
```

1. **Hubs.** Cap count from graph size `N` (defaults: floor 8, cap 96):

```math
n_{\text{hub}} = \text{clamp}\bigl(8,\ \lfloor 2.5\sqrt{N}\rfloor + 8,\ 96\bigr)
```

Take the top `n_hub` packages by Used-by count.

2. **Clusters.** Multi-source BFS from hubs on undirected **core** dependency edges. Each package gets one owner hub (orphans become their own hub).

3. **Sunflower place** (Vogel spiral). Slot `i >= 0`, scale `c`, small angle jitter `eps`:

```math
\phi = \pi(3 - \sqrt{5})
```

```math
r_i = c\sqrt{i + 1}
```

```math
\theta_i = i\,\phi + \varepsilon
```

```math
(x_i,\ y_i) = (r_i\cos\theta_i,\ r_i\sin\theta_i)
```

Hubs use `c_hub = 90`. Members sit in a local sunflower around their hub with

```math
c_{\text{local}} = 14 + 3.5\ln(1 + |cluster|)
```

so `(x, y) = (x_hub, y_hub) + (x_local, y_local)`.

4. **Collision** (only if `N` is not huge). Pairwise inside each cluster; collision radius grows with Used-by:

```math
R(v) = 5 + 2.2\ln(1 + d_v)
```

If distance `< R(u) + R(v)`, push apart with force proportional to overlap, capped by a cooling temperature (`T = 0.94 * T` each round).

5. **Oval + center.** Subtract centroid `(c_x, c_y)`, then stretch X (`oval_aspect` default `1.35`):

```math
a = \max(a_{\text{oval}},\ 0.5)
```

```math
(x',\ y') = \bigl((x - c_x)\,a,\ y - c_y\bigr)
```

6. **Tiles.** `build_map_tiles.py` writes the tile set under `pipeline/artifacts/galaxy/`.

## Where to start

| Task | Open first |
|---|---|
| API, graph, SEO pages | `backend/main.py` |
| Daily ETL control | `pipeline/etl.py` |
| BigQuery → Parquet | `pipeline/scripts/etl_to_raw_data.py` |
| Postgres load | `pipeline/scripts/fill_pg.py`, `pipeline/sql/` |
| Recreate tables | `pg_create_tables.sql`, `pg_direct_migration.sql` |
| Galaxy layout / tiles | `galaxy_layout.py`, `build_galaxy_from_pg.py`, `build_map_tiles.py` |
| Galaxy UI | Galaxy files under `frontend/src/` |
| Pin panel | `GalaxyPinPanel.jsx`, `PinPackageCard.jsx`, `pin-card.css` |
| Report generator / SQL | `pipeline/scripts/build_report.py`, `pipeline/sql/report_*.sql`, `pipeline/templates/` |
| Report page / signup | `frontend/src/components/report/`, `frontend/src/report.css` |
| Report routes / signup endpoint | `backend/main.py`, `Caddyfile`, `docker-compose.yml` |
| MCP tools / connect docs | `mcp/`, `/mcp` page, `backend/seo/llms.txt` |
| SEO copy / markdown mirrors | `backend/seo/`, `/guide.md`, `/index.md`, `/report.md` |
| Deploy | `docker-compose.yml`, `Caddyfile`, `AGENTS.md` |
| Agent start | `AGENTS.md` |
| Local product baseline | `docs/product-specs.md` if present |
| Local git flow | `AGENTS.md`, or `docs/git.md` if present |
| Local deploy runbook | `docs/deploy.md` if present |

## Ripwire

Ripwire is a local tool. It may be missing on GitHub. This local copy is v0.7.3.

Use it first in every session and task before broad grep or read.

```bash
.tools/ripwire . --for="<task>"
.tools/ripwire . --for="<task>" --given=<symbol>
.tools/ripwire . --recall="<task>"
.tools/ripwire . --pack-task="<task>"
.tools/ripwire . --exemplar="<subtask>"
.tools/ripwire . --edit-check=<symbol>
.tools/ripwire . --situ
.tools/ripwire . --quality-delta
```

`--for` and `--pack-task` use the v0.7.3 default token budget. Add `--token-budget=N` only when needed.

Put long-lived notes in `.ripwire_notes`. Do not store temporary Ripwire numbers in this file.
