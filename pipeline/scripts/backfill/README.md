# Historical author / Source backfill

Local parquet rewrite + server cutover notes. **Not** part of daily ETL.

Gitignored:

- `pipeline/staging/backfill/` (patch / owners)
- `pipeline/staging/author_source_soft_fill.parquet` (built on the server, not committed)
- `raw_data_v2/` / `raw_data_old/`

## Already done locally

1. `run.py patch` → BigQuery Credits Author + forge Source patch
2. `run.py owners` → PyPI JSON Owner map for still-empty authors
3. `run.py rewrite` → all day files (and `--day YYYY-MM-DD` for late ETL days)
4. Flip: `raw_data` → `raw_data_old`, `raw_data_v2` → `raw_data`
5. Commit / push rewritten `raw_data` + backfill scripts

## Server cutover (keep this window short)

1. Push/merge to `dev` and `git pull` on the server (rewritten `raw_data/` must be present)
2. **Rename DB column first** (old API: `home_page`; new API: `source_url`):

   ```bash
   docker compose exec -T postgres_db \
     psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
     -f - < pipeline/scripts/backfill/pg_rename_home_page.sql
   ```

   Adjust service/user/db names to match the box.

3. Recreate app stack with a **clean frontend** (delete old frontend build/volume, then up).
4. Smoke-test. Source may still show old homepage strings until soft update.
5. Avoid daily ETL during this window.

## Soft updates (manual, after site is fine)

Does **not** bump `updated_at` / `inserted_at`. See `pg_soft_update_author_source.sql`.

Build the slim fill **on the server** from rewritten `raw_data/`, load it into Postgres, then run the UPDATE. Do not commit the fill parquet.

### A) Build fill parquet on the server (pipeline container)

```bash
docker compose --profile cron run --rm --no-deps pipeline python -u - <<'PY'
import duckdb
from pathlib import Path

raw = Path("/app/pipeline/staging/raw_data").resolve()
out = Path("/app/pipeline/staging/author_source_soft_fill.parquet").resolve()

con = duckdb.connect()
con.execute("set memory_limit = '1GB'")
con.execute("set threads = 1")
con.execute(f"""
copy (
  select distinct
    normalized_name,
    version,
    author,
    source_url
  from read_parquet('{raw.as_posix()}/**/*.parquet', hive_partitioning=true)
) to '{out.as_posix()}' (format parquet, compression 'zstd')
""")
n = con.execute(f"select count(*) from read_parquet('{out.as_posix()}')").fetchone()[0]
print(f"wrote {out} rows={n:,} size_mb={out.stat().st_size / 1e6:.1f}")
PY
```

### B) Load fill into Postgres

```bash
docker compose --profile cron run --rm --no-deps pipeline python -u - <<'PY'
from pathlib import Path
import duckdb, os

fill = Path("/app/pipeline/staging/author_source_soft_fill.parquet")
if not fill.exists():
    raise SystemExit(f"missing {fill} - run step A first")

url = (
    f"postgresql://{os.environ['POSTGRES_USER']}:{os.environ['POSTGRES_PASSWORD']}"
    f"@{os.environ['POSTGRES_HOST']}:{os.environ.get('POSTGRES_PORT', '5432')}"
    f"/{os.environ['POSTGRES_DB']}"
    f"?sslmode={os.environ.get('POSTGRES_SSLMODE', 'prefer')}"
)

con = duckdb.connect()
con.execute("install postgres; load postgres;")
con.execute(f"attach '{url}' as pg (type postgres, read_write)")
con.execute("set memory_limit = '1GB'")
con.execute("set threads = 1")
con.execute(f"""
create or replace table pg.pypi.author_source_soft_fill as
select normalized_name, version, author, source_url
from read_parquet('{fill.as_posix()}')
""")
print(
    "loaded author_source_soft_fill",
    con.execute("select count(*) from pg.pypi.author_source_soft_fill").fetchone()[0],
)
PY
```

### C) Run soft UPDATE

```bash
docker compose exec -T postgres_db \
  psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -f - < pipeline/scripts/backfill/pg_soft_update_author_source.sql
```

### D) Validate

- Spot-check UI / `GET /package/api/{name}` for `author` and `source_url`
- Confirm `updated_at` did not jump for untouched packages
- Close the author ticket when satisfied
- Optional: `rm pipeline/staging/author_source_soft_fill.parquet` on the server

## Later cleanup (new branch)

Delete `pipeline/scripts/backfill/` (and optional plan doc). Remove local `raw_data_old` after soft update is done.

## Files

| File | When |
|------|------|
| `run.py` / `author_source_patch.sql` / `check_filled.py` | Local parquet rewrite |
| `pg_rename_home_page.sql` | Server cutover (fast) |
| `pg_soft_update_author_source.sql` | Server soft fill (after site OK) |
| `pipeline/staging/author_source_soft_fill.parquet` | Built on server only (gitignored) |
