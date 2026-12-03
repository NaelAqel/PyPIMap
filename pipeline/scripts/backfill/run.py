"""Local one-shot: rewrite raw_data → raw_data_v2 (author + source_url).

From repo root (Docker):

  docker compose --profile cron run --rm --no-deps pipeline \\
    python -u -m pipeline.scripts.backfill.run patch
  docker compose --profile cron run --rm --no-deps pipeline \\
    python -u -m pipeline.scripts.backfill.run owners [--workers 32]
  docker compose --profile cron run --rm --no-deps pipeline \\
    python -u -m pipeline.scripts.backfill.run rewrite [--limit N] [--workers 8]

  One day (owners merge + force rewrite; skip patch):

  docker compose --profile cron run --rm --no-deps pipeline \\
    python -u -m pipeline.scripts.backfill.run owners --day 2026-12-02
  docker compose --profile cron run --rm --no-deps pipeline \\
    python -u -m pipeline.scripts.backfill.run rewrite --day 2026-12-02

  Order matters: owners before rewrite (rewrite is one-shot).

Flip yourself: mv raw_data raw_data_old && mv raw_data_v2 raw_data

Not used by daily ETL. Do not commit staging parquet.
"""

from __future__ import annotations

import argparse
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path

import duckdb
import httpx
import pyarrow as pa
import pyarrow.parquet as pq
from google.cloud import bigquery

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
STAGING = ROOT / "pipeline" / "staging"
BACKFILL = STAGING / "backfill"
RAW = STAGING / "raw_data"
RAW_V2 = STAGING / "raw_data_v2"
PATCH = BACKFILL / "author_source_patch.parquet"
OWNERS = BACKFILL / "owner_authors.parquet"
SQL = HERE / "author_source_patch.sql"

REWRITE_SQL = """
copy (
  select
    r.package_name,
    r.normalized_name,
    coalesce(nullif(trim(r.author), ''), p.author_bq, o.owner_author) as author,
    p.source_url as source_url,
    r.requires_dist,
    r.version,
    r.upload_date,
    r.is_active_package,
    r.inserted_at
  from read_parquet('{src}') r
  left join patch p
    on r.normalized_name = p.normalized_name and r.version = p.version
  left join owners o
    on r.normalized_name = o.normalized_name
) to '{dst}' (format parquet, compression 'ZSTD');
"""

_OWNER_SCHEMA = pa.schema(
    [("normalized_name", pa.string()), ("owner_author", pa.string())]
)

# Per-process DuckDB with patch/owners loaded once (rewrite workers).
_rewrite_con: duckdb.DuckDBPyConnection | None = None


def _parse_day(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise SystemExit(f"bad --day {value!r} (want YYYY-MM-DD)") from exc


def _day_src(day: date) -> Path:
    return (
        RAW / f"year={day.year}" / f"month={day.month:02d}" / f"{day.day:02d}.parquet"
    )


def step_patch() -> None:
    BACKFILL.mkdir(parents=True, exist_ok=True)
    if PATCH.exists():
        PATCH.unlink()
    print("BigQuery patch ...", flush=True)
    client = bigquery.Client(project="syncfolderstogdrive")
    result = client.query(SQL.read_text()).result()
    cols = ["normalized_name", "version", "author_bq", "source_url"]
    schema = pa.schema([(c, pa.string()) for c in cols])
    n = 0
    next_mark = 500_000
    # Arrow batches - not row→dict→pylist (that path is glacial at ~10M rows).
    with pq.ParquetWriter(PATCH, schema, compression="ZSTD") as w:
        for batch in result.to_arrow_iterable():
            table = pa.Table.from_batches([batch]).select(cols).cast(schema)
            w.write_table(table)
            n += table.num_rows
            while n >= next_mark:
                print(f"  {next_mark:,} rows", flush=True)
                next_mark += 500_000
    print(f"wrote {PATCH} ({n:,} rows)", flush=True)


def _owner_from_json(client: httpx.Client, name: str) -> str | None:
    for attempt in range(3):
        try:
            r = client.get(f"https://pypi.org/pypi/{name}/json")
            if r.status_code == 404:
                return None
            if r.status_code == 429:
                time.sleep(2**attempt)
                continue
            r.raise_for_status()
            roles = (r.json().get("ownership") or {}).get("roles") or []
            owners = sorted(
                {x["user"] for x in roles if x.get("role") == "Owner" and x.get("user")}
            )
            return ", ".join(owners) if owners else None
        except Exception:  # noqa: BLE001
            if attempt == 2:
                return None
            time.sleep(2**attempt)
    return None


def _fetch_owner_one(client: httpx.Client, name: str) -> tuple[str, str | None]:
    return name, _owner_from_json(client, name)


def _write_owners_table(rows: list[dict[str, str]]) -> None:
    BACKFILL.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        pa.Table.from_pylist(rows, schema=_OWNER_SCHEMA), OWNERS, compression="ZSTD"
    )


def _load_owners_map() -> dict[str, str]:
    if not OWNERS.exists():
        return {}
    with duckdb.connect() as con:
        return {
            r[0]: r[1]
            for r in con.execute(
                f"""
                select normalized_name, owner_author
                from read_parquet('{OWNERS.as_posix()}')
                where nullif(trim(owner_author), '') is not null
                """
            ).fetchall()
        }


def step_owners(workers: int, day: date | None = None) -> None:
    if not PATCH.exists():
        raise SystemExit(f"missing {PATCH} - run: patch")
    BACKFILL.mkdir(parents=True, exist_ok=True)

    if day is not None:
        src = _day_src(day)
        if not src.exists():
            raise SystemExit(f"missing day file {src}")
        raw_glob = src.as_posix()
        print(
            f"Names still missing author on {day.isoformat()} ... ", end="", flush=True
        )
    else:
        raw_glob = f"{RAW.as_posix()}/**/*.parquet"
        print("Names still missing author ... ", end="", flush=True)

    with duckdb.connect() as con:
        names = [
            r[0]
            for r in con.execute(
                f"""
                select distinct r.normalized_name
                from read_parquet('{raw_glob}', hive_partitioning=true) r
                left join '{PATCH.as_posix()}' p
                  on r.normalized_name = p.normalized_name and r.version = p.version
                where coalesce(nullif(trim(r.author), ''), p.author_bq) is null
                order by 1
                """
            ).fetchall()
        ]
    print(f"{len(names)} (workers={workers})")

    existing = _load_owners_map() if day is not None else {}
    # Day mode: skip HTTP for names we already filled; full mode rebuilds the map.
    to_fetch = [n for n in names if n not in existing] if day is not None else names
    if day is not None:
        print(
            f"  already in owners={len(names) - len(to_fetch)}; fetch={len(to_fetch)}",
            flush=True,
        )

    if not to_fetch and day is None:
        _write_owners_table([])
        print(f"wrote {OWNERS} (0 filled)")
        return
    if not to_fetch and day is not None:
        print(f"no new Owner fetches; kept {OWNERS} ({len(existing)} rows)")
        return

    filled: list[dict[str, str]] = []
    done = 0
    limits = httpx.Limits(max_connections=workers, max_keepalive_connections=workers)
    with (
        httpx.Client(follow_redirects=True, timeout=30.0, limits=limits) as client,
        ThreadPoolExecutor(max_workers=workers) as pool,
    ):
        futures = [pool.submit(_fetch_owner_one, client, name) for name in to_fetch]
        for fut in as_completed(futures):
            name, owner = fut.result()
            done += 1
            if owner:
                filled.append({"normalized_name": name, "owner_author": owner})
            if done % 500 == 0 or (day is not None and done == len(to_fetch)):
                print(f"  {done}/{len(to_fetch)}", flush=True)

    if day is not None:
        for row in filled:
            existing[row["normalized_name"]] = row["owner_author"]
        out = [
            {"normalized_name": k, "owner_author": v}
            for k, v in sorted(existing.items())
        ]
        _write_owners_table(out)
        print(f"wrote {OWNERS} ({len(out)} total, +{len(filled)} new)")
    else:
        _write_owners_table(filled)
        print(f"wrote {OWNERS} ({len(filled)} filled)")


def _init_rewrite_worker(patch: str, owners: str) -> None:
    global _rewrite_con
    _rewrite_con = duckdb.connect()
    # Many processes: keep each DuckDB light.
    _rewrite_con.execute("set threads = 2")
    _rewrite_con.execute(
        f"create temp table patch as select * from read_parquet('{patch}')"
    )
    _rewrite_con.execute(
        f"create temp table owners as select * from read_parquet('{owners}')"
    )


def _rewrite_one(src: str, *, force: bool = False) -> str:
    """Return 'wrote' | 'skipped'. Uses process-local DuckDB from initializer."""
    assert _rewrite_con is not None
    src_path = Path(src)
    dst = RAW_V2 / src_path.relative_to(RAW)
    if dst.exists() and not force:
        return "skipped"
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    _rewrite_con.execute(
        REWRITE_SQL.format(src=src_path.as_posix(), dst=dst.as_posix())
    )
    return "wrote"


def step_rewrite(limit: int | None, workers: int, day: date | None = None) -> None:
    if not PATCH.exists():
        raise SystemExit(f"missing {PATCH}")
    if not OWNERS.exists():
        raise SystemExit(f"missing {OWNERS} - run: owners (before rewrite)")

    if day is not None:
        src = _day_src(day)
        if not src.exists():
            raise SystemExit(f"missing day file {src}")
        days = [src]
        force = True
    else:
        days = sorted(RAW.glob("year=*/month=*/*.parquet"))
        if limit is not None:
            days = days[:limit]
        force = False

    RAW_V2.mkdir(parents=True, exist_ok=True)
    label = day.isoformat() if day else f"{len(days)} days"
    print(f"rewrite {label} (workers={workers}{' force' if force else ''})")
    wrote = skipped = 0
    srcs = [str(p) for p in days]

    # One day: stay in-process (avoid forking just to load the full patch).
    if day is not None:
        _init_rewrite_worker(PATCH.as_posix(), OWNERS.as_posix())
        result = _rewrite_one(srcs[0], force=True)
        print(
            f"  done 1/1 (wrote={int(result == 'wrote')} skipped={int(result != 'wrote')})"
        )
        print(
            f"done wrote={int(result == 'wrote')} skipped={int(result != 'wrote')} -> {RAW_V2}"
        )
        return

    with ProcessPoolExecutor(
        max_workers=workers,
        initializer=_init_rewrite_worker,
        initargs=(PATCH.as_posix(), OWNERS.as_posix()),
    ) as pool:
        futures = [pool.submit(_rewrite_one, src) for src in srcs]
        for i, fut in enumerate(as_completed(futures), 1):
            result = fut.result()
            if result == "wrote":
                wrote += 1
            else:
                skipped += 1
            if i % 100 == 0:
                print(f"  done {i}/{len(srcs)} (wrote={wrote} skipped={skipped})")
    print(f"done wrote={wrote} skipped={skipped} -> {RAW_V2}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("step", choices=("patch", "owners", "rewrite"))
    p.add_argument("--limit", type=int, default=None, help="rewrite: first N days only")
    p.add_argument(
        "--day",
        type=str,
        default=None,
        help="YYYY-MM-DD: owners (merge) or rewrite (force) for one day only",
    )
    p.add_argument(
        "--workers",
        type=int,
        default=None,
        help="owners threads (default 32) or rewrite processes (default 8)",
    )
    args = p.parse_args()
    day = _parse_day(args.day) if args.day else None
    if args.step == "patch":
        if day is not None:
            raise SystemExit("patch has no --day (full BigQuery only)")
        step_patch()
    elif args.step == "owners":
        step_owners(args.workers if args.workers is not None else 32, day=day)
    else:
        if args.limit is not None and day is not None:
            raise SystemExit("use --day or --limit, not both")
        step_rewrite(
            args.limit, args.workers if args.workers is not None else 8, day=day
        )


if __name__ == "__main__":
    main()
