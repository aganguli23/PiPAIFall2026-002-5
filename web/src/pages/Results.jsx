// Results for one property, in tabs at the top instead of one long page (2026-12-14): Your options (land sale, ground lease
// and air rights side by side with the asking-price verdict, then the headline value, range, warnings and the PDF), Value
// history (the value every quarter since 2014), Who to call, Comps (map + table,
// editable), Nearby deals (ground lease and air rights only) and Your lot, which ends with Your valuation (every step's real number). The open tab is kept in ?tab= so a refresh, a
// shared link or a re-value after editing comps opens on the same tab. Referrals and the forecast stay hidden.
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import L from "leaflet";
import { api, label, money, num } from "../api.js";
import { dropImpact, netProceeds } from "../valuemath.js";
import History from "./History.jsx";
import Professionals from "./Professionals.jsx";

const KIND = { fee: "Land sale", air_rights: "Air rights", ground_lease: "Ground lease" };
const OPTION = { fee: ["Sell the land", "One payment, you give up the lot"], ground_lease: ["Ground lease it", "Total value of the rent, and you keep the land"],
  air_rights: ["Sell air rights", "Keep the lot and its building, sell unused SF"] };
const ORDER = ["fee", "ground_lease", "air_rights"];
const START = "Starting point";   // ground leases and air rights: the number opens a negotiation, terms decide the rest
const NONE = [];     // one shared empty list, so the comp map is not rebuilt on every render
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

// The number everything else rests on: what the land is worth per buildable SF, from real sales.
function LandValue({ ppbsf, fee, bsf, comps, where, asking }) {
  if (!ppbsf || !bsf) return null;
  const ask = asking?.fee ? asking.fee / bsf : null;
  return (
    <section className="card land">
      <div className="muted small">Your land value{where ? ` · ${where}` : ""}</div>
      <div className="landvalue">{money(ppbsf)}<span> per buildable SF</span></div>
      {fee && <div className="muted">Likely range {money(fee.value_low / bsf)} to {money(fee.value_high / bsf)} per buildable SF{" "}
</div>}
      <div className="landmath">{money(ppbsf)} <i>×</i> {num(bsf)} buildable SF <i>=</i> <b>{money(fee ? fee.value : ppbsf * bsf)}</b></div>
      {ask && <div className="small">Your asking price is {money(ask)} per buildable SF. <Verdict v={verdict(ppbsf, ask)} /></div>}
      <p className="muted small">This is the number to anchor on. It comes from {comps ? `${comps} ` : ""}real sales of similar sites, adjusted to yours, by a model tested on
        2,863 past sales it had not seen. Any deal for this site, whether a sale, a ground lease or air rights, starts from it.</p>
    </section>
  );
}

function Options({ sibs, vid, asking, ppbsf }) {
  const by = Object.fromEntries(sibs.map((t) => [t.structure || t.engine, t]));
  const fee = by.fee?.value, gl = by.ground_lease?.value, ar = by.air_rights?.value;
  return (
    <section className="card">
      <h3>What that means for each kind of deal</h3>
      <p className="muted small">All three are worked out from the {ppbsf ? `${money(ppbsf)} per buildable SF` : "land value"} above. Ground leases and air rights depend heavily on the terms you
        negotiate, so treat those two as a place to start and not as a price.</p>
      <div className="options">
        {[...sibs].sort((a, b) => ORDER.indexOf(a.structure) - ORDER.indexOf(b.structure)).map((t) => {
          const k = t.structure || t.engine;
          const [title, sub] = OPTION[k] || [label(k), ""];
          const per = t.unit === "per_year" ? "/yr" : "";
          const none = k === "air_rights" && !Number(t.value);
          return (
            <Link key={t.id} to={`/results/${t.id}`} className={"option" + (k === "fee" ? " main" : " soft") + (String(t.id) === String(vid) ? " on" : "")}>
              <div className="otitle">{title}{k !== "fee" && !none && <span className="starttag">{START}</span>}</div>
              <div className="muted small">{sub}</div>
              {none ? <div className="ovalue muted">No unused SF</div> : <>
                <div className="ovalue">{k === "fee" ? "" : "About "}{money(k === "fee" ? t.value : rough(t.value))}{per}</div>
                <div className="muted small">{money(k === "fee" ? t.value_low : rough(t.value_low))} to {money(k === "fee" ? t.value_high : rough(t.value_high))}{per}</div>
                {k === "ground_lease" && fee && !per ? <div className="muted small">{Math.round((t.value / fee) * 100)}% of land value</div> : null}
                {k === "air_rights" && ppbsf && t.quantity_sf > 0 ? <div className="muted small">{Math.round((t.value / t.quantity_sf / ppbsf) * 100)}% of land $/BSF, {num(t.quantity_sf)} SF</div> : null}
                <Verdict v={verdict(Number(t.value), asking?.[k])} />
              </>}
            </Link>
          );
        })}
      </div>
      <ul className="compare small">
        {fee && gl ? (by.ground_lease.unit === "per_year"
          ? <li>A ground lease pays about {money(gl)} a year, {num((gl / fee) * 100, 1)}% of the land sale price, and you keep the land.</li>
          : <li>All the rent from a ground lease is worth about {money(gl)} today, {Math.round((gl / fee) * 100)}% of a land sale. You also get the land back
            when the lease ends, which is not counted here.</li>) : null}
        {fee && ar ? <li>Selling the unused air rights brings about {Math.round((ar / fee) * 100)}% of a full land sale while you keep
          the lot and what is on it.</li> : null}
        {fee && by.air_rights && !ar ? <li>The lot is already built to its zoning limit, so it has no unused air rights to sell.
          If you know of SF you can sell, enter it in a detailed valuation.</li> : null}
      </ul>
    </section>
  );
}

// What rent could start at for a given lease total. Only an illustration: the seller can change every assumption.
function LeaseRent({ total, start }) {
  const [a, setA] = useState({ years: start.years, growth: start.growth * 100, rate: +(start.rate * 100).toFixed(2) });
  const n = Number(a.years), g = Number(a.growth) / 100, r = Number(a.rate) / 100;
  const ok = n > 0 && n <= 200 && r > 0 && r < 0.3 && g >= 0 && g < 0.3;
  const rent = !ok ? null : Math.abs(r - g) < 1e-9 ? (total / n) * (1 + r) : (total * (r - g)) / (1 - ((1 + g) / (1 + r)) ** n);
  const box = (k, text, step) => (
    <label className="inline small">{text}
      <input type="number" step={step} min="0" value={a[k]} onChange={(x) => setA({ ...a, [k]: x.target.value })} style={{ width: 80 }} />
    </label>);
  return (
    <div className="askcheck">
      <p className="muted small">This is what all the rent over the lease is worth today. You also get the land back at the end, which is not included.</p>
      <p className="small">Example: rent could start near <b>{rent ? `${money(rent)} a year` : "–"}</b> with these terms. Change them to match yours.</p>
      {box("years", "Lease length, years", 1)} {box("growth", "Yearly increase, %", 0.25)} {box("rate", "Discount rate, %", 0.25)}
    </div>
  );
}

// What the seller keeps from a land sale after transfer taxes, commission and other costs (2026-12-16). The price starts at
// the asking price if there is one, else our estimate; every input can be changed.
const digits = (s) => Number(String(s).replace(/[^\d]/g, "")) || 0;
const pct = (x, d = 3) => `${+(x * 100).toFixed(d)}%`;
export function NetProceeds({ estimate, asking }) {
  const [price, setPrice] = useState(String(Math.round(asking || estimate)));
  const [commission, setCommission] = useState("3");
  const [other, setOther] = useState("");
  const r = netProceeds(digits(price), { commissionPct: commission, otherCosts: digits(other) });
  const row = (text, v) => <tr><td>{text}</td><td className="num">{v ? `− ${money(v)}` : money(0)}</td></tr>;
  return (
    <section className="card netproceeds">
      <h3>What you would keep from a land sale</h3>
      <p className="muted small">The seller pays New York City and New York State transfer taxes on a sale. Change the price, commission or other costs to see
        what you take home. {asking ? "The price starts at your asking price." : "The price starts at our estimate."}</p>
      <div className="askcheck">
        <label className="inline small">Sale price, $
          <input aria-label="Sale price" inputMode="numeric" value={price ? digits(price).toLocaleString() : ""} onChange={(e) => setPrice(e.target.value)} /></label>
        <label className="inline small">Broker commission, %
          <input aria-label="Broker commission" type="number" min="0" max="10" step="0.25" value={commission} onChange={(e) => setCommission(e.target.value)} style={{ width: 80 }} /></label>
        <label className="inline small">Legal and other costs, $
          <input aria-label="Other costs" inputMode="numeric" placeholder="0" value={other ? digits(other).toLocaleString() : ""} onChange={(e) => setOther(e.target.value)} /></label>
      </div>
      {r.price > 0 && (
        <table className="nettable small">
          <tbody>
            <tr><td>Sale price</td><td className="num">{money(r.price)}</td></tr>
            {row(`NYC transfer tax (${pct(r.rates.nyc)})`, r.nycTax)}
            {row(`NYS transfer tax (${pct(r.rates.nys)})`, r.nysTax)}
            {row(`Broker commission (${pct(r.commission / r.price, 2)})`, r.commission)}
            {row("Legal and other costs", r.other)}
            <tr className="net"><td>You keep</td><td className="num" data-testid="net-proceeds">{money(r.net)} <span className="muted small">({Math.round(r.netPct * 100)}% of the price)</span></td></tr>
          </tbody>
        </table>
      )}
      <p className="muted small">An estimate, not tax advice. Rates are for a commercial or vacant-land sale: NYC 1.425% up to $500,000 and 2.625% above, NYS 0.4%, or
        0.65% from $2 million. Mortgage payoff and capital gains tax are not included. Check with your attorney.</p>
    </section>
  );
}

// starting points are shown to two or three figures: more digits would promise precision they do not have
const rough = (v) => { const n = Number(v); if (!n) return 0; const p = 10 ** (Math.floor(Math.log10(n)) - 2); return Math.round(n / p) * p; };

// A $0 value says why, and points to the options that do have a value (2026-12-14).
function Zero({ v, s, sibs }) {
  const others = sibs.filter((t) => String(t.id) !== String(v.id) && Number(t.value) > 0);
  const why = v.structure === "air_rights"
    ? `The lot is already built to its zoning limit: ${num(s.bldgarea)} SF built of ${num(s.bsf)} buildable SF, so there are no unused air rights to sell.`
    : !Number(s.bsf) ? "The zoning tables give this lot no buildable SF, so there is nothing to price per buildable SF."
    : "This is a special site. Fewer than 4 usable development site sales are within 1.5 miles, and we do not price a lot on sales from farther away. Please ask a professional: the Who to call tab lists appraisers that fit this lot.";
  return (
    <div className="zero">
      <p>{why}</p>
      {v.structure === "air_rights" && <p className="muted small">If you know of SF you can sell (for example from a zoning bonus), enter it in a detailed valuation.</p>}
      {others.length > 0 && <p className="small">Instead: {others.map((t, i) => (
        <span key={t.id}>{i ? " or " : ""}<Link to={`/results/${t.id}`}>{KIND[t.structure] || label(t.structure)} {t.structure === "fee" ? money(t.value) : `about ${money(rough(t.value))}${t.unit === "per_year" ? "/yr" : ""}`}</Link></span>
      ))}.</p>}
    </div>
  );
}

function Pull({ x }) {
  if (x == null) return <span className="muted">–</span>;
  const p = Math.round(x * 100);
  if (!p) return <span className="muted">under 1%</span>;
  return <span className={p > 0 ? "up" : "down"}>{p > 0 ? "+" : ""}{p}%</span>;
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

// Leaflet measures its box when the map is built, and a hidden tab has no size, so the map is built only while the Comps
// tab is showing (and rebuilt when the tab is opened again).
function CompMap({ subject, comps, deals, active }) {
  const el = useRef(null);
  useEffect(() => {
    if (!active || !el.current || !subject?.lat) return;
    const map = L.map(el.current, { scrollWheelZoom: false }).setView([subject.lat, subject.lon], 14);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", { attribution: "© OpenStreetMap" }).addTo(map);
    const pts = [[subject.lat, subject.lon]];
    L.circleMarker([subject.lat, subject.lon], { radius: 9, color: "#c0392b", fillOpacity: 0.9 }).addTo(map).bindTooltip("Your site");
    comps.filter((c) => c.lat).forEach((c, i) => {
      pts.push([c.lat, c.lon]);
      L.circleMarker([c.lat, c.lon], { radius: 6, color: c.included ? "#1f3a5f" : "#999", fillOpacity: 0.7 })
        .addTo(map).bindTooltip(`Comp ${i + 1}: ${money(c.price_per_bsf)}/BSF`);
    });
    (deals || []).filter((d) => d.lat).forEach((d, i) => {
      pts.push([d.lat, d.lon]);
      L.circleMarker([d.lat, d.lon], { radius: 7, color: "#16a085", fillOpacity: 0.8 }).addTo(map).bindTooltip(`Deal ${i + 1}: ${d.address}`);
    });
    if (pts.length > 1) map.fitBounds(pts, { padding: [24, 24] });
    return () => map.remove();
  }, [subject, comps, deals, active]);
  return <div ref={el} className="map" />;
}

function downloadComps(comps, filename) {
  const columns = ["included", "sale_date", "primary_bbl", "zonedist1", "bldgclass_at_sale", "permit_types",
    "first_permit_date", "lotfront", "bsf", "sale_price", "price_per_bsf", "normalized_ppbsf", "evidence", "weight", "distance_km"];
  const escape = (value) => `"${String(value ?? "").replaceAll('"', '""')}"`;
  const csv = [columns.join(","), ...comps.map((comp) => columns.map((key) => escape(key === "included" ? (comp[key] ? "yes" : "no") : comp[key])).join(","))].join("\r\n");
  const url = URL.createObjectURL(new Blob(["\ufeff", csv], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `lotwise-comps-${String(filename).replace(/[^a-z0-9-]/gi, "-")}.csv`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// The tab bar (WAI-ARIA tabs): click a tab, or use the arrow keys, Home and End; only the open tab is in the Tab key order.
function Tabs({ tabs, tab, onPick }) {
  const bar = useRef(null);
  const btn = useRef({});
  useLayoutEffect(() => {   // on a phone the bar scrolls sideways: keep the open tab in view (moves the bar only, never the page)
    const el = bar.current, b = btn.current[tab], edge = 32;
    if (!el || !b || el.scrollWidth <= el.clientWidth) return;
    if (b.offsetLeft < el.scrollLeft + edge) el.scrollLeft = b.offsetLeft - edge;
    else if (b.offsetLeft + b.offsetWidth > el.scrollLeft + el.clientWidth - edge) el.scrollLeft = b.offsetLeft + b.offsetWidth - el.clientWidth + edge;
  }, [tab]);
  const keys = (ev) => {
    const i = tabs.findIndex((t) => t.key === tab);
    const j = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: tabs.length - 1 }[ev.key];
    if (j == null) return;
    ev.preventDefault();
    const k = tabs[(j + tabs.length) % tabs.length].key;
    onPick(k);
    btn.current[k]?.focus();
  };
  return (
    <div ref={bar} className="rtabs" role="tablist" aria-label="Valuation sections" onKeyDown={keys}>
      {tabs.map((t) => (
        <button key={t.key} ref={(b) => { btn.current[t.key] = b; }} type="button" role="tab" id={`tab-${t.key}`}
          aria-selected={t.key === tab} aria-controls={`panel-${t.key}`} tabIndex={t.key === tab ? 0 : -1}
          className={t.key === tab ? "on" : ""} onClick={() => onPick(t.key)}>
          {t.label}
        </button>
      ))}
    </div>
  );
}

// Every panel stays mounted and only the open one shows, so the value history and "Who to call" still load in the
// background as soon as the page opens, and switching tabs is instant.
function Panel({ id, tab, children }) {
  return <div className="rpanel" role="tabpanel" id={`panel-${id}`} aria-labelledby={`tab-${id}`} hidden={id !== tab}>{children}</div>;
}

export default function Results() {
  const { vid } = useParams();
  const nav = useNavigate();
  const [params, setParams] = useSearchParams();
  const [v, setV] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [cands, setCands] = useState(null);
  const [within, setWithin] = useState(0);    // "Add a comp" filters: km (0 = any) and the first year to show
  const [since, setSince] = useState("");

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
      const t = params.get("tab");
      nav(`/results/${r.valuation_id}${t ? `?tab=${t}` : ""}`);   // stay on the tab the edit was made from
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
  const deals = e.structure_comps || NONE;
  const removedDeals = e.overrides?.removed_structure || [];
  const isDev = v.engine === "devsite";
  const asking = v.inputs?.asking || {};
  const feeSib = v.structure === "fee" ? v : (v.siblings || []).find((t) => t.structure === "fee");
  const soft = isDev && v.structure !== "fee" && unit !== "per_year";      // a starting point, not a price
  const hasOptions = isDev && v.siblings?.length > 1;
  const impact = dropImpact(v.comps || NONE);
  const shownCands = (cands || NONE).filter((c) => (!within || c.distance_km <= within) && (!since || String(c.sale_date).slice(0, 4) >= since));

  // the tabs this valuation has, in the order the long page used to show them
  const tabs = [
    { key: "overview", label: hasOptions ? "Your options" : "Overview" },
    isDev && { key: "history", label: "Value history" },
    isDev && { key: "professionals", label: "Who to call" },
    isDev && { key: "comps", label: "Comps" },
    isDev && v.structure !== "fee" && { key: "deals", label: "Nearby deals" },
    isDev && { key: "lot", label: "Your lot" },
  ].filter(Boolean);
  const want = params.get("tab") === "how" ? "lot" : params.get("tab");      // this section was its own tab until Dec 2026
  const tab = tabs.some((t) => t.key === want) ? want : tabs[0].key;
  const pick = (k) => setParams(k === tabs[0].key ? {} : { tab: k }, { replace: true });
  const here = tab === tabs[0].key ? "" : `?tab=${tab}`;

  return (
    <div className="page results">
      <div className="crumbs"><Link to="/">My valuations</Link> › <span>{s.label || s.address}</span></div>

      <div className="results-head">
        <div className="muted small">{isDev ? (e.label || KIND[v.structure] || "Development site") : "Income property"} · valued {new Date(v.created_at).toLocaleDateString()}</div>
        <h2>{s.label || s.address}</h2>
        <Tabs tabs={tabs} tab={tab} onPick={pick} />
      </div>
      {e.overrides && <p className="muted small revalued">Re-valued with your edits: {soft ? `about ${money(rough(v.value))}` : fmtUnit(v.value, unit)} · <Link to={`/results/${e.overrides.parent_id}${here}`}>see the previous version</Link></p>}
      {err && <p className="error">{err}</p>}

      <Panel id="overview" tab={tab}>
        {isDev && <LandValue ppbsf={Number(e.fee_ppbsf)} fee={feeSib} bsf={Number(s.bsf)} comps={(v.comps || []).filter((c) => c.included).length} where={s.label} asking={asking} />}
        {hasOptions && <Options sibs={v.siblings} vid={vid} asking={asking} ppbsf={Number(e.fee_ppbsf)} />}
        {isDev && Number(feeSib?.value) > 0 && <NetProceeds key={feeSib.id} estimate={Number(feeSib.value)} asking={Number(asking.fee) || 0} />}
        <section className="card result">
          <div className="value">{soft && Number(v.value) > 0 ? `About ${money(rough(v.value))}` : fmtUnit(v.value, unit)}{soft && Number(v.value) > 0 && <span className="starttag">{START}</span>}</div>
          {soft && Number(v.value) > 0 && <p className="small">{v.structure === "ground_lease"
            ? "Use this to open a negotiation. Lease length, rent increases, upfront payments and who pays taxes can move it a lot."
            : "Use this to open a negotiation. Who the neighbor is, how badly they need the SF and how it transfers can move it a lot."} The part rooted in data is your land value of <b>{money(e.fee_ppbsf)} per buildable SF</b>.</p>}
          {isDev && !Number(v.value) ? <Zero v={v} s={s} sibs={v.siblings || NONE} /> : (
            <div className="muted">
              Likely range {fmtUnit(soft ? rough(v.value_low) : v.value_low, unit)} to {fmtUnit(soft ? rough(v.value_high) : v.value_high, unit)}
            </div>
          )}
          {unit === "per_year" && <p className="muted small">Year-1 ground rent: what a ground lessee would pay in the first year, before increases.</p>}
          {e.lease_rent && Number(v.value) > 0 && <LeaseRent total={Number(v.value)} start={e.lease_rent} />}
          {isDev && Number(v.value) > 0 && <AskCheck key={vid} value={Number(v.value)} unit={unit} stored={asking[v.structure]} />}
          {e.warnings?.length > 0 && <div className="warnings">{e.warnings.map((w, i) => <p key={i} className="warn small">{w}</p>)}</div>}
          <div className="actions">
            <a className="primary button" href={api.url(`/valuations/${vid}/report`)}>Download PDF</a>
            {v.intake_session_id && <Link className="secondary button" to={`/intake/${v.intake_session_id}?form=1`}>Add details</Link>}
            <Link className="secondary button" to="/">My valuations</Link>
          </div>
        </section>
        {!isDev && (
          <section className="card"><h3>Your valuation</h3>
            <div className="formula"><span>{money(e.noi)}<small>annual net income</small></span>÷<span>{num((e.cap_rate || 0) * 100, 2)}%<small>cap rate</small></span></div>
          </section>
        )}
      </Panel>

      {isDev && (
        <Panel id="history" tab={tab}>
          <History vid={vid} structure={v.structure || "fee"} unit={unit} asking={asking[v.structure]} askingLand={asking.fee && s.bsf ? asking.fee / s.bsf : null} />
        </Panel>
      )}

      {isDev && <Panel id="professionals" tab={tab}><Professionals vid={vid} demo={sessionStorage.getItem("lotwise_demo") === String(s.bbl)} /></Panel>}

      {isDev && (
        <Panel id="comps" tab={tab}>
          <section className="card">
            <h3>Comparable development sites</h3>
            <p className="muted small">
              The 4 to 8 commercial site sales most like yours, all in your borough and never more than 1.5 miles away, with a new building or demolition permit filed within 2 years after the sale. One
              and two family homes are left out. Each price is adjusted part of the way for how your site differs. Evidence (0 to 100) is how well a sale's price holds up against its own facts and the sales around it, learned from past sales. Uncheck one to drop it and re-value, or add another nearby.
            </p>
            <CompMap subject={s} comps={v.comps || NONE} deals={v.structure !== "fee" ? deals : NONE} active={tab === "comps"} />
            <div className="table-wrap">
              <table>
                <thead><tr><th>Use</th><th>Sold</th><th>Lot</th><th>What was there</th><th>Permit</th><th>Frontage</th><th>Buildable SF</th><th>Price</th><th>$/BSF</th><th title="Moved part of the way for how your site differs from this one">Adjusted $/BSF</th><th title="How far this price can be trusted as evidence for your site: 100 is best">Evidence</th><th>Weight</th>
                  <th title="How much the land value would move if you dropped only this comp, before another sale takes its place">If dropped</th><th>Distance</th></tr></thead>
                <tbody>
                  {(v.comps || []).map((c) => (
                    <tr key={c.sale_id} className={c.included ? "" : "excluded"}>
                      <td><input type="checkbox" disabled={busy} checked={c.included} onChange={() => edit(c.included ? { remove: [c.sale_id] } : { add: [c.sale_id] })} /></td>
                      <td>{c.sale_date}</td><td>{c.primary_bbl}{c.lots_in_sale > 1 ? ` +${c.lots_in_sale - 1}` : ""}<div className="muted small">{c.zonedist1}</div></td>
                      <td className="small">{cls(c.bldgclass_at_sale)}</td>
                      <td className="small">{(c.permit_types || "").replace("DM", "Demolition").replace("NB", "New building").replace(",", ", ")}<div className="muted small">{c.first_permit_date}</div></td>
                      <td>{num(c.lotfront)} ft</td><td>{num(c.bsf)}</td><td>{money(c.sale_price)}</td><td>{money(c.price_per_bsf)}</td><td><b>{money(c.normalized_ppbsf ?? c.price_per_bsf)}</b></td>
                      <td>{c.evidence ?? "–"}</td><td>{c.weight != null ? Math.round(c.weight * 100) + "%" : "–"}</td>
                      <td><Pull x={impact[c.sale_id]} /></td><td>{num(c.distance_km, 2)} km</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <button className="secondary small" disabled={busy}
              onClick={async () => setCands(cands ? null : await api.get(`/valuations/${vid}/candidates`).catch(() => []))}>
              {cands ? "Close" : "Add a comp"}
            </button>
            {(v.comps || []).length > 0 && <button className="secondary small" onClick={() => downloadComps(v.comps, s.bbl || vid)}>
              Download comps CSV
            </button>}
            {cands && cands.length > 0 && (
              <div className="row filters small">
                <label className="inline">Within <select value={within} onChange={(ev) => setWithin(Number(ev.target.value))}>
                  {[0, 0.5, 1, 2, 4].map((k) => <option key={k} value={k}>{k ? `${k} km` : "any distance"}</option>)}</select></label>
                <label className="inline">Sold since <select value={since} onChange={(ev) => setSince(ev.target.value)}>
                  <option value="">any date</option>
                  {[...new Set(cands.map((c) => String(c.sale_date).slice(0, 4)))].sort().map((y) => <option key={y} value={y}>{y}</option>)}</select></label>
                <span className="muted">{shownCands.length} of {cands.length} sales</span>
              </div>
            )}
            {cands && (shownCands.length === 0 ? <p className="muted small">{cands.length ? "No sales match these filters." : "No other eligible sales nearby."}</p> : (
              <div className="picker table-wrap"><table><tbody>{shownCands.map((c) => (
                <tr key={c.sale_id}><td><button className="chip" disabled={busy} onClick={() => edit({ add: [c.sale_id] })}>Add</button></td>
                  <td>{c.sale_date}</td><td>{c.primary_bbl}</td><td className="small">{cls(c.bldgclass_at_sale)}</td><td>{num(c.lotfront)} ft</td>
                  <td>{money(c.price_per_bsf)}/BSF</td><td>{num(c.distance_km, 2)} km</td></tr>
              ))}</tbody></table></div>
            ))}
          </section>
        </Panel>
      )}

      {isDev && v.structure !== "fee" && (
        <Panel id="deals" tab={tab}>
          <section className="card">
            <h3>Nearby {KIND[v.structure].toLowerCase()} deals</h3>
            {deals.length === 0 && removedDeals.length === 0 ? (
              <p className="muted small">No real {KIND[v.structure].toLowerCase()} deals within 1 mile in the 2 years before this valuation, so the value uses the calibrated multiple.</p>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Use</th><th>Address</th><th>Date</th><th>{v.structure === "air_rights" ? "Price" : "Lease total"}</th><th>{v.structure === "air_rights" ? "Rights SF" : "Lot BSF"}</th><th>{v.structure === "air_rights" ? "$/rights SF" : "$/BSF"}</th><th>Weight</th><th>Distance</th></tr></thead>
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
        </Panel>
      )}

      {isDev && (
        <Panel id="lot" tab={tab}>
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
          {e.steps?.length > 0 && (
            <section className="card">
              <h3>Your valuation</h3>
              <ol className="steps">
                {e.steps.map((st) => (
                  <li key={st.key} className={st.key === "result" ? "final" : ""}>
                    <div><b>{st.label}</b>{st.note && <div className="muted small">{st.note}</div>}</div>
                    <div className="stepval">{stepVal(st)}</div>
                  </li>
                ))}
              </ol>
            </section>
          )}
        </Panel>
      )}
    </div>
  );
}
