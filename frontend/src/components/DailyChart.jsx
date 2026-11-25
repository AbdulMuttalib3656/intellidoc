import { useState } from "react";

/**
 * Questions per day: one series, so no legend; the card title names it.
 * Thin bars, rounded at the data end, recessive grid, hover tooltip, and a
 * table view for screen readers / exact values.
 */
export default function DailyChart({ data }) {
  const [hover, setHover] = useState(null);
  const [asTable, setAsTable] = useState(false);

  const W = 640;
  const H = 180;
  const pad = { top: 12, right: 8, bottom: 22, left: 30 };
  const innerW = W - pad.left - pad.right;
  const innerH = H - pad.top - pad.bottom;
  const max = Math.max(4, ...data.map((d) => d.questions));
  const step = Math.ceil(max / 4);
  const top = step * 4;
  const slot = innerW / data.length;
  const barW = Math.max(3, Math.min(18, slot - 2));
  const y = (v) => pad.top + innerH - (v / top) * innerH;
  const label = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });

  if (asTable) {
    return (
      <div>
        <div className="table-wrap" style={{ maxHeight: 220 }}>
          <table className="table">
            <thead>
              <tr>
                <th>Day</th>
                <th className="right">Questions</th>
                <th className="right">Nothing matched</th>
              </tr>
            </thead>
            <tbody>
              {data.map((d) => (
                <tr key={d.date}>
                  <td>{label(d.date)}</td>
                  <td className="right num">{d.questions}</td>
                  <td className="right num">{d.no_match}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <button className="link-btn chart-toggle" onClick={() => setAsTable(false)}>
          Show chart
        </button>
      </div>
    );
  }

  return (
    <div className="chart">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Questions asked per day">
        {[0, 1, 2, 3, 4].map((i) => (
          <g key={i}>
            <line x1={pad.left} x2={W - pad.right} y1={y(i * step)} y2={y(i * step)} className="chart-grid" />
            <text x={pad.left - 8} y={y(i * step)} dy="0.32em" textAnchor="end" className="chart-axis">
              {i * step}
            </text>
          </g>
        ))}
        {data.map((d, i) => {
          const cx = pad.left + slot * i + slot / 2;
          const h = Math.max(0, y(0) - y(d.questions));
          const r = Math.min(4, barW / 2, h);
          const x = cx - barW / 2;
          const yTop = y(d.questions);
          // rounded top corners only, square at the baseline
          const path =
            h > 0
              ? `M${x},${y(0)} V${yTop + r} Q${x},${yTop} ${x + r},${yTop} H${x + barW - r} Q${x + barW},${yTop} ${x + barW},${yTop + r} V${y(0)} Z`
              : "";
          return (
            <g key={d.date} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
              <rect x={pad.left + slot * i} y={pad.top} width={slot} height={innerH} fill="transparent" />
              {path && <path d={path} className={`chart-bar ${hover === i ? "on" : ""}`} />}
              {(i === 0 || i === data.length - 1 || i % Math.ceil(data.length / 7) === 0) && (
                <text x={cx} y={H - 6} textAnchor="middle" className="chart-axis">
                  {label(d.date)}
                </text>
              )}
            </g>
          );
        })}
        <line x1={pad.left} x2={W - pad.right} y1={y(0)} y2={y(0)} className="chart-baseline" />
      </svg>
      {hover !== null && (
        <div
          className={`chart-tip ${hover > data.length * 0.7 ? "flip" : ""}`}
          style={{ left: `${((pad.left + slot * hover + slot / 2) / W) * 100}%` }}
          role="tooltip"
        >
          <strong>{label(data[hover].date)}</strong>
          <span>
            {data[hover].questions} question{data[hover].questions === 1 ? "" : "s"}
          </span>
          {data[hover].no_match > 0 && <span className="faint">{data[hover].no_match} with no match</span>}
        </div>
      )}
      <button className="link-btn chart-toggle" onClick={() => setAsTable(true)}>
        Show as table
      </button>
    </div>
  );
}
