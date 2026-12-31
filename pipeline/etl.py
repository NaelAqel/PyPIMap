import argparse
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pipeline.scripts.etl_to_raw_data import main as etl_to_raw
from pipeline.scripts.fill_pg import main as fill_pg
from pipeline.scripts.fill_pg import pending_pg_dates

# start the logger
logger = logging.getLogger(__name__)


def _run_report(cwd, DB_URL):
    today = datetime.now(timezone.utc).date()
    if today.day != 1:
        return
    from pipeline.scripts.build_report import build_report

    month_start = (today - timedelta(days=1)).replace(day=1)
    logger.info("-------- REPORT MONTH --------")
    try:
        build_report(
            cwd=Path(cwd),
            db_url=DB_URL,
            period_type="month",
            period_start=month_start.isoformat(),
            snapshot_source="db",
        )
    except Exception:
        logger.exception("Monthly report failed")
        raise
    if today.month == 1:
        year = today.year - 1
        logger.info("-------- REPORT YEAR --------")
        try:
            build_report(
                cwd=Path(cwd),
                db_url=DB_URL,
                period_type="year",
                period_start=f"{year}-01-01",
                snapshot_source="db",
            )
        except Exception:
            logger.exception("Yearly report failed")
            raise


def main(cwd, DB_URL, seed_only=False, recreate_tables=False):
    # config the logger
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - [%(levelname)s] - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    # scilent httpx logging
    logging.getLogger("httpx").setLevel(logging.WARNING)

    try:
        processed_dates = None

        if not seed_only:
            logger.info("-------- EXTRACT --------")
            processed_dates = etl_to_raw(cwd)

        logger.info("-------- FILL POSTGRES --------")
        # fill all dates that were processed or are pending
        dates = sorted(set(processed_dates or []) | set(pending_pg_dates(cwd)))
        fill_pg(cwd, DB_URL, recreate_tables, dates or None)
        logger.info("-------- PACKAGE ETL OK --------")
    except Exception:
        logger.exception("Error happened")
        raise

    # Galaxy tiles AFTER package ETL succeeds.
    # Fail-open: never raise into the package path; keep yesterday's artifacts.
    try:
        from pipeline.scripts.run_galaxy_post_etl import main as galaxy_post

        logger.info("-------- GALAXY (fail-open) --------")
        galaxy_post(fail_open=True, db_url=DB_URL)
    except Exception as ge:  # noqa: BLE001 - fail-open must not block package ETL
        logger.warning("Galaxy post-ETL failed (fail-open; ETL still OK): %s", ge)

    if not seed_only:
        logger.info("-------- REPORT --------")
        _run_report(cwd, DB_URL)


if __name__ == "__main__":
    # Will get the pg info by argparse or env
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--user", default=os.environ.get("POSTGRES_USER_WRITE", "user_write")
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("POSTGRES_PASSWORD_WRITE", "user_write_password"),
    )
    parser.add_argument(
        "--host", default=os.environ.get("POSTGRES_HOST", "postgres_db")
    )
    parser.add_argument("--name", default=os.environ.get("POSTGRES_DB", "pg_db"))
    parser.add_argument("--port", default="5432")
    parser.add_argument(
        "--sslmode", default=os.environ.get("POSTGRES_SSLMODE", "prefer")
    )
    parser.add_argument(
        "--seed-only", action="store_true", help="Skip `script/etl_to_raw_data`"
    )
    # this parameter to be added in case of changing production tables definitions
    parser.add_argument(
        "--recreate-tables", action="store_true", help="Change pg tables definitions"
    )
    args = parser.parse_args()

    base_folder = Path(__file__).resolve().parent.parent

    main(
        str(base_folder.resolve()),
        f"postgresql://{args.user}:{args.password}@{args.host}:{args.port}/{args.name}?sslmode={args.sslmode}",
        args.seed_only,
        args.recreate_tables,
    )
