// Results for one property: a tab per sale structure (fee / air rights / ground lease), the headline value and range,
// "How we got here" with every step's real number, the comps (map + table, editable), nearby real structure deals,
// lot facts, warnings, PDF, and a way back to the answers. v2 (2026-12-10): the three ways to sell side by side with the
// asking-price verdict, and the quarterly value history since 2019. Referrals and the forecast stay hidden.
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import L from "leaflet";
import { api, label, money, num } from "../api.js";
import History from "./History.jsx";
import Professionals from "./Professionals.jsx";

const TAB = { fee: "Land sale", air_rights: "Air rights", ground_lease: "Ground lease" };
const OPTION = { fee: ["Sell the land", "One payment, you give up the lot"], ground_lease: ["Ground lease it", "Keep the lot, collect rent every year"],
  air_rights: ["Sell air rights", "Keep the lot and its building, sell unused SF"] };
const ORDER = ["fee", "ground_lease", "air_rights"];
const BAND = 0.15;   // asking within 15% of the estimate is in line with the market (same rule as the /api/value endpoint)
function verdict(estimate, asking) {
  if (!asking || !estimate) return null;
  const gap = asking / estimate - 1;
  return { gap, word: gap > BAND ? "Above market" : gap < -BAND ? "Below market" : "In line with market",
    cls: gap > BAND ? "above" : gap < -BAND ? "below" : "inline" };
}
function Verdict({ v }) {
  if (!v) return null;
  return <span className={"verdict " + v.cls}>{v.word} ({v.gap > 0 ? "+" : ""}{Math.round(v.gap * 100)}%)</span>;
}

function Options({ sibs, vid, asking, where }) {
  const by = Object.fromEntries(sibs.map((t) => [t.structure || t.engine, t]));
  const fee = by.fee?.value, gl = by.ground_lease?.value, ar = by.air_rights?.value;
  return (
    <section className="card">
      <h3>Your options{where ? ` for ${where}` : ""}</h3>
      <div className="options">
        {[...sibs].sort((a, b) => ORDER.indexOf(a.structure) - ORDER.indexOf(b.structure)).map((t) => {
          const k = t.structure || t.engine;
          const [title, sub] = OPTION[k] || [label(k), ""];
          const per = t.unit === "per_year" ? "/yr" : "";
          const none = k === "air_rights" && !Number(t.value);
          return (
            <Link key={t.id} to={`/results/${t.id}`} className={"option" + (String(t.id) === String(vid) ? " on" : "")}>
              <div className="otitle">{title}</div>
              <div className="muted small">{sub}</div>
              {none ? <div className="ovalue muted">No unused SF</div> : <>
                <div className="ovalue">{money(t.value)}{per}</div>
                <div className="muted small">{money(t.value_low)} to {money(t.value_high)}{per}</div>
                <Verdict v={verdict(Number(t.value), asking?.[k])} />
              </>}
            </Link>
          );
        })}
      </div>
      <ul className="compare small">
        {fee && gl ? <li>A ground lease pays about {money(gl)} a year, {num((gl / fee) * 100, 1)}% of the land sale price. That is
          about {Math.round(fee / gl)} years of rent, before increases, to equal selling today, and you keep the land.</li> : null}
        {fee && ar ? <li>Selling the unused air rights brings about {Math.round((ar / fee) * 100)}% of a full land sale while you keep
          the lot and what is on it.</li> : null}
        {fee && by.air_rights && !ar ? <li>The lot is already built to its zoning limit, so it has no unused air rights to sell.
          If you know of SF you can sell, enter it in a detailed valuation.</li> : null}
      </ul>
    </section>
  );
}

function AskCheck({ value, unit, stored }) {
  const [a, setA] = useState("");
  const n = Number(String(a).replace(/[^\d]/g, "")) || stored || null;
  const v = verdict(value, n);
  return (
    <div className="askcheck">
      <label className="inline">{stored ? "Your asking price" : "Check an asking price"}
        <input inputMode="numeric" placeholder={stored ? Math.round(stored).toLocaleString() : unit === "per_year" ? "$ per year" : "$"}
          value={a ? Number(String(a).replace(/[^\d]/g, "")).toLocaleString() : ""} onChange={(e) => setA(e.target.value)} />
      </label>
      {v ? <span><Verdict v={v} /> <span className="muted small">within 15% of our estimate counts as in line</span></span>
        : <span className="muted small">See whether a price is above, in line with, or below the market.</span>}
    </div>
  );
}
const CLASS = { V: "Vacant land", G: "Garage / gas station", A: "1-family home", B: "2-family home", C: "Walk-up", D: "Elevator apt",
  E: "Warehouse", F: "Factory", K: "Store", O: "Office", S: "Mixed res/store", M: "Religious", H: "Hotel", Z: "Misc" };
const cls = (c) => (c ? `${CLASS[c[0]] || "Other"} (${c})` : "–");
const fmtUnit = (v, unit) => (unit === "per_year" ? `${money(v)}/yr` : money(v));
const stepVal = (st) => (st.unit === "$" ? money(st.value) : st.unit === "$/yr" ? `${money(st.value)}/yr`
  : st.unit === "SF" ? `${num(st.value)} SF` : st.unit === "x" ? `${num(st.value, 4)}x`
  : st.unit === "%" ? `${st.value > 0 ? "+" : ""}${num(st.value * 100, 1)}%` : `${money(st.value)} ${st.unit.replace(/^\$/, "")}`);

function CompMap({ subject, comps, deals }) {
  const el = useRef(null);
  useEffect(() => {
    if (!el.current || !subject?.lat) return;
    const map = L.map(el.current, { scrollWheelZoom: false }).setView([subject.lat, subject.lon], 14);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", { attribution: "© OpenStreetMap" }).addTo(map);
    const pts = [[subject.lat, subject.lon]];
    L.circleMarker([subject.lat, subject.lon], { radius: 9, color: "#c0392b", fillOpacity: 0.9 }).addTo(map).bindTooltip("Your site");
    comps.filter((c) => c.lat).forEach((c, i) => {
      pts.push([c.lat, c.lon]);
      L.circleMarker([c.lat, c.lon], { radius: 6, color: c.included ? "#1f3a5f" : "#999", fillOpacity: 0.7 })
        .addTo(map).bindTooltip(`Fee comp ${i + 1}: ${money(c.price_per_bsf)}/BSF`);
    });
    (deals || []).filter((d) => d.lat).forEach((d, i) => {
      pts.push([d.lat, d.lon]);
      L.circleMarker([d.lat, d.lon], { radius: 7, color: "#16a085", fillOpacity: 0.8 }).addTo(map).bindTooltip(`Deal ${i + 1}: ${d.address}`);
    });
    if (pts.length > 1) map.fitBounds(pts, { padding: [24, 24] });
    return () => map.remove();
  }, [subject, comps, deals]);
  return <div ref={el} className="map" />;
}

function Confidence({ c }) {
  const pct = Math.round((c || 0) * 100);
  const word = pct >= 70 ? "High" : pct >= 45 ? "Medium" : "Low";
  return <span className={"conf " + word.toLowerCase()} title={`${pct}%`}>{word} confidence</span>;
}

export default function Results() {
  const { vid } = useParams();
  const nav = useNavigate();
  const [v, setV] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [cands, setCands] = useState(null);
  const [showHow, setShowHow] = useState(true);

  useEffect(() => {
    setV(null);
    setErr("");
    setCands(null);
    api.get(`/valuations/${vid}`).then(setV).catch((x) => setErr(x.message || "Could not load this valuation."));
  }, [vid]);

  const edit = async (body) => {
    setBusy(true);
    setErr("");
    try {
      const r = await api.post(`/valuations/${vid}/comps`, body);
      setCands(null);
      nav(`/results/${r.valuation_id}`);
    } catch (x) {
      setErr(x.message || "Could not re-value. Please try again.");
    }
    setBusy(false);
  };

  if (err && !v) return (
    <div className="page"><section className="card"><h3>We couldn't open this valuation</h3><p className="muted">{err}</p>
      <Link className="secondary button" to="/">Back to My valuations</Link></section></div>
  );
  if (!v) return <div className="center muted">Loading…</div>;
  const s = v.subject || {};
  const e = v.explanation || {};
  const unit = e.unit || "total";
  const deals = e.structure_comps || [];
  const removedDeals = e.overrides?.removed_structure || [];
  const isDev = v.engine === "devsite";
  const asking = v.inputs?.asking || {};

  return (
    <div className="page results">
      <div className="crumbs"><Link to="/">My valuations</Link> › <span>{s.label || s.address}</span></div>

      {isDev && v.siblings?.length > 1 && <Options sibs={v.siblings} vid={vid} asking={asking} where={s.label} />}

      <section className="card result">
        <div className="muted small">{isDev ? (e.label || TAB[v.structure] || "Development site") : "Income property"} · valued {new Date(v.created_at).toLocaleDateString()}</div>
        <h2>{s.label || s.address}</h2>
        <div className="value">{fmtUnit(v.value, unit)}</div>
        <div className="muted">
          Likely range {fmtUnit(v.value_low, unit)} to {fmtUnit(v.value_high, unit)} {v.confidence != null && <Confidence c={v.confidence} />}
        </div>
        {unit === "per_year" && <p className="muted small">Year-1 ground rent: what a ground lessee would pay in the first year, before increases.</p>}
        {isDev && Number(v.value) > 0 && <AskCheck key={vid} value={Number(v.value)} unit={unit} stored={asking[v.structure]} />}
        {e.overrides && <p className="muted small">Re-valued with your edits · <Link to={`/results/${e.overrides.parent_id}`}>see the previous version</Link></p>}
        {e.warnings?.length > 0 && <div className="warnings">{e.warnings.map((w, i) => <p key={i} className="warn small">{w}</p>)}</div>}
        <div className="actions">
          <a className="primary button" href={api.url(`/valuations/${vid}/report`)}>Download PDF</a>
          {v.intake_session_id && <Link className="secondary button" to={`/intake/${v.intake_session_id}?form=1`}>Add details</Link>}
          <Link className="secondary button" to="/">My valuations</Link>
        </div>
        {err && <p className="error">{err}</p>}
      </section>

      {isDev && <History vid={vid} structure={v.structure || "fee"} unit={unit} asking={asking[v.structure]} />}

      {isDev && <Professionals vid={vid} />}

      {isDev && e.steps?.length > 0 && (
        <section className="card">
          <div className="row-between"><h3>How we got here</h3><button className="link" onClick={() => setShowHow(!showHow)}>{showHow ? "Hide" : "Show"}</button></div>
          {showHow && (
            <ol className="steps">
              {e.steps.map((st) => (
                <li key={st.key} className={st.key === "result" ? "final" : ""}>
                  <div><b>{st.label}</b>{st.note && <div className="muted small">{st.note}</div>}</div>
                  <div className="stepval">{stepVal(st)}</div>
                </li>
              ))}
            </ol>
          )}
        </section>
      )}

      {!isDev && (
        <section className="card"><h3>How we got here</h3>
          <div className="formula"><span>{money(e.noi)}<small>annual net income</small></span>÷<span>{num((e.cap_rate || 0) * 100, 2)}%<small>cap rate</small></span></div>
        </section>
      )}

      {isDev && (
        <section className="card">
          <h3>Comparable development sites</h3>
          <p className="muted small">
            Sales from the 2 years before this valuation where a new building or demolition permit was filed after the sale, with similar
            frontage. Uncheck one to drop it and re-value, or add another nearby. Your edits help train the comp picker.
          </p>
          <CompMap subject={s} comps={v.comps || []} deals={v.structure !== "fee" ? deals : []} />
          <div className="table-wrap">
            <table>
              <thead><tr><th>Use</th><th>Sold</th><th>Lot</th><th>What was there</th><th>Permit</th><th>Frontage</th><th>Buildable SF</th><th>Price</th><th>$/BSF</th><th>Weight</th><th>Distance</th></tr></thead>
              <tbody>
                {(v.comps || []).map((c) => (
                  <tr key={c.sale_id} className={c.included ? "" : "excluded"}>
                    <td><input type="checkbox" disabled={busy} checked={c.included} onChange={() => edit(c.included ? { remove: [c.sale_id] } : { add: [c.sale_id] })} /></td>
                    <td>{c.sale_date}</td><td>{c.primary_bbl}{c.lots_in_sale > 1 ? ` +${c.lots_in_sale - 1}` : ""}<div className="muted small">{c.zonedist1}</div></td>
                    <td className="small">{cls(c.bldgclass_at_sale)}</td>
                    <td className="small">{(c.permit_types || "").replace("DM", "Demolition").replace("NB", "New building").replace(",", ", ")}<div className="muted small">{c.first_permit_date}</div></td>
                    <td>{num(c.lotfront)} ft</td><td>{num(c.bsf)}</td><td>{money(c.sale_price)}</td><td><b>{money(c.price_per_bsf)}</b></td>
                    <td>{c.weight != null ? Math.round(c.weight * 100) + "%" : "–"}</td><td>{num(c.distance_km, 2)} km</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <button className="secondary small" disabled={busy}
            onClick={async () => setCands(cands ? null : await api.get(`/valuations/${vid}/candidates`).catch(() => []))}>
            {cands ? "Close" : "Add a comp"}
          </button>
          {cands && (cands.length === 0 ? <p className="muted small">No other eligible sales nearby.</p> : (
            <div className="picker table-wrap"><table><tbody>{cands.map((c) => (
              <tr key={c.sale_id}><td><button className="chip" disabled={busy} onClick={() => edit({ add: [c.sale_id] })}>Add</button></td>
                <td>{c.sale_date}</td><td>{c.primary_bbl}</td><td className="small">{cls(c.bldgclass_at_sale)}</td><td>{num(c.lotfront)} ft</td>
                <td>{money(c.price_per_bsf)}/BSF</td><td>{num(c.distance_km, 2)} km</td></tr>
            ))}</tbody></table></div>
          ))}
        </section>
      )}

      {isDev && v.structure !== "fee" && (
        <section className="card">
          <h3>Nearby {TAB[v.structure].toLowerCase()} deals</h3>
          {deals.length === 0 && removedDeals.length === 0 ? (
            <p className="muted small">No real {TAB[v.structure].toLowerCase()} deals within 1 mile in the 2 years before this valuation, so the value uses the calibrated multiple.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead><tr><th>Use</th><th>Address</th><th>Date</th><th>{v.structure === "air_rights" ? "Price" : "Year-1 rent"}</th><th>{v.structure === "air_rights" ? "Rights SF" : "Lot BSF"}</th><th>{v.structure === "air_rights" ? "$/rights SF" : "Rent $/BSF"}</th><th>Weight</th><th>Distance</th></tr></thead>
                <tbody>
                  {deals.map((d) => (
                    <tr key={d.id}>
                      <td><input type="checkbox" checked disabled={busy} onChange={() => edit({ remove_structure: [d.id] })} /></td>
                      <td>{d.address}</td><td>{d.deal_date}</td><td>{money(d.comp_metric_value)}</td><td>{num(d.comp_metric_sf)}</td>
                      <td><b>{money(d.metric_per_sf)}</b></td><td>{d.weight_share != null ? Math.round(d.weight_share * 100) + "%" : "–"}</td><td>{num(d.distance_km, 2)} km</td>
                    </tr>
                  ))}
                  {removedDeals.map((id) => (
                    <tr key={id} className="excluded"><td><input type="checkbox" checked={false} disabled={busy} onChange={() => edit({ restore_structure: [id] })} /></td>
                      <td colSpan={7} className="muted small">Deal #{id} removed by you</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {isDev && (
        <section className="card">
          <h3>Your lot</h3>
          <div className="facts">
            <div>BBL<b>{s.bbl}</b></div><div>Neighborhood<b>{s.nta_name}</b></div><div>Zoning<b>{s.zonedist1}</b></div>
            <div>Lot area<b>{num(s.lotarea)} SF</b></div><div>Frontage<b>{num(s.lotfront)} ft</b></div><div>Max FAR<b>{s.max_far || "–"}</b></div>
            <div>Buildable SF<b>{num(s.bsf)}</b></div><div>Existing floor area<b>{num(s.bldgarea)} SF</b></div>
            <div>Unused buildable SF<b>{num(Math.max((s.bsf || 0) - (s.bldgarea || 0), 0))}</b></div>
            <div>MIH area<b>{s.mih === "Y" ? "Yes" : "No"}</b></div><div>Nearest subway<b>{num(s.subway_dist_m)} m</b></div>
          </div>
        </section>
      )}
    </div>
  );
}
