import { useEffect, useState } from "react";
import ReportChart from "./ReportChart";
import ReportSubscribe from "./ReportSubscribe";

const DOI_URL = "https://doi.org/10.34740/kaggle/ds/10945692";

function formatNumber(value) {
  return Number(value).toLocaleString("en-US");
}

function formatPct(value) {
  return `${Number(value).toFixed(1)}%`;
}

function periodFromUrl() {
  return new URLSearchParams(window.location.search).get("period") === "month"
    ? "month"
    : "year";
}

function Delta({ value }) {
  return (
    <span
      className={`report-kpi-delta ${String(value).startsWith("-") ? "down" : ""}`}
    >
      {value}
    </span>
  );
}

function StatsGrid({ items, columns }) {
  return (
    <div className={`report-stat-grid ${columns === 2 ? "cols-2" : ""}`}>
      {items.map((item) => (
        <div className="report-stat" key={item.label}>
          <div className="report-kpi-label">{item.label}</div>
          <div className="report-kpi-value">{formatNumber(item.value)}</div>
          <Delta value={item.delta} />
          {item.note && <div className="report-kpi-note">{item.note}</div>}
        </div>
      ))}
    </div>
  );
}

function PackageLink({ name }) {
  return (
    <a
      href={`/explore/${encodeURIComponent(name)}`}
      target="_blank"
      rel="noopener noreferrer"
      className="report-pkg-link"
    >
      {name}
    </a>
  );
}

function ReportPage({ embedded = false }) {
  const [data, setData] = useState(null);
  const [loadError, setLoadError] = useState("");
  const [period, setPeriod] = useState(periodFromUrl);

  useEffect(() => {
    fetch("/report-data.json", { cache: "no-store" })
      .then((response) => {
        if (!response.ok) throw new Error("report data unavailable");
        return response.json();
      })
      .then((json) => setData(json))
      .catch(() => setLoadError("Report data is not available right now."));
  }, []);

  useEffect(() => {
    const onPop = () => setPeriod(periodFromUrl());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  useEffect(() => {
    if (!data) return undefined;
    const scrollToSubscribe = () => {
      if (window.location.hash !== "#subscribe") return;
      document.getElementById("subscribe")?.scrollIntoView();
    };
    scrollToSubscribe();
    window.addEventListener("hashchange", scrollToSubscribe);
    return () => window.removeEventListener("hashchange", scrollToSubscribe);
  }, [data]);

  function selectPeriod(next) {
    setPeriod(next);
    window.history.replaceState(
      {},
      "",
      next === "month" ? "/report?period=month" : "/report",
    );
  }

  if (loadError) {
    return (
      <div
        className={
          embedded
            ? "report-page report-status"
            : "min-h-screen bg-bg text-text report-status"
        }
      >
        <p>{loadError}</p>
        <p>
          Read <a href="/report.md">report.md</a> instead.
        </p>
      </div>
    );
  }

  if (!data) {
    return (
      <div
        className={
          embedded
            ? "report-page report-status"
            : "min-h-screen bg-bg text-text report-status"
        }
      >
        Loading report...
      </div>
    );
  }

  const report = data[period] || data.year || data.month;
  if (!report) {
    return (
      <div className="report-page report-status">
        Report data is not available yet.
      </div>
    );
  }

  const stats = report.stats;
  const health = report.health;
  const currentLabel =
    report.periodLabel === "Year" ? "year" : "month";

  return (
    <div className={embedded ? "report-page" : "min-h-screen bg-bg report-page"}>
      <header className="report-hero">
        <h1>{report.title}</h1>
        <p className="report-hero-sub">{report.subtitle}</p>
        <div className="report-hero-controls">
          <div
            className="report-segmented"
            role="group"
            aria-label="Report period"
          >
            <button
              type="button"
              className={period === "year" ? "active" : ""}
              aria-pressed={period === "year"}
              onClick={() => selectPeriod("year")}
            >
              Last Year
            </button>
            <button
              type="button"
              className={period === "month" ? "active" : ""}
              aria-pressed={period === "month"}
              onClick={() => selectPeriod("month")}
            >
              Last Month
            </button>
          </div>
          <div className="report-download-links">
            <a
              className="report-btn-primary"
              href={report.files.pdf}
              download
            >
              Download PDF
            </a>
            <a
              className="report-btn-primary"
              href={report.files.png}
              download
            >
              Download PNG
            </a>
          </div>
        </div>
        <div className="report-meta-line">
          <span>
            <span>{report.periodLabel}</span>: <strong>{report.period}</strong>
          </span>
          <span>
            DOI:{" "}
            <a
              className="report-doi-link"
              href={DOI_URL}
              target="_blank"
              rel="noopener noreferrer"
            >
              10.34740/kaggle/ds/10945692
            </a>
          </span>
        </div>
      </header>

      <section className="report-section">
        <h2>How big is PyPI, and how much did it grow?</h2>
        <p className="report-def">
          Totals at the end of {report.period}. Change compares with the previous{" "}
          {currentLabel}.
        </p>
        <StatsGrid
          items={[
            {
              label: "Active packages",
              value: stats.active.value,
              delta: stats.active.delta,
              note: stats.active.note,
            },
            {
              label: "Core dependency links",
              value: stats.links.value,
              delta: stats.links.delta,
              note: stats.links.note,
            },
            {
              label: stats.newPackages.label || `New packages in ${report.period}`,
              value: stats.newPackages.value,
              delta: stats.newPackages.delta,
              note: stats.newPackages.note,
            },
          ]}
        />
      </section>

      <section className="report-section">
        <h2>Is release activity up or down?</h2>
        <StatsGrid
          columns={2}
          items={[
            {
              label: "Total releases",
              value: stats.releases.value,
              delta: stats.releases.delta,
            },
            {
              label: "Unique packages with a release",
              value: stats.uniquePackages.value,
              delta: stats.uniquePackages.delta,
            },
          ]}
        />
      </section>

      <section className="report-section">
        <div className="report-chart-header">
          <div>
            <h2>Monthly new packages and releases</h2>
            <p className="report-def">{report.chart.definition}</p>
          </div>
          <div className="report-legend">
            <span>
              <i className="report-swatch-bar" />
              Releases (left)
            </span>
            <span>
              <i className="report-swatch-line" />
              New packages (right)
            </span>
          </div>
        </div>
        <div className="report-chart-card">
          <ReportChart
            monthly={report.chart.monthly}
            endLabel={report.chart.endLabel}
          />
          <p className="report-chart-hint">
            Scroll sideways to see all years. Hover or tap a month for details.
          </p>
        </div>
      </section>

      <section className="report-section">
        <div className="report-split">
          <div className="report-table-block">
            <h3 className="report-table-title">Most depended on</h3>
            <p className="report-table-def">
              Top 10 packages others need most, as of end of {report.period}.
            </p>
            <div className="report-table-wrap">
              <table className="report-table">
                <thead>
                  <tr>
                    <th>#</th>
                    <th>Package</th>
                    <th className="num">Core</th>
                    <th className="num">Optional</th>
                  </tr>
                </thead>
                <tbody>
                  {report.dependedOn.map((row, index) => (
                    <tr key={row.name}>
                      <td className="rank">{index + 1}</td>
                      <td>
                        <PackageLink name={row.name} />
                      </td>
                      <td className="num">{formatNumber(row.core)}</td>
                      <td className="num">{formatNumber(row.optional)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
          <div className="report-table-block">
            <h3 className="report-table-title">
              Most releases in {report.period}
            </h3>
            <p className="report-table-def">
              Top 10 packages by new versions uploaded in {report.period}.
            </p>
            <div className="report-table-wrap">
              <table className="report-table">
                <thead>
                  <tr>
                    <th>#</th>
                    <th>Package</th>
                    <th className="num">Releases</th>
                  </tr>
                </thead>
                <tbody>
                  {report.mostReleases.map((row, index) => (
                    <tr key={row.name}>
                      <td className="rank">{index + 1}</td>
                      <td>
                        <PackageLink name={row.name} />
                      </td>
                      <td className="num">{formatNumber(row.releases)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </section>

      <section className="report-section">
        <div className="report-split">
          <div className="report-table-block">
            <h3 className="report-table-title">
              Top authors in {report.period}
            </h3>
            <p className="report-table-def">
              Authors ranked by releases from their packages.
            </p>
            <div className="report-table-wrap">
              <table className="report-table">
                <thead>
                  <tr>
                    <th>#</th>
                    <th>Author</th>
                    <th className="num">Releases</th>
                    <th className="num">Packages</th>
                  </tr>
                </thead>
                <tbody>
                  {report.topAuthors.map((row, index) => (
                    <tr key={`${row.name}-${index}`}>
                      <td className="rank">{index + 1}</td>
                      <td>{row.name}</td>
                      <td className="num">{formatNumber(row.releases)}</td>
                      <td className="num">{formatNumber(row.packages)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
          <div className="report-health-block">
            <h3 className="report-table-title">
              How open and active is PyPI?
            </h3>
            <p className="report-table-def">
              Share of all active packages at the end of the selected year or
              month.
            </p>
            <div className="report-health-list">
              <div className="report-health-tile">
                <div className="report-pct-value">
                  {formatPct(health.sourcePct)}
                </div>
                <div>
                  <div className="report-health-label">
                    Packages with a public source URL
                  </div>
                  <div className="report-health-note">
                    Known code repository link, not a generic homepage.
                  </div>
                </div>
              </div>
              <div className="report-health-tile">
                <div className="report-pct-value">
                  {formatPct(health.activePct)}
                </div>
                <div>
                  <div className="report-health-label">
                    {health.activePctLabel}
                  </div>
                  <div className="report-health-note">
                    {health.healthNote}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <ReportSubscribe />

      <section className="report-section" id="faq">
        <h2>FAQ</h2>
        <div className="report-faq-list">
          {report.faq.map((item, index) => (
            <details key={item.question} open={index === 0}>
              <summary>{item.question}</summary>
              <p>{item.answer}</p>
            </details>
          ))}
        </div>
      </section>
    </div>
  );
}

export default ReportPage;
