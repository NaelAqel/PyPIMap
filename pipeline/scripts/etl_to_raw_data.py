import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import duckdb
import httpx
import pyarrow as pa
import pyarrow.parquet as pq
from google.cloud import bigquery


def get_last_packages(cwd):
    with httpx.Client(follow_redirects=True, timeout=None) as client:
        print("  Fetching package list from PyPI ... ", end="", flush=True)
        response = client.get(
            "https://pypi.org/simple/",
            headers={"Accept": "application/vnd.pypi.simple.v1+json"},
        )
        response.raise_for_status()
        data = response.json()
        print("Done.")

    print("  Writing `active_packages.parquet` ... ", end="", flush=True)
    pq.write_table(
        pa.table(
            {
                "name": [row["name"] for row in data["projects"]],
                "normalized_name": [
                    re.sub(r"[-_.]+", "-", row["name"]).lower()
                    for row in data["projects"]
                ],
            }
        ),
        f"{cwd}/pipeline/staging/active_packages.parquet",
        compression="ZSTD",
    )
    print("Done.")


def get_missed_raw_dates(cwd):
    start_date = date(2005, 3, 21)
    end_date = datetime.now(timezone.utc).date() - timedelta(days=1)

    return [
        day
        for day in (
            start_date + timedelta(days=i)
            for i in range((end_date - start_date).days + 1)
        )
        if not Path(
            f"{cwd}/pipeline/staging/raw_data/year={day.year}/month={day.month:02d}/{day.day:02d}.parquet"
        ).exists()
    ]


def _fetch_owner_author(client, normalized_name):
    """Return Owner usernames or None. Fail-open on errors / missing project."""
    for attempt in range(3):
        try:
            response = client.get(f"https://pypi.org/pypi/{normalized_name}/json")
            if response.status_code == 404:
                return None
            if response.status_code == 429:
                time.sleep(2**attempt)
                continue
            response.raise_for_status()
            payload = response.json()
            roles = (payload.get("ownership") or {}).get("roles") or []
            owners = sorted(
                {r["user"] for r in roles if r.get("role") == "Owner" and r.get("user")}
            )
            return ", ".join(owners) if owners else None
        except Exception as exc:  # noqa: BLE001 - fail-open for one name
            if attempt == 2:
                print(f"\n    warn: owner fetch failed for {normalized_name}: {exc}")
                return None
            time.sleep(2**attempt)
    return None


def fill_owner_authors_stage(cwd, duck_conn, owner_cache):
    """Distinct null-author names in tmp.parquet → owner_authors.parquet.

    Join key is normalized_name. Only successful Owner fills are written.
    owner_cache is shared across days in one ETL run to avoid re-fetches.
    """
    stage_path = f"{cwd}/pipeline/staging/owner_authors.parquet"
    names = [
        row[0]
        for row in duck_conn.execute(
            f"""
            select distinct normalized_name
            from '{cwd}/pipeline/staging/tmp.parquet'
            where author is null or trim(author) = ''
            """
        ).fetchall()
    ]

    if not names:
        pq.write_table(
            pa.Table.from_pylist(
                [],
                schema=pa.schema(
                    [
                        ("normalized_name", pa.string()),
                        ("owner_author", pa.string()),
                    ]
                ),
            ),
            stage_path,
            compression="ZSTD",
        )
        print("  Owner fallback: no empty authors in tmp.")
        return

    filled = []
    to_fetch = []
    for normalized_name in names:
        if normalized_name in owner_cache:
            cached = owner_cache[normalized_name]
            if cached:
                filled.append(
                    {"normalized_name": normalized_name, "owner_author": cached}
                )
            continue
        to_fetch.append(normalized_name)

    print(
        f"  Owner fallback: {len(to_fetch)} to fetch "
        f"({len(names) - len(to_fetch)} cache hits) ... ",
        end="",
        flush=True,
    )

    with httpx.Client(follow_redirects=True, timeout=30.0) as client:
        for normalized_name in to_fetch:
            owner = _fetch_owner_author(client, normalized_name)
            owner_cache[normalized_name] = owner
            if owner:
                filled.append(
                    {"normalized_name": normalized_name, "owner_author": owner}
                )

    pq.write_table(
        pa.Table.from_pylist(
            filled,
            schema=pa.schema(
                [
                    ("normalized_name", pa.string()),
                    ("owner_author", pa.string()),
                ]
            ),
        ),
        stage_path,
        compression="ZSTD",
    )
    print(f"Done ({len(filled)} filled).")


def elt_bigquery_to_raw_data(cwd, missing_dates=None):
    missing_dates = missing_dates or []

    if not missing_dates:
        print("  All raw data present - skip BigQuery extract.")
        return []

    print("  Connecting to BigQuery ... ", end="", flush=True)
    client = bigquery.Client(project="syncfolderstogdrive")
    print("Done.")

    with open(f"{cwd}/pipeline/sql/bigquery.sql", "r") as f:
        bigquery_query = f.read()

    with open(f"{cwd}/pipeline/sql/merged_to_raw_data.sql", "r") as f:
        add_active_column_query = f.read()

    raw_schema = pa.schema(
        [
            ("package_name", pa.string()),
            ("normalized_name", pa.string()),
            ("author", pa.string()),
            ("source_url", pa.string()),
            ("requires_dist", pa.list_(pa.string())),
            ("version", pa.string()),
            ("upload_date", pa.timestamp("us", tz="UTC")),
        ]
    )

    owner_cache = {}

    with duckdb.connect() as duck_conn:
        for day in missing_dates:
            start_date, end_date = (
                day.strftime("%Y-%m-%d"),
                (day + timedelta(days=1)).strftime("%Y-%m-%d"),
            )
            print(f"  BigQuery {start_date} ... ", end="", flush=True)
            data = client.query(
                bigquery_query.format(start_date=start_date, end_date=end_date)
            )
            print("Done.")

            output_dir = Path(
                f"{cwd}/pipeline/staging/raw_data/year={day.year}/month={day.month:02d}"
            )
            output_dir.mkdir(parents=True, exist_ok=True)

            print(
                f"  Writing year={day.year}/month={day.month:02d}/{day.day:02d}.parquet ... ",
                end="",
                flush=True,
            )
            with pq.ParquetWriter(
                f"{cwd}/pipeline/staging/tmp.parquet", raw_schema, compression="ZSTD"
            ) as writer:
                for page in data.result(page_size=10_000).pages:
                    rows = [{key: value for key, value in row.items()} for row in page]
                    if rows:
                        writer.write_table(
                            pa.Table.from_pylist(rows, schema=raw_schema)
                        )
            print("Done.")

            fill_owner_authors_stage(cwd, duck_conn, owner_cache)

            duck_conn.execute(
                add_active_column_query.format(
                    cwd=cwd,
                    file_name=f"{output_dir.resolve()!s}/{day.day:02d}.parquet",
                )
            )
            print(
                f"  Merged year={day.year}/month={day.month:02d}/{day.day:02d}.parquet."
            )

    return missing_dates


def main(cwd):
    get_last_packages(cwd)
    return elt_bigquery_to_raw_data(cwd=cwd, missing_dates=get_missed_raw_dates(cwd))


if __name__ == "__main__":
    base_folder = Path(__file__).resolve().parent.parent.parent

    main(str(base_folder.resolve()))
