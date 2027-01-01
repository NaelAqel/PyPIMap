"""Build PyPIMap report data, Markdown, PDF, and PNG."""

from __future__ import annotations

import argparse
import base64
import html
import json
import os
import shutil
import subprocess
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
import psycopg


def _shift_month(value: date, months: int) -> date:
    index = value.year * 12 + value.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


def _parse_period(period_type: str, period_start: str) -> dict[str, Any]:
    start = date.fromisoformat(period_start)
    if period_type == "month":
        if start.day != 1:
            raise ValueError("month period_start must be the first day of the month")
        end = _shift_month(start, 1)
        previous_start = _shift_month(start, -1)
        period_text = start.strftime("%b %Y")
        end_label = period_text
        unit = "month"
        subtitle = (
            "A monthly snapshot of the Python package ecosystem: growth, "
            "releases, core dependencies, top authors, and open-source health."
        )
        title = f"PyPIMap Monthly Data Report: {period_text}"
    elif period_type == "year":
        if start.month != 1 or start.day != 1:
            raise ValueError("year period_start must be January 1")
        end = date(start.year + 1, 1, 1)
        previous_start = date(start.year - 1, 1, 1)
        period_text = str(start.year)
        end_label = f"Dec {start.year}"
        unit = "year"
        subtitle = (
            "A yearly snapshot of the Python package ecosystem: growth, releases, "
            "core dependencies, top authors, and open-source health."
        )
        title = f"PyPIMap Yearly Data Report: {period_text}"
    else:
        raise ValueError("period_type must be month or year")
    return {
        "period_type": period_type,
        "start": start,
        "end": end,
        "previous_start": previous_start,
        "previous_end": start,
        "period_text": period_text,
        "end_label": end_label,
        "unit": unit,
        "title": title,
        "subtitle": subtitle,
        "year": _shift_month(end, -1).year,
        "month": f"{_shift_month(end, -1).month:02d}",
        "previous_year": _shift_month(start, -1).year,
        "previous_month": f"{_shift_month(start, -1).month:02d}",
        "previous_start_year": previous_start.year,
        "previous_start_month": f"{previous_start.month:02d}",
    }


def _fill(template: str, values: dict[str, str]) -> str:
    for key, value in values.items():
        template = template.replace("{{" + key + "}}", value)
    if "{{" in template or "}}" in template:
        raise RuntimeError("Template has unresolved placeholders")
    return template


def _run_duckdb_sql(
    connection: duckdb.DuckDBPyConnection,
    query_file: Path,
    period: dict[str, Any],
    cwd: Any,
) -> dict[tuple[str, ...], list[tuple[Any, ...]]]:
    results: dict[tuple[str, ...], list[tuple[Any, ...]]] = {}
    with open(query_file, "r") as f:
        queries = f.read().split(";")
    for query in queries[:-1]:
        query = query.replace(
            "{period_start}",
            period["start"].strftime("%Y-%m-%d %H:%M:%S+00"),
        )
        query = query.replace(
            "{period_end}",
            period["end"].strftime("%Y-%m-%d %H:%M:%S+00"),
        )
        query = query.replace(
            "{previous_period_start}",
            period["previous_start"].strftime("%Y-%m-%d %H:%M:%S+00"),
        )
        query = query.replace("{year}", str(period["year"]))
        query = query.replace("{month}", period["month"])
        query = query.replace("{previous_year}", str(period["previous_year"]))
        query = query.replace("{previous_month}", period["previous_month"])
        query = query.replace(
            "{previous_start_year}", str(period["previous_start_year"])
        )
        query = query.replace("{previous_start_month}", period["previous_start_month"])
        query = query.replace("{cwd}", str(cwd))
        query = "\n".join(
            line for line in query.splitlines() if not line.strip().startswith("--")
        ).strip()
        cursor = connection.execute(query)
        if query.lower().startswith(("select", "with")):
            results[tuple(item[0] for item in cursor.description)] = cursor.fetchall()
    return results


def _run_postgres_sql(
    db_url: str, query_file: Path
) -> dict[tuple[str, ...], list[tuple[Any, ...]]]:
    results: dict[tuple[str, ...], list[tuple[Any, ...]]] = {}
    with open(query_file, "r") as f:
        queries = f.read().split(";")
    with psycopg.connect(db_url) as connection, connection.cursor() as cursor:
        for query in queries[:-1]:
            query = "\n".join(
                line for line in query.splitlines() if not line.strip().startswith("--")
            ).strip()
            cursor.execute(query)
            if query.lower().startswith(("select", "with")):
                results[tuple(item.name for item in cursor.description)] = (
                    cursor.fetchall()
                )
    return results


def _require_results(
    results: dict[tuple[str, ...], list[tuple[Any, ...]]],
    expected: tuple[tuple[str, ...], ...],
    label: str,
) -> list[list[tuple[Any, ...]]]:
    missing = [columns for columns in expected if columns not in results]
    if missing:
        raise RuntimeError(f"{label} missing result sets: {missing}")
    return [results[columns] for columns in expected]


def _load_active_current(
    connection: duckdb.DuckDBPyConnection,
    rows: list[tuple[Any, ...]],
) -> None:
    try:
        import pyarrow as pa
    except ImportError:
        connection.execute(
            "create or replace temp table active_current "
            "(normalized_name varchar, author varchar)"
        )
        if rows:
            connection.executemany("insert into active_current values (?, ?)", rows)
        return
    connection.register(
        "active_current_source",
        pa.Table.from_pydict(
            {
                "normalized_name": [str(row[0]) for row in rows],
                "author": [None if row[1] is None else str(row[1]) for row in rows],
            },
            schema=pa.schema(
                [
                    ("normalized_name", pa.string()),
                    ("author", pa.string()),
                ]
            ),
        ),
    )
    connection.execute(
        "create or replace temp table active_current as "
        "select normalized_name, author from active_current_source"
    )
    connection.unregister("active_current_source")


def _delta(current: float, previous: float, unit: str) -> str:
    if not previous:
        return f"n/a vs previous {unit}"
    change = 100.0 * (float(current) - float(previous)) / float(previous)
    return f"{change:+.1f}% vs previous {unit}"


def _faq_items(period_text: str, unit: str, cwd: Any) -> list[dict[str, str]]:
    return [
        {
            "question": item["question"],
            "answer": item["answer"].format(period_text=period_text, unit=unit),
        }
        for item in json.loads(
            Path(f"{cwd}/pipeline/templates/report_faq.json").read_text(
                encoding="utf-8"
            )
        )
    ]


def _build_period_report(
    period: dict[str, Any],
    snapshot_summary: tuple[Any, ...],
    top_depended: list[tuple[Any, ...]],
    previous_summary: tuple[Any, ...],
    new_packages: tuple[Any, ...],
    releases: tuple[Any, ...],
    active_updated: tuple[Any, ...],
    most_releases_rows: list[tuple[Any, ...]],
    top_authors_rows: list[tuple[Any, ...]],
    chart_rows: list[tuple[Any, ...]],
    cwd: Any,
) -> dict[str, Any]:
    return {
        "title": period["title"],
        "periodLabel": "Year" if period["period_type"] == "year" else "Month",
        "period": period["period_text"],
        "subtitle": period["subtitle"],
        "periodStart": f"{period['start'].isoformat()}T00:00:00Z",
        "periodEnd": f"{period['end'].isoformat()}T00:00:00Z",
        "stats": {
            "active": {
                "value": int(snapshot_summary[0]),
                "delta": _delta(
                    snapshot_summary[0], previous_summary[0], period["unit"]
                ),
                "note": (
                    f"Packages available on PyPI as of end of {period['period_text']}."
                ),
            },
            "links": {
                "value": int(snapshot_summary[1]),
                "delta": _delta(
                    snapshot_summary[1], previous_summary[1], period["unit"]
                ),
                "note": "Required dependencies between active packages.",
            },
            "newPackages": {
                "value": int(new_packages[0]),
                "delta": _delta(new_packages[0], new_packages[1], period["unit"]),
                "label": f"New packages in {period['period_text']}",
                "note": f"First released in {period['period_text']}.",
            },
            "releases": {
                "value": int(releases[0]),
                "delta": _delta(releases[0], releases[2], period["unit"]),
                "note": "Distinct versions uploaded in the period.",
            },
            "uniquePackages": {
                "value": int(releases[1]),
                "delta": _delta(releases[1], releases[3], period["unit"]),
                "note": "Packages with at least one new version in the period.",
            },
        },
        "chart": {
            "definition": (
                "Monthly totals for all packages, active and inactive, from "
                f"2005 to {period['end_label']}. Not cumulative."
            ),
            "endLabel": period["end_label"],
            "monthly": [
                {
                    "year": int(row[0]),
                    "month": int(row[1]),
                    "releases": int(row[2]),
                    "newPackages": int(row[3]),
                }
                for row in chart_rows
            ],
        },
        "dependedOn": [
            {
                "name": str(row[0]),
                "core": int(row[1]),
                "optional": int(row[2]),
            }
            for row in top_depended
        ],
        "mostReleases": [
            {"name": str(row[0]), "releases": int(row[1])} for row in most_releases_rows
        ],
        "topAuthors": [
            {
                "name": str(row[0]),
                "releases": int(row[1]),
                "packages": int(row[2]),
            }
            for row in top_authors_rows
        ],
        "health": {
            "sourcePct": float(snapshot_summary[2]),
            "activePct": float(active_updated[1]),
            "activePctLabel": f"Packages updated in {period['period_text']}",
            "healthNote": (
                f"Uploaded at least one new version in {period['period_text']}. "
                f"{int(active_updated[0]):,} active packages had a release."
            ),
        },
        "faq": _faq_items(period["period_text"], period["unit"], cwd),
        "files": {
            "pdf": f"/report-files/{period['period_type']}ly.pdf",
            "png": f"/report-files/{period['period_type']}ly.png",
        },
    }


def _table_rows(rows: list[list[str]]) -> str:
    return "".join(
        "<tr>"
        f'<td class="rank">{index}</td>'
        f"<td><strong>{html.escape(str(cols[0]))}</strong></td>"
        + "".join(
            f'<td class="num">{html.escape(str(value))}</td>' for value in cols[1:]
        )
        + "</tr>"
        for index, cols in enumerate(rows, 1)
    )


def _markdown_period(report: dict[str, Any], heading: str, cwd: Any) -> str:
    stats = report["stats"]
    return _fill(
        Path(f"{cwd}/pipeline/templates/report_period.md").read_text(encoding="utf-8"),
        {
            "HEADING": heading,
            "PERIOD": report["period"],
            "SUBTITLE": report["subtitle"],
            "PDF": report["files"]["pdf"],
            "PNG": report["files"]["png"],
            "DOI": "https://doi.org/10.34740/kaggle/ds/10945692",
            "ACTIVE": f"{int(stats['active']['value']):,}",
            "ACTIVE_DELTA": stats["active"]["delta"],
            "LINKS": f"{int(stats['links']['value']):,}",
            "LINKS_DELTA": stats["links"]["delta"],
            "NEW_VALUE": f"{int(stats['newPackages']['value']):,}",
            "NEW_DELTA": stats["newPackages"]["delta"],
            "RELEASES_VALUE": f"{int(stats['releases']['value']):,}",
            "RELEASES_DELTA": stats["releases"]["delta"],
            "UNIQUE_VALUE": f"{int(stats['uniquePackages']['value']):,}",
            "UNIQUE_DELTA": stats["uniquePackages"]["delta"],
            "CHART_DEFINITION": report["chart"]["definition"],
            "CHART_END": report["chart"]["endLabel"],
            "CHART_MONTHS": str(len(report["chart"]["monthly"])),
            "DEPENDED_ROWS": "\n".join(
                f"| {index} | [{row['name']}](https://pypimap.com/explore/"
                f"{row['name']}) | {int(row['core']):,} | "
                f"{int(row['optional']):,} |"
                for index, row in enumerate(report["dependedOn"], 1)
            ),
            "RELEASE_ROWS": "\n".join(
                f"| {index} | [{row['name']}](https://pypimap.com/explore/"
                f"{row['name']}) | {int(row['releases']):,} |"
                for index, row in enumerate(report["mostReleases"], 1)
            ),
            "AUTHOR_ROWS": "\n".join(
                f"| {index} | {row['name']} | "
                f"{int(row['releases']):,} | "
                f"{int(row['packages']):,} |"
                for index, row in enumerate(report["topAuthors"], 1)
            ),
            "SOURCE_PCT": f"{float(report['health']['sourcePct']):.1f}%",
            "ACTIVE_PCT_LABEL": report["health"]["activePctLabel"],
            "ACTIVE_PCT": f"{float(report['health']['activePct']):.1f}%",
            "HEALTH_NOTE": report["health"]["healthNote"],
            "FAQ_ROWS": "\n".join(
                f"**{item['question']}**\n\n{item['answer']}\n"
                for item in report["faq"]
            ),
        },
    )


def _build_markdown(data: dict[str, Any], cwd: Any) -> str:
    return _fill(
        Path(f"{cwd}/pipeline/templates/report.md").read_text(encoding="utf-8"),
        {
            "YEAR_SECTION": (
                _markdown_period(data["year"], "Last Year", cwd)
                if "year" in data
                else ""
            ),
            "MONTH_SECTION": (
                _markdown_period(data["month"], "Last Month", cwd)
                if "month" in data
                else ""
            ),
        },
    )


def _font_css(cwd: Any) -> str:
    rules = []
    for family, path, weight in (
        (
            "Source Sans 3",
            Path(f"{cwd}/frontend/public/fonts/source-sans-3.woff2"),
            "400 700",
        ),
        (
            "Source Serif 4",
            Path(f"{cwd}/frontend/public/fonts/source-serif-4.woff2"),
            "500 700",
        ),
    ):
        if not path.is_file():
            continue
        rules.append(
            "@font-face {"
            f"font-family:'{family}';font-style:normal;font-weight:{weight};"
            "font-display:block;src:url(data:font/woff2;base64,"
            f"{base64.b64encode(path.read_bytes()).decode('ascii')}) "
            "format('woff2');}"
        )
    return "\n".join(rules)


def _chart_svg(monthly: list[dict[str, Any]], end_label: str) -> str:
    width, height = 920, 240
    pad = {"top": 16, "right": 46, "bottom": 30, "left": 46}
    inner_w = width - pad["left"] - pad["right"]
    inner_h = height - pad["top"] - pad["bottom"]
    releases = [int(row["releases"]) for row in monthly]
    new_packages = [int(row["newPackages"]) for row in monthly]
    max_releases = max(releases) * 1.1 or 1
    min_new = min(new_packages) * 0.75
    max_new = max(new_packages) * 1.12 or 1
    if max_new == min_new:
        max_new = min_new + 1
    step = inner_w / len(monthly)
    bar_w = max(1.2, step * 0.62)

    def cx(index: int) -> float:
        return pad["left"] + index * step + step / 2

    def y_releases(value: int) -> float:
        return pad["top"] + inner_h - (value / max_releases) * inner_h

    def y_new(value: int) -> float:
        return (
            pad["top"] + inner_h - ((value - min_new) / (max_new - min_new)) * inner_h
        )

    parts = []
    for tick in (0, 0.25, 0.5, 0.75, 1):
        y = pad["top"] + inner_h - tick * inner_h
        left_label = f"{round((max_releases * tick) / 1000)}k"
        right_label = f"{(min_new + (max_new - min_new) * tick) / 1000:.1f}k"
        parts.append(
            f'<line x1="{pad["left"]}" y1="{y:.1f}" x2="{width - pad["right"]}" '
            f'y2="{y:.1f}" stroke="#2a2622" stroke-width="1" />'
            f'<text x="{pad["left"] - 8}" y="{y + 4:.1f}" text-anchor="end" '
            f'fill="#aea49a" font-size="11">{left_label}</text>'
            f'<text x="{width - pad["right"] + 8}" y="{y + 4:.1f}" '
            f'text-anchor="start" fill="#c4a574" font-size="11">{right_label}</text>'
        )
    for index, value in enumerate(releases):
        x = cx(index) - bar_w / 2
        y = y_releases(value)
        parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" '
            f'height="{pad["top"] + inner_h - y:.1f}" rx="1" fill="#554c43" />'
        )
    parts.append(
        '<polyline points="'
        + " ".join(
            f"{cx(index):.1f},{y_new(value):.1f}"
            for index, value in enumerate(new_packages)
        )
        + '" fill="none" stroke="#c4a574" stroke-width="2" '
        'stroke-linejoin="round" stroke-linecap="round" />'
    )
    parts.append(
        f'<circle cx="{cx(len(new_packages) - 1):.1f}" '
        f'cy="{y_new(new_packages[-1]):.1f}" r="3.6" fill="#c4a574" '
        'stroke="#1c1916" stroke-width="1.8" />'
    )
    for year in range(2005, int(monthly[-1]["year"]) + 1, 3):
        index = min((year - 2005) * 12 + 5, len(monthly) - 1)
        parts.append(
            f'<text x="{cx(index):.1f}" y="{height - 8}" text-anchor="middle" '
            f'fill="#aea49a" font-size="11">{year}</text>'
        )
    return (
        f'<svg class="chart-svg" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="Monthly releases and new packages chart, 2005 to '
        f'{html.escape(end_label)}">' + "".join(parts) + "</svg>"
    )


def _poster_html(report: dict[str, Any], png: bool, cwd: Any) -> str:
    stats = report["stats"]
    return _fill(
        Path(f"{cwd}/pipeline/templates/report_poster.html").read_text(
            encoding="utf-8"
        ),
        {
            "FONT_CSS": _font_css(cwd),
            "BODY_CLASS": "png" if png else "pdf",
            "TITLE": html.escape(report["title"]),
            "SUBTITLE": html.escape(report["subtitle"]),
            "PERIOD_LABEL": html.escape(report["periodLabel"]),
            "PERIOD": html.escape(str(report["period"])),
            "CHANGE_UNIT": "year" if report["periodLabel"] == "Year" else "month",
            "ACTIVE_VALUE": f"{int(stats['active']['value']):,}",
            "ACTIVE_DELTA": html.escape(stats["active"]["delta"]),
            "ACTIVE_DELTA_CLASS": (
                " down" if stats["active"]["delta"].startswith("-") else ""
            ),
            "ACTIVE_NOTE": html.escape(stats["active"]["note"]),
            "LINKS_VALUE": f"{int(stats['links']['value']):,}",
            "LINKS_DELTA": html.escape(stats["links"]["delta"]),
            "LINKS_DELTA_CLASS": (
                " down" if stats["links"]["delta"].startswith("-") else ""
            ),
            "LINKS_NOTE": html.escape(stats["links"]["note"]),
            "NEW_LABEL": html.escape(stats["newPackages"]["label"]),
            "NEW_VALUE": f"{int(stats['newPackages']['value']):,}",
            "NEW_DELTA": html.escape(stats["newPackages"]["delta"]),
            "NEW_DELTA_CLASS": (
                " down" if stats["newPackages"]["delta"].startswith("-") else ""
            ),
            "NEW_NOTE": html.escape(stats["newPackages"]["note"]),
            "RELEASES_VALUE": f"{int(stats['releases']['value']):,}",
            "RELEASES_DELTA": html.escape(stats["releases"]["delta"]),
            "RELEASES_DELTA_CLASS": (
                " down" if stats["releases"]["delta"].startswith("-") else ""
            ),
            "UNIQUE_VALUE": f"{int(stats['uniquePackages']['value']):,}",
            "UNIQUE_DELTA": html.escape(stats["uniquePackages"]["delta"]),
            "UNIQUE_DELTA_CLASS": (
                " down" if stats["uniquePackages"]["delta"].startswith("-") else ""
            ),
            "CHART_DEFINITION": html.escape(report["chart"]["definition"]),
            "CHART_SVG": _chart_svg(
                report["chart"]["monthly"], report["chart"]["endLabel"]
            ),
            "FAQ_HTML": "".join(
                f'<div class="faq-item"><div class="faq-q">'
                f"{html.escape(item['question'])}</div>"
                f"<p>{html.escape(item['answer'])}</p></div>"
                for item in report["faq"]
            ),
            "DEPENDED_ROWS": _table_rows(
                [
                    [
                        row["name"],
                        f"{int(row['core']):,}",
                        f"{int(row['optional']):,}",
                    ]
                    for row in report["dependedOn"]
                ]
            ),
            "RELEASE_ROWS": _table_rows(
                [
                    [row["name"], f"{int(row['releases']):,}"]
                    for row in report["mostReleases"]
                ]
            ),
            "AUTHOR_ROWS": _table_rows(
                [
                    [
                        row["name"],
                        f"{int(row['releases']):,}",
                        f"{int(row['packages']):,}",
                    ]
                    for row in report["topAuthors"]
                ]
            ),
            "SOURCE_PCT": f"{float(report['health']['sourcePct']):.1f}%",
            "ACTIVE_PCT": f"{float(report['health']['activePct']):.1f}%",
            "ACTIVE_PCT_LABEL": html.escape(report["health"]["activePctLabel"]),
            "HEALTH_NOTE": html.escape(report["health"]["healthNote"]),
            "DOI_URL": "https://doi.org/10.34740/kaggle/ds/10945692",
            "PAYPAL_URL": "https://paypal.me/naelaqel90",
        },
    )


def _find_chromium() -> str:
    candidates = ["chromium", "chromium-browser", "google-chrome", "chrome"]
    if os.environ.get("CHROMIUM_BIN"):
        candidates.insert(0, os.environ["CHROMIUM_BIN"])
    for item in candidates:
        found = shutil.which(item) if os.path.sep not in item else item
        if found and Path(found).is_file():
            return found
    raise RuntimeError("chromium not found. Install chromium or set CHROMIUM_BIN.")


def _run_chromium(args: list[str], output_path: Path, temp_dir: Path) -> None:
    base = [
        _find_chromium(),
        "--no-sandbox",
        "--disable-gpu",
        "--hide-scrollbars",
        "--disable-dev-shm-usage",
        f"--user-data-dir={temp_dir}/chrome-profile",
    ]
    last_error = ""
    for headless in ("--headless=new", "--headless"):
        proc = subprocess.run(
            [*base, headless, *args],
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        if (
            proc.returncode == 0
            and output_path.is_file()
            and output_path.stat().st_size > 0
        ):
            return
        last_error = (proc.stderr or proc.stdout or "").strip()
    raise RuntimeError(
        f"chromium failed for {output_path.name}: {last_error or 'empty output'}"
    )


def _render_period(
    report: dict[str, Any],
    period_type: str,
    report_dir: Path,
    cwd: Any,
) -> tuple[Path, Path]:
    with tempfile.TemporaryDirectory(dir=report_dir, prefix="render-") as tmp:
        pdf_html = Path(f"{tmp}/{period_type}.pdf.html")
        png_html = Path(f"{tmp}/{period_type}.png.html")
        pdf_html.write_text(_poster_html(report, png=False, cwd=cwd), encoding="utf-8")
        png_html.write_text(_poster_html(report, png=True, cwd=cwd), encoding="utf-8")
        pdf_path = Path(f"{report_dir}/{period_type}ly.pdf")
        png_path = Path(f"{report_dir}/{period_type}ly.png")
        _run_chromium(
            [
                "--no-pdf-header-footer",
                f"--print-to-pdf={pdf_path}",
                pdf_html.as_uri(),
            ],
            pdf_path,
            Path(tmp),
        )
        _run_chromium(
            [
                "--force-device-scale-factor=1",
                "--window-size=3840,2160",
                f"--screenshot={png_path}",
                png_html.as_uri(),
            ],
            png_path,
            Path(tmp),
        )
        return pdf_path, png_path


def build_report(
    *,
    cwd: Any,
    db_url: str,
    period_type: str | None = None,
    period_start: str | None = None,
    snapshot_source: str = "db",
    report_dir: Path | None = None,
    render: bool = True,
    render_only: bool = False,
) -> dict[str, Any]:
    if report_dir is None:
        report_dir = Path(f"{cwd}/pipeline/artifacts/report")
    report_dir.mkdir(parents=True, exist_ok=True)
    if render_only:
        existing_path = Path(f"{report_dir}/report-data.json")
        if not existing_path.is_file():
            raise RuntimeError(f"Missing {existing_path}")
        try:
            data = json.loads(existing_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Invalid existing report-data.json: {exc}") from exc
        if not isinstance(data, dict) or not data:
            raise RuntimeError(f"Invalid existing report-data.json: {existing_path}")
        Path(f"{report_dir}/report.md").write_text(
            _build_markdown(data, cwd), encoding="utf-8"
        )
        print(f"Wrote {report_dir}/report.md")
        if render:
            for period_key in ("year", "month"):
                report = data.get(period_key)
                if not isinstance(report, dict):
                    continue
                pdf_path, png_path = _render_period(report, period_key, report_dir, cwd)
                print(f"Wrote {pdf_path}")
                print(f"Wrote {png_path}")
                print(
                    "Purge fixed Cloudflare URLs after upload: "
                    f"https://pypimap.com/report-files/{period_key}ly.pdf "
                    f"https://pypimap.com/report-files/{period_key}ly.png"
                )
        return data
    if not period_type or not period_start:
        raise ValueError("period_type and period_start are required")
    if snapshot_source not in ("db", "parquet"):
        raise ValueError("snapshot_source must be db or parquet")
    period = _parse_period(period_type, period_start)
    if snapshot_source == "db" and datetime.now(timezone.utc).date() != period["end"]:
        raise RuntimeError("Use --snapshot-source parquet for old period runs.")
    if snapshot_source == "db":
        results = _run_postgres_sql(
            db_url, Path(f"{cwd}/pipeline/sql/report_postgres.sql")
        )
    else:
        with duckdb.connect() as connection:
            results = _run_duckdb_sql(
                connection,
                Path(f"{cwd}/pipeline/sql/report_parquet_manual_fallback.sql"),
                period,
                cwd,
            )
    snapshot_summary_rows, top_depended, active_rows = _require_results(
        results,
        (
            ("active_current", "core_links_current", "source_pct"),
            ("normalized_name", "core_count", "optional_count"),
            ("normalized_name", "author"),
        ),
        "snapshot SQL",
    )
    with duckdb.connect() as connection:
        _load_active_current(connection, active_rows)
        shared_results = _run_duckdb_sql(
            connection,
            Path(f"{cwd}/pipeline/sql/report_parquet.sql"),
            period,
            cwd,
        )
    (
        previous_summary_rows,
        new_rows,
        release_rows,
        active_updated_rows,
        most_releases_rows,
        top_authors_rows,
        chart_rows,
    ) = _require_results(
        shared_results,
        (
            ("active_previous", "core_links_previous"),
            ("new_current", "new_previous"),
            (
                "releases_current",
                "packages_current",
                "releases_previous",
                "packages_previous",
            ),
            ("active_updated_current", "active_updated_pct"),
            ("normalized_name", "releases"),
            ("author", "releases", "packages"),
            ("year", "month", "releases", "new_packages"),
        ),
        "report_parquet.sql",
    )

    report = _build_period_report(
        period,
        snapshot_summary_rows[0],
        top_depended,
        previous_summary_rows[0],
        new_rows[0],
        release_rows[0],
        active_updated_rows[0],
        most_releases_rows,
        top_authors_rows,
        chart_rows,
        cwd,
    )
    existing_path = Path(f"{report_dir}/report-data.json")
    existing: dict[str, Any] = {}
    if existing_path.is_file():
        try:
            existing = json.loads(existing_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Invalid existing report-data.json: {exc}") from exc
        if not isinstance(existing, dict):
            existing = {}
    data: dict[str, Any] = {
        key: existing[key] for key in ("year", "month") if key in existing
    }
    data[period_type] = report
    ordered = {key: data[key] for key in ("year", "month") if key in data}
    existing_path.write_text(json.dumps(ordered, indent=2) + "\n", encoding="utf-8")
    Path(f"{report_dir}/report.md").write_text(
        _build_markdown(ordered, cwd), encoding="utf-8"
    )
    print(f"Wrote {existing_path}")
    print(f"Wrote {report_dir}/report.md")
    if render:
        pdf_path, png_path = _render_period(report, period_type, report_dir, cwd)
        print(f"Wrote {pdf_path}")
        print(f"Wrote {png_path}")
        print(
            "Purge fixed Cloudflare URLs after upload: "
            f"https://pypimap.com/report-files/{period_type}ly.pdf "
            f"https://pypimap.com/report-files/{period_type}ly.png"
        )
    return ordered


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Build PyPIMap report outputs")
    parser.add_argument(
        "--period-type",
        choices=("month", "year"),
    )
    parser.add_argument(
        "--period-start",
        help="First day of period in YYYY-MM-DD format",
    )
    parser.add_argument(
        "--snapshot-source",
        choices=("db", "parquet"),
        default="db",
    )
    parser.add_argument(
        "--render-only",
        action="store_true",
        help="Render report.md, PDF, and PNG from existing report-data.json",
    )
    args = parser.parse_args(argv)
    if not args.render_only and (not args.period_type or not args.period_start):
        parser.error(
            "--period-type and --period-start are required unless --render-only is set"
        )
    base_folder = Path(__file__).resolve().parent.parent.parent
    try:
        build_report(
            cwd=base_folder.resolve(),
            db_url=(
                "postgresql://"
                f"{os.environ.get('POSTGRES_USER_WRITE', 'user_write')}:"
                f"{os.environ.get('POSTGRES_PASSWORD_WRITE', 'user_write_password')}@"
                f"{os.environ.get('POSTGRES_HOST', 'postgres_db')}:"
                f"{os.environ.get('POSTGRES_PORT', '5432')}/"
                f"{os.environ.get('POSTGRES_DB', 'pg_db')}"
                f"?sslmode={os.environ.get('POSTGRES_SSLMODE', 'prefer')}"
            ),
            period_type=args.period_type,
            period_start=args.period_start,
            snapshot_source=args.snapshot_source,
            report_dir=(
                Path(os.environ["REPORT_ARTIFACT_ROOT"])
                if os.environ.get("REPORT_ARTIFACT_ROOT")
                else None
            ),
            render_only=args.render_only,
        )
    except Exception as exc:
        print(f"REPORT FAILED: {exc}", flush=True)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
