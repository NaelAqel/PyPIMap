# Daily ETL design

How PyPIMap turns BigQuery days into Postgres state on a small host (Hetzner CX23, ~4 GB RAM).

This is the design note for the **daily** path. Full rebuild (`--recreate-tables`) is a separate full-history job and is only sketched at the end.

Code:

| Piece | Path |
|---|---|
| Cron wrapper | `pipeline/run_etl.sh` |
| Orchestrator | `pipeline/etl.py` |
| Extract | `pipeline/scripts/etl_to_raw_data.py` |
| BigQuery day SQL | `pipeline/sql/bigquery.sql` |
| Day merge SQL | `pipeline/sql/merged_to_raw_data.sql` |
| Load | `pipeline/scripts/fill_pg.py` |
| Daily DuckDB SQL | `pipeline/sql/duckdb_to_pg.sql` |
| Scores / analyze | `pipeline/sql/pg_direct.sql` |

---

## Constraint

DuckDB runs with `memory_limit = '1GB'`, `threads = 1`, spill dir `pipeline/staging/duckdb_tmp`.

Scanning `raw_data/**/*.parquet` for every changed package OOMs on CX23. The daily load therefore **never** re-reads full parquet history. Each day updates Postgres from:

1. What Postgres already believes (after previous successful days)
2. That day's parquet file only

Temps are built and dropped in stages so peak RAM stays low.

---

## Run shape

```mermaid
flowchart TB
  subgraph cron ["run_etl.sh on /app/prod"]
    S1["1/5 pipeline.etl"]
    S2["2/5 GitHub token"]
    S3["3/5 update /app/etl worktree"]
    S4["4/5 rsync raw_data prod to etl"]
    S5["5/5 commit/push daily_parquet_after_etl"]
    S1 --> S2 --> S3 --> S4 --> S5
  end

  subgraph etl ["etl.py inside 1/5"]
    E[Extract to parquet] --> L[Fill Postgres] --> G[Galaxy fail-open]
  end

  S1 --> etl
```

- Extract / load failure fails the run.
- Galaxy failure does **not** fail package ETL.
- Cron only publishes `raw_data/` to the Kaggle branch. Fresh `active_packages.parquet` from the PyPI Simple API stays on the server under prod staging.

---

## Which days get loaded

```mermaid
flowchart LR
  A[Newly extracted days] --> U[Union]
  B[Pending: parquet on disk not in watermark] --> U
  U --> C[Sort ascending]
  C --> D["fill_pg one day per DuckDB session"]
  D --> E[Commit]
  E --> F[Append day to pg_applied_dates.txt]
```

Watermark: `pipeline/staging/pg_applied_dates.txt` on **prod only** (gitignored).

| Rule | Why |
|---|---|
| Mark only after that day's PG commit succeeds | Crash mid-day can retry without lying that PG has the day |
| Pending = existing parquet days not in the set | Catch up after a skipped or failed PG load without inventing missing files |
| Process pending in date order | Inductive load assumes earlier days are already in Postgres |

Missing parquet on disk is simply not loaded (nothing to apply).

---

## One day inside DuckDB

```mermaid
flowchart TB
  PQ["day.parquet"] --> DR[daily_raw]
  DR --> IDX["INSERT new indecies"]
  DR --> CP[changed_packages]

  CP --> KV[known_versions]
  DR --> PS[package_stats]
  KV --> PS
  DR --> VC[version_candidates]
  META[(Postgres metadata + metadata_cdc)] --> KV
  META --> PS
  META --> VC

  VC --> LR[last_records]
  PS --> LR
  LR --> D1["DROP known_versions package_stats version_candidates"]

  DR --> CDC["INSERT metadata_cdc"]
  CDC --> D2["DROP daily_raw"]

  LR --> MD["UPSERT metadata"]
  LR --> DEP[dependencies]
  PC[(package_connections)] --> DEP
  DEP --> D3["DROP last_records"]

  CP --> OD[old_dependencies]
  PC --> OD
  DEP --> CONN["UPSERT package_connections"]
  OD --> CONN
  CONN --> D4["DROP old_dependencies dependencies changed_packages"]
```

Then `pg_direct.sql` refreshes `importance_score` and runs `ANALYZE`. Then commit + watermark.

---

## Extract (one missing day)

Order inside `etl_to_raw_data.py`:

1. BigQuery via `bigquery.sql` → `pipeline/staging/tmp.parquet`  
   - Display `author` = Credits rule (`author`, else name before `<` in `author_email`).  
   - `source_url` = forge-aware Source from `project_urls` / forge legacy `home_page` (not a generic homepage).
2. Owner fallback for rows still missing `author`: distinct `normalized_name` → PyPI JSON `ownership.roles` (Owner only) → `pipeline/staging/owner_authors.parquet`. Fail-open; cache across days in the same run.
3. `merged_to_raw_data.sql` writes the day file: left-join Owners on the tmp branch (`coalesce(author, owner_author)`), set `is_active_package` from `active_packages.parquet`, append deactivation rows from existing history when needed.

Historical parquet rewrite / PG column rename `home_page` → `source_url` / silent backfill is out of the daily path (see `docs/plan-author-backfill.md`).

---

## Logic per stage

### `daily_raw`

**Purpose:** One calendar day's rows, already cleaned in extract.

**How:** Read only `year={y}/month={m}/{d}.parquet`. Distinct on the extract schema. This is the only parquet touch for the daily path.

**Drop:** After `metadata_cdc` insert (CDC and induction temps that need today are done).

### `changed_packages`

**Purpose:** Scope every later join to packages that appear today.

**How:** `daily_raw` ⨝ `indecies`. New names get IDs inserted into `indecies` first (ordered by first upload in the day).

**Drop:** End of the DuckDB script.

### `known_versions`

**Purpose:** Versions Postgres already knows, so `releases_count` only increments for truly new version strings today.

**How:** Distinct `(normalized_name, version)` from `metadata_cdc` for changed names, union `metadata.active_version` (covers edge cases where active is set but CDC history is thin).

**Drop:** Right after `last_records` exists.

### `package_stats`

**Purpose:** Cheap aggregates without a full history window.

| Field | How |
|---|---|
| `releases_count` | New package: distinct versions in `daily_raw`. Else: `metadata.releases_count` + distinct today versions not in `known_versions` |
| `first_upload_date` | `least(metadata.first, min(today))` (or today-only if new) |
| `last_upload_date` | `greatest(metadata.last, max(today))` (or today-only if new) |
| `daily_is_active` | Any today's `is_active_package` for that name (from extract, which used the server's PyPI active list) |

**Drop:** Right after `last_records` exists.

### `version_candidates`

**Purpose:** Tiny set for PEP 440: previous active row plus today's rows.

| Branch | How |
|---|---|
| From metadata | `active_version`, no `requires_dist`, `from_metadata = true` |
| From today | Full daily row including `requires_dist`, `from_metadata = false` |

Casts: `null::varchar[]` for requires_dist on the metadata branch; align `last_upload_date` to timestamptz for `UNION ALL` with parquet.

**Drop:** Right after `last_records` exists.

### `last_records`

**Purpose:** One winner row per changed package for metadata upsert and dependency work.

**How:**

| Field | Rule |
|---|---|
| `version` / active | Same PEP 440 order as before, but only over `version_candidates` (column `v`), then `upload_date`, `inserted_at` |
| Counts / first / last | From `package_stats` |
| `is_active_package` | Prefer today's active flag when present (`coalesce(daily_is_active, winner)`), so the catalog tracks the current PyPI active set even if the winning version row is still the old metadata row |
| `from_metadata` | Whether the PEP 440 winner was the metadata branch (drives deps) |
| `requires_dist` | Present only when a today row wins; null when metadata still wins |

Compared to the old full-history scan: version, release counts, and upload bounds match when prior Postgres state is complete. Active-flag refresh from today is intentional.

**Drop:** After `dependencies` is built.

### `metadata_cdc`

**Purpose:** Append-only history of meaningful state changes.

**How:** Incremental: today's ordered rows vs last CDC state for that name. Does **not** need a full parquet rewrite.

### `metadata` upsert

**Purpose:** Current package profile for the API and Galaxy.

**How:** Upsert from `last_records`; skip write when the row is unchanged (`IS DISTINCT FROM` on the tracked columns).

### `dependencies`

**Purpose:** Depends-on edges for packages whose active row we can describe.

| Case | How |
|---|---|
| Today wins (`requires_dist` present) | Parse `requires_dist`, resolve parent names, keep only active parents |
| Metadata still wins (`from_metadata`) | Reuse existing `package_connections` depends_on ID arrays (no `requires_dist` on hand), then **drop parents that are inactive** using the same rule as parse: `coalesce(today's last_records.is_active, metadata.is_active, false)` |

### `old_dependencies` + `package_connections`

**Purpose:** Update depends_on for changed packages and used_by for packages they used to / now depend on.

**How:** Differential rebuild: compare old edges vs new `dependencies`, re-aggregate arrays and counts for the affected ID set only.

---

## After DuckDB

1. `pg_direct.sql` - set `importance_score = used_by_core + 0.3 * used_by_optional`, `ANALYZE` main tables
2. Commit the transaction
3. Append the day to `pg_applied_dates.txt`

---

## Full recreate (not the daily path)

`--recreate-tables` still uses the migration SQL that can read full history. That path is for schema changes / rebuilds on a machine that can afford it. Daily cron stays inductive.
