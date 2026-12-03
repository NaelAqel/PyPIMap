"""Validate backfill staging parquet (patch + owners). Optional live PyPI spot-check.

From repo root:

  docker compose --profile cron run --rm --no-deps pipeline \\
    python -u -m pipeline.scripts.backfill.check_filled

  python -u -m pipeline.scripts.backfill.check_filled [--http-sample 20]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import duckdb
import httpx

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
BACKFILL = ROOT / "pipeline" / "staging" / "backfill"
RAW = ROOT / "pipeline" / "staging" / "raw_data"
PATCH = BACKFILL / "author_source_patch.parquet"
OWNERS = BACKFILL / "owner_authors.parquet"


def _fail(msg: str) -> None:
    print(f"FAIL: {msg}")
    raise AssertionError(msg)


def _ok(msg: str) -> None:
    print(f"OK: {msg}")


def check_patch(con: duckdb.DuckDBPyConnection) -> None:
    if not PATCH.exists():
        _fail(f"missing {PATCH}")
    n, has_author, has_source, both_null, empty_author, dup_keys = con.execute(
        f"""
        select
          count(*),
          count(*) filter (where author_bq is not null),
          count(*) filter (where source_url is not null),
          count(*) filter (where author_bq is null and source_url is null),
          count(*) filter (where author_bq is not null and trim(author_bq) = ''),
          (
            select count(*)
            from (
              select normalized_name, version
              from '{PATCH.as_posix()}'
              group by 1, 2
              having count(*) > 1
            )
          )
        from '{PATCH.as_posix()}'
        """
    ).fetchone()
    if n <= 0:
        _fail("patch is empty")
    if both_null:
        _fail(f"patch has {both_null} rows with both author_bq and source_url null")
    if empty_author:
        _fail(f"patch has {empty_author} empty-string author_bq")
    if dup_keys:
        _fail(f"patch has {dup_keys} duplicate (normalized_name, version) keys")
    not_http, forge = con.execute(
        f"""
        select
          count(*) filter (
            where source_url is not null and source_url not like 'http%'
          ),
          count(*) filter (
            where source_url is not null and (
              lower(source_url) like '%github.com%'
              or lower(source_url) like '%gitlab.com%'
              or lower(source_url) like '%codeberg.org%'
              or lower(source_url) like '%bitbucket.org%'
            )
          )
        from '{PATCH.as_posix()}'
        """
    ).fetchone()
    _ok(
        f"patch rows={n:,} author={has_author:,} source={has_source:,} "
        f"forge_host={forge:,} non_http_source={not_http:,}"
    )
    if has_source and forge == 0:
        _fail("source_url present but none look like known forge hosts")


def check_owners(con: duckdb.DuckDBPyConnection) -> None:
    if not OWNERS.exists():
        _fail(f"missing {OWNERS}")
    n, n_names, null_empty, emailish, dups = con.execute(
        f"""
        select
          count(*),
          count(distinct normalized_name),
          count(*) filter (
            where owner_author is null or trim(owner_author) = ''
          ),
          count(*) filter (
            where owner_author like '%<%'
              or owner_author like '%@%'
              or lower(owner_author) like 'http://%'
              or lower(owner_author) like 'https://%'
          ),
          (
            select count(*)
            from (
              select normalized_name
              from '{OWNERS.as_posix()}'
              group by 1
              having count(*) > 1
            )
          )
        from '{OWNERS.as_posix()}'
        """
    ).fetchone()
    if n <= 0:
        _fail("owners is empty")
    if n != n_names:
        _fail(f"owners name mismatch rows={n} distinct={n_names}")
    if null_empty:
        _fail(f"owners has {null_empty} null/empty owner_author")
    if dups:
        _fail(f"owners has {dups} duplicate normalized_name")
    if emailish:
        _fail(f"owners has {emailish} rows that look like email/url, not usernames")
    _ok(f"owners rows={n:,} (unique names, non-empty owner_author)")


def check_owners_subset_of_missing(con: duckdb.DuckDBPyConnection) -> None:
    """Owners should only cover names still missing author after raw+patch."""
    missing, owner_rows, outside = con.execute(
        f"""
        with missing as (
          select distinct r.normalized_name as normalized_name
          from read_parquet(
            '{RAW.as_posix()}/**/*.parquet', hive_partitioning=true
          ) r
          left join '{PATCH.as_posix()}' p
            on r.normalized_name = p.normalized_name and r.version = p.version
          where coalesce(nullif(trim(r.author), ''), p.author_bq) is null
        )
        select
          (select count(*) from missing),
          (select count(*) from '{OWNERS.as_posix()}'),
          (
            select count(*)
            from '{OWNERS.as_posix()}' o
            where not exists (
              select 1 from missing m where m.normalized_name = o.normalized_name
            )
          )
        """
    ).fetchone()
    if outside:
        _fail(f"{outside} owner rows are outside the missing-author name set")
    _ok(
        f"owners ⊆ missing-author names "
        f"(missing={missing:,}, filled={owner_rows:,}, "
        f"null/404/no-Owner≈{missing - owner_rows:,})"
    )


def check_http_sample(con: duckdb.DuckDBPyConnection, sample: int) -> None:
    if sample <= 0:
        return
    rows = con.execute(
        f"""
        select normalized_name, owner_author
        from '{OWNERS.as_posix()}'
        using sample {int(sample)}
        """
    ).fetchall()
    if not rows:
        _fail("http sample empty")
    mismatches = 0
    checked = 0
    with httpx.Client(follow_redirects=True, timeout=30.0) as client:
        for name, stored in rows:
            r = client.get(f"https://pypi.org/pypi/{name}/json")
            if r.status_code == 404:
                print(f"  warn: {name} 404 now (stored={stored!r})")
                continue
            r.raise_for_status()
            roles = (r.json().get("ownership") or {}).get("roles") or []
            owners = sorted(
                {x["user"] for x in roles if x.get("role") == "Owner" and x.get("user")}
            )
            expected = ", ".join(owners) if owners else None
            checked += 1
            if expected != stored:
                mismatches += 1
                print(f"  mismatch {name}: stored={stored!r} live={expected!r}")
    if mismatches:
        _fail(f"http spot-check mismatches={mismatches}/{checked}")
    _ok(f"http spot-check matched {checked}/{len(rows)} (skipped 404s)")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--http-sample",
        type=int,
        default=20,
        help="live PyPI JSON checks against random owner rows (0 to skip)",
    )
    p.add_argument(
        "--skip-missing-join",
        action="store_true",
        help="skip slow raw_data join that checks owners ⊆ missing set",
    )
    args = p.parse_args()
    con = duckdb.connect()
    try:
        check_patch(con)
        check_owners(con)
        if not args.skip_missing_join:
            check_owners_subset_of_missing(con)
        check_http_sample(con, args.http_sample)
    except AssertionError:
        sys.exit(1)
    print("all checks passed")


if __name__ == "__main__":
    main()
