const MONTH_NAMES = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

function ReportChart({ monthly, endLabel }) {
  if (!monthly?.length) return null;
  const width = 920;
  const height = 260;
  const pad = { top: 20, right: 56, bottom: 34, left: 56 };
  const innerW = width - pad.left - pad.right;
  const innerH = height - pad.top - pad.bottom;
  const releases = monthly.map((row) => Number(row.releases) || 0);
  const newPackages = monthly.map((row) => Number(row.newPackages) || 0);
  const maxRel = Math.max(...releases) * 1.1 || 1;
  const minNew = Math.min(...newPackages) * 0.75;
  const maxNew = Math.max(...newPackages) * 1.12 || 1;
  const newRange = maxNew === minNew ? 1 : maxNew - minNew;
  const step = innerW / monthly.length;
  const barWidth = Math.max(1.2, step * 0.62);
  const cx = (index) => pad.left + index * step + step / 2;
  const yRel = (value) => pad.top + innerH - (value / maxRel) * innerH;
  const yNew = (value) =>
    pad.top + innerH - ((value - minNew) / newRange) * innerH;
  const ticks = [0, 0.25, 0.5, 0.75, 1];
  const last = monthly.length - 1;
  const lastYear = Number(monthly[last].year) || 2026;
  const yearLabels = [];
  for (let year = 2005; year <= lastYear; year += 3) {
    const index = Math.min((year - 2005) * 12 + 5, last);
    yearLabels.push(
      <text
        key={`year-${year}`}
        x={cx(index)}
        y={height - 10}
        textAnchor="middle"
        className="report-chart-year"
      >
        {year}
      </text>,
    );
  }
  return (
    <div className="report-chart-scroll">
      <svg
        className="report-chart-svg"
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={`Monthly releases and new packages chart, 2005 to ${endLabel}`}
      >
        {ticks.map((tick) => {
          const y = pad.top + innerH - tick * innerH;
          const leftLabel = `${Math.round((maxRel * tick) / 1000)}k`;
          const rightLabel = `${((minNew + newRange * tick) / 1000).toFixed(1)}k`;
          return (
            <g key={`tick-${tick}`}>
              <line
                x1={pad.left}
                y1={y}
                x2={width - pad.right}
                y2={y}
                className="report-chart-grid"
              />
              <text
                x={pad.left - 8}
                y={y + 4}
                textAnchor="end"
                className="report-chart-axis"
              >
                {leftLabel}
              </text>
              <text
                x={width - pad.right + 8}
                y={y + 4}
                textAnchor="start"
                className="report-chart-axis report-chart-axis--accent"
              >
                {rightLabel}
              </text>
            </g>
          );
        })}
        {monthly.map((row, index) => {
          const y = yRel(releases[index]);
          return (
            <rect
              key={`bar-${row.year}-${row.month}`}
              x={cx(index) - barWidth / 2}
              y={y}
              width={barWidth}
              height={pad.top + innerH - y}
              rx="1"
              className="report-chart-bar"
            />
          );
        })}
        <polyline
          points={monthly
            .map((row, index) => `${cx(index)},${yNew(newPackages[index])}`)
            .join(" ")}
          className="report-chart-line"
        />
        <circle
          cx={cx(last)}
          cy={yNew(newPackages[last])}
          r="3.6"
          className="report-chart-last"
        />
        {yearLabels}
        {monthly.map((row, index) => (
          <rect
            key={`hit-${row.year}-${row.month}`}
            x={pad.left + index * step}
            y="0"
            width={step}
            height={height}
            className="report-chart-hit"
          >
            <title>
              {`${MONTH_NAMES[(Number(row.month) || 1) - 1]} ${row.year}: ${Number(row.releases).toLocaleString("en-US")} releases, ${Number(row.newPackages).toLocaleString("en-US")} new packages`}
            </title>
          </rect>
        ))}
      </svg>
    </div>
  );
}

export default ReportChart;
