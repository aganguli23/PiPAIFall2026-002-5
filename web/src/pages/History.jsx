// "How this site's value has moved": the model's value of this lot every quarter since the multiples have two years of real deals behind them (Q1 2018), each quarter using only the
// sales and deals recorded before it. One line (the value) over a light band (the likely range), a crosshair tooltip, the
// seller's own asking price as a dashed reference line, three headline changes, and a table view.
import { useEffect, useMemo, useRef, useState } from "react";
import { api, money } from "../api.js";

const W = 760, H = 260, PAD = { l: 64, r: 16, t: 14, b: 30 };
const short = (v) => (v >= 1e6 ? `$${(v / 1e6).toFixed(v >= 1e7 ? 0 : 1)}M` : v >= 1e4 ? `$${Math.round(v / 1e3)}K` : `$${Math.round(v).toLocaleString()}`);
const pct = (a, b) => (a && b ? Math.round((a / b - 1) * 100) : null);
const signed = (p) => (p == null ? "–" : `${p > 0 ? "+" : ""}${p}%`);

function ticks(max) {
  const step = Math.pow(10, Math.floor(Math.log10(max / 4)));
  const s = [1, 2, 2.5, 5, 10].map((m) => m * step).find((x) => max / x <= 5) || step * 10;
  return Array.from({ length: Math.floor(max / s) + 1 }, (_, i) => i * s);
}

export default function History({ vid, structure, unit, asking: askTotal, askingLand }) {
  const [land, setLand] = useState(true);             // land $/BSF first, the deal's own total on request
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const [hover, setHover] = useState(null);
  const [table, setTable] = useState(false);
  const svg = useRef(null);

  useEffect(() => {
    setD(null);
    api.get(`/valuations/${vid}/history`).then(setD).catch((x) => setErr(x.message || "Could not load the history."));
  }, [vid]);

  const pts = useMemo(() => (d?.rows || []).map((r) => {
    if (!land) return { q: r.quarter, ...(r[structure] || {}) };
    const f = r.fee || {};
    return { q: r.quarter, ...f, value: f.ppbsf, low: f.ppbsf_low, high: f.ppbsf_high };
  }).filter((p) => p.value != null), [d, structure, land]);
  const asking = land ? askingLand : askTotal;
  if (err) return <section className="card"><h3>How this site's value has moved</h3><p className="muted small">{err}</p></section>;
  if (!d) return <section className="card"><h3>How this site's value has moved</h3><p className="muted small">Re-valuing this lot every quarter…</p></section>;
  if (!pts.length || pts.every((p) => !p.value)) return (   // it has its own tab now, so say why it is empty
    <section className="card"><h3>How this site's value has moved</h3>
      <p className="muted small">{!land && structure === "air_rights" && pts.length
        ? "The lot has no unused buildable SF to sell, so there is no air rights value to chart."
        : "We could not value this lot in past quarters, so there is no history to chart."}</p>
    </section>
  );

  const per = land ? "/BSF" : (d.unit || unit) === "per_year" ? "/yr" : "";
  const top = Math.max(...pts.map((p) => p.high || p.value), asking || 0) * 1.05;
  const yt = ticks(top);
  const ymax = yt[yt.length - 1] >= top ? yt[yt.length - 1] : top;
  const x = (i) => PAD.l + (i * (W - PAD.l - PAD.r)) / Math.max(pts.length - 1, 1);
  const y = (v) => PAD.t + (1 - v / ymax) * (H - PAD.t - PAD.b);
  const line = pts.map((p, i) => `${i ? "L" : "M"}${x(i)},${y(p.value)}`).join("");
  const band = pts.map((p, i) => `${i ? "L" : "M"}${x(i)},${y(p.high)}`).join("") +
    pts.slice().reverse().map((p, j) => `L${x(pts.length - 1 - j)},${y(p.low)}`).join("") + "Z";
  const now = pts[pts.length - 1];
  const yearAgo = pts[pts.length - 5];
  const peak = pts.reduce((a, b) => (b.value > a.value ? b : a));
  const first = pts[0];

  const move = (e) => {
    const r = svg.current.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * W;
    const i = Math.round(((px - PAD.l) / (W - PAD.l - PAD.r)) * (pts.length - 1));
    setHover(i >= 0 && i < pts.length ? i : null);
  };
  const h = hover != null ? pts[hover] : null;

  return (
    <section className="card">
      <div className="row-between">
        <h3>{land ? "How your land value per buildable SF has moved" : "How this site's value has moved"}</h3>
        <button className="link small" onClick={() => setLand(!land)}>{land ? "Show total value" : "Show $ per buildable SF"}</button>
        <button className="link small" onClick={() => setTable(!table)}>{table ? "Show chart" : "Show table"}</button>
      </div>
      <p className="muted small">What our model would have said {land ? "a buildable SF here" : "this lot"} was worth at the end of every quarter since {first.q},
        using only the sales recorded before that date. It shows whether now is a strong or weak moment to sell.</p>
      <div className="hist-stats">
        <div>Today<b>{money(now.value)}{per}</b></div>
        <div>vs a year ago<b>{signed(pct(now.value, yearAgo?.value))}</b><span className="muted small">{yearAgo ? `${money(yearAgo.value)}${per} in ${yearAgo.q}` : ""}</span></div>
        <div>vs the peak<b>{signed(pct(now.value, peak.value))}</b><span className="muted small">{money(peak.value)}{per} in {peak.q}</span></div>
        <div>vs {first.q}<b>{signed(pct(now.value, first.value))}</b><span className="muted small">{money(first.value)}{per}</span></div>
      </div>
      {table ? (
        <div className="table-wrap"><table>
          <thead><tr><th>Quarter</th><th>Value</th><th>Likely range</th><th>Land $/BSF</th><th>Comps</th></tr></thead>
          <tbody>{pts.slice().reverse().map((p) => (
            <tr key={p.q}><td>{p.q}</td><td>{money(p.value)}{per}</td><td>{money(p.low)} to {money(p.high)}</td><td>{money(p.ppbsf)}</td>
              <td>{p.comps}{p.window_years > 4 ? ` (${p.window_years} yrs back)` : ""}</td></tr>))}</tbody>
        </table></div>
      ) : (
        <div className="hist-wrap">
          <svg ref={svg} viewBox={`0 0 ${W} ${H}`} className="hist" onPointerMove={move}
            onPointerDown={(e) => { if (e.pointerType === "touch") move(e); }}
            onPointerLeave={(e) => { if (e.pointerType !== "touch") setHover(null); }}
            role="img" aria-label={`Quarterly value since ${first.q}, now ${money(now.value)}`}>
            {yt.map((t) => (
              <g key={t}>
                <line x1={PAD.l} x2={W - PAD.r} y1={y(t)} y2={y(t)} className="grid" />
                <text x={PAD.l - 8} y={y(t) + 4} textAnchor="end" className="axis">{short(t)}</text>
              </g>
            ))}
            {pts.map((p, i) => (p.q.startsWith("Q1") ? <text key={p.q} x={x(i)} y={H - 8} textAnchor="middle" className="axis">{p.q.slice(3)}</text> : null))}
            <path d={band} className="band" />
            {asking ? <g><line x1={PAD.l} x2={W - PAD.r} y1={y(asking)} y2={y(asking)} className="ask" />
              <text x={W - PAD.r} y={y(asking) - 6} textAnchor="end" className="axis">Your asking {short(asking)}</text></g> : null}
            <path d={line} className="line" />
            <circle cx={x(pts.length - 1)} cy={y(now.value)} r="5" className="dot" />
            {h && <g>
              <line x1={x(hover)} x2={x(hover)} y1={PAD.t} y2={H - PAD.b} className="cross" />
              <circle cx={x(hover)} cy={y(h.value)} r="5" className="dot" />
            </g>}
          </svg>
          {h && (
            <div className="tip" style={{ left: `${(x(hover) / W) * 100}%` }}>
              <b>{h.q}</b><div>{money(h.value)}{per}</div>
              <div className="muted small">range {short(h.low)} to {short(h.high)}</div>
              <div className="muted small">{land ? "" : `${money(h.ppbsf)}/BSF land, `}{h.comps} comps</div>
            </div>
          )}
          <div className="muted small">Move over or tap the chart to inspect a quarter. Line: value. Shaded: likely range.{asking ? " Dashed: your asking price." : ""}</div>
        </div>
      )}
      <p className="muted small">{d.note}</p>
    </section>
  );
}
