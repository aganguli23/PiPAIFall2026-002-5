import { useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router-dom";
import { api, label, money, num } from "../api.js";

const TABS = [
  ["", "Overview"], ["gl", "Ground-lease queue"], ["air", "Air-rights queue"], ["press", "Press deals"],
  ["calibration", "Calibration workbench"], ["multiples", "Structure multiples"], ["structure", "Structure factors & comps"],
  ["quality", "Model quality"], ["models", "Models & settings"],
];

export default function Admin() {
  return (
    <div className="page admin">
      <nav className="tabs">{TABS.map(([p, t]) => <NavLink key={p} end to={`/admin/${p}`}>{t}</NavLink>)}</nav>
      <Routes>
        <Route index element={<Overview />} />
        <Route path="gl" element={<Queue queue="ground_lease" />} />
        <Route path="air" element={<Queue queue="air_rights" />} />
        <Route path="press" element={<Press />} />
        <Route path="calibration" element={<Calibration />} />
        <Route path="quality" element={<Quality />} />
        <Route path="multiples" element={<Multiples />} />
        <Route path="structure" element={<Structure />} />
        <Route path="partners" element={<Partners />} />
        <Route path="market" element={<Market />} />
        <Route path="models" element={<Models />} />
      </Routes>
    </div>
  );
}

function Overview() {
  const [s, setS] = useState(null);
  useEffect(() => { api.get("/admin/stats").then(setS); }, []);
  if (!s) return null;
  return (
    <section className="card">
      <h3>Status</h3>
      <div className="facts">{Object.entries(s).map(([k, v]) => <div key={k}>{label(k)}<b>{num(v)}</b></div>)}</div>
      <h4>Your next steps</h4>
      <ol>
        <li>Retrain the land value model on the Mac (<code>models/refine/</code>, see <code>README.md</code>), then redeploy.</li>
        <li>Review the ground-lease and air-rights queues (mark yes/no, enter price and SF from the document) and add traded.co / The Real Deal deals under Press deals.</li>
        <li>Reverse-value each verified deal in the Calibration workbench (fee, ground lease, air rights) and run the batch on sold development sites.</li>
        <li>Review the air rights and ground lease multiples (Structure multiples tab); promote verified deals to structure comps.</li>
        <li>Add desk-research partners (specialties, boroughs, deal history), log handoff outcomes, then train the referral matcher.</li>
        <li>Train the hybrid LSTM price forecast and turn on valuation history.</li>
      </ol>
    </section>
  );
}

function Queue({ queue }) {
  const [status, setStatus] = useState("pending");
  const [data, setData] = useState({ total: 0, rows: [] });
  const [offset, setOffset] = useState(0);
  const load = () => api.get(`/admin/queues/${queue}?status=${status}&limit=25&offset=${offset}`).then(setData);
  // eslint-disable-next-line react-hooks/exhaustive-deps -- load reads exactly these three
  useEffect(() => { load(); }, [queue, status, offset]);
  const mark = async (doc, st) => {
    const extra = st === "yes" ? { price: prompt("Price (if known)") || null, sf: prompt(queue === "air_rights" ? "SF transferred (if known)" : "Lease SF / BSF (if known)") || null, notes: prompt("Notes") || null } : {};
    await api.patch(`/admin/queues/item/${doc}`, { status: st, review: extra });
    load();
  };
  const promote = async (r) => {
    const rv = r.review || {};
    try {
      await api.post(`/admin/queues/item/${r.document_id}/promote`, { price: rv.price ? Number(rv.price) : null, sf: rv.sf ? Number(rv.sf) : null, notes: rv.notes || null });
      alert("Saved as a structure comp" + (rv.price && rv.sf ? " (verified: it will sway nearby valuations)." : " (listed only: add price and SF to let it sway valuations)."));
    } catch (x) { alert(x.message); }
  };
  return (
    <section className="card">
      <h3>{queue === "ground_lease" ? "Ground-lease review queue (LEAS + MLEA)" : "Air-rights review queue (DEVR + AIRRIGHT)"}</h3>
      <p className="muted small">Index data from the ACRIS API only. Open each document and decide. Nothing here is OCR'd.</p>
      <div className="row">
        {["pending", "yes", "no", "unsure"].map((st) => <button key={st} className={"chip" + (status === st ? " on" : "")} onClick={() => { setStatus(st); setOffset(0); }}>{st}</button>)}
        <span className="muted">{data.total} documents</span>
      </div>
      <table>
        <thead><tr><th>Date</th><th>Type</th><th>Amount</th><th>BBLs / addresses</th><th>Parties</th><th>Remarks</th><th>Docs</th><th>Decision</th></tr></thead>
        <tbody>
          {data.rows.map((r) => (
            <tr key={r.document_id}>
              <td>{r.document_date}</td><td>{r.doc_type}{r.air_rights_flag ? " · air flag" : ""}</td><td>{money(r.amount)}</td>
              <td className="small">{(r.addresses || []).join("; ")}<br />{(r.bbls || []).join(", ")}</td>
              <td className="small">{(r.parties || []).map((p) => `${p.type === "1" ? "P1" : "P2"}: ${p.name}`).join(" · ")}</td>
              <td className="small">{r.remarks}</td>
              <td><a href={r.detail_url} target="_blank" rel="noreferrer">detail</a> · <a href={r.image_url} target="_blank" rel="noreferrer">image</a></td>
              <td className="nowrap">
                {status === "yes" && <button className="chip on" onClick={() => promote(r)}>→ structure comp</button>}
                <button className="chip" onClick={() => mark(r.document_id, "yes")}>yes</button>
                <button className="chip" onClick={() => mark(r.document_id, "no")}>no</button>
                <button className="chip" onClick={() => mark(r.document_id, "unsure")}>?</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="row">
        <button className="secondary small" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 25))}>Prev</button>
        <button className="secondary small" disabled={offset + 25 >= data.total} onClick={() => setOffset(offset + 25)}>Next</button>
      </div>
    </section>
  );
}

function SimpleForm({ fields, onSubmit, submitLabel }) {
  const [f, setF] = useState({});
  return (
    <form className="inline-form" onSubmit={async (e) => { e.preventDefault(); await onSubmit(f); setF({}); }}>
      {fields.map(([k, lab, type, opts]) => (
        <label key={k}>{lab}
          {opts ? (
            <select value={f[k] ?? ""} onChange={(e) => setF({ ...f, [k]: e.target.value })}>
              <option value="">Select…</option>{opts.map((o) => <option key={o} value={o}>{label(o)}</option>)}
            </select>
          ) : (
            <input type={type || "text"} value={f[k] ?? ""} onChange={(e) => setF({ ...f, [k]: e.target.value })} />
          )}
        </label>
      ))}
      <button className="primary">{submitLabel}</button>
    </form>
  );
}

const clean = (f) => Object.fromEntries(Object.entries(f).filter(([, v]) => v !== "" && v != null).map(([k, v]) => [k, ["price", "sf", "sale_price", "sf_override", "implied_multiple"].includes(k) ? Number(v) : v]));

function Press() {
  const [rows, setRows] = useState([]);
  const load = () => api.get("/admin/press-deals").then(setRows);
  useEffect(() => { load(); }, []);
  return (
    <section className="card">
      <h3>Press deals (traded.co, The Real Deal)</h3>
      <SimpleForm submitLabel="Add deal" onSubmit={async (f) => { await api.post("/admin/press-deals", clean(f)); load(); }}
        fields={[["source", "Source", null, ["traded.co", "therealdeal", "other"]], ["url", "Article URL"], ["deal_date", "Deal date", "date"],
          ["address", "Address"], ["bbl", "BBL"], ["structure", "Structure", null, ["fee", "ground_lease", "air_rights"]],
          ["price", "Price", "number"], ["sf", "SF", "number"], ["notes", "Notes"]]} />
      <table>
        <thead><tr><th>Date</th><th>Source</th><th>Address</th><th>Structure</th><th>Price</th><th>SF</th><th>By</th><th></th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.id}><td>{r.deal_date}</td><td>{r.url ? <a href={r.url} target="_blank" rel="noreferrer">{r.source}</a> : r.source}</td><td>{r.address}</td><td>{label(r.structure)}</td><td>{money(r.price)}</td><td>{num(r.sf)}</td><td>{r.entered_by}</td>
          <td>{r.structure !== "fee" && <button className="chip" onClick={async () => { try { await api.post(`/admin/press-deals/${r.id}/promote`); alert("Saved as a structure comp."); } catch (x) { alert(x.message); } }}>→ structure comp</button>}</td></tr>)}</tbody>
      </table>
    </section>
  );
}

function Calibration() {
  const [res, setRes] = useState(null);
  const [runs, setRuns] = useState([]);
  const [sum, setSum] = useState(null);
  const [err, setErr] = useState("");
  const [batch, setBatch] = useState("");
  const load = () => { api.get("/admin/calibration").then(setRuns); api.get("/admin/calibration/summary").then(setSum); };
  useEffect(() => { load(); }, []);
  const imp = (r) => r.implied?.[r.structure || "fee"] || {};
  return (
    <>
      <section className="card">
        <h3>Calibration workbench (reverse valuation)</h3>
        <p className="muted small">Value a deal that already happened at its actual price, using only comps that sold before it. The engine solves for the
          multiple that reproduces the price: for fee deals that is the neighborhood (NTA) multiple, for ground leases and air rights the structure factor.</p>
        <SimpleForm submitLabel="Run reverse valuation" onSubmit={async (f) => {
          setErr("");
          try { setRes(await api.post("/admin/calibration", clean(f))); load(); } catch (x) { setErr(x.message); }
        }} fields={[["address", "Address"], ["structure", "Deal structure", null, ["fee", "ground_lease", "air_rights"]], ["sale_price", "Actual price", "number"],
          ["sale_date", "Deal date", "date"], ["sf_override", "SF override (e.g. air rights SF transferred)", "number"], ["source_ref", "ACRIS doc ID / article URL"], ["notes", "Notes"]]} />
        {err && <div className="error">{err}</div>}
        {res && (
          <div className="calres">
            <b>{res.subject.label}</b> · {res.subject.nta_name} · SF used {num(res.bsf_used)} · comps base {money(res.base_ppbsf)}/BSF · unadjusted {money(res.unadjusted_value)}
            <div className="facts">
              <div>all-in multiple<b>{num(res.implied.fee.all_in_multiple, 3)}</b></div>
              <div>implied NTA multiple<b>{num(res.implied[res.structure || "fee"].implied_nta_multiple, 3)}</b></div>
              <div>implied {label(res.structure)} factor<b>{num(res.implied[res.structure || "fee"].implied_structure_factor, 3)}</b></div>
            </div>
          </div>
        )}
      </section>
      <section className="card">
        <h3>Batch: reverse-value sold development sites</h3>
        <p className="muted small">Runs up to 200 per click here (the whole city: <code>models/calibrate_from_sales.py</code> on the Mac). Results feed the per-NTA summary below.</p>
        <div className="row">
          <input placeholder="NTA code (blank = all)" value={batch} onChange={(e) => setBatch(e.target.value)} />
          <button className="primary small" onClick={async () => { const r = await api.post("/admin/calibration/batch-from-sales", { nta_code: batch || null, limit: 200 }); alert(`Ran ${r.ran} reverse valuations`); load(); }}>Run batch</button>
        </div>
      </section>
      {sum && (
        <section className="card">
          <h3>Per-neighborhood sale price vs comps (fee deals)</h3>
          <p className="muted small">Diagnostic only: how far sales land from their comps. No multiple is applied to land $/BSF.</p>
          {sum.structures.length > 0 && <p>Structure factors implied so far: {sum.structures.map((x) => `${label(x.structure)} ${num(x.median_implied_factor, 3)} (${x.runs} deals)`).join(" · ")}</p>}
          <table><thead><tr><th>NTA</th><th>Neighborhood</th><th>Borough</th><th>Runs</th><th>Median implied</th><th>IQR</th><th>Current</th></tr></thead>
            <tbody>{sum.nta.map((n) => <tr key={n.nta_code}><td>{n.nta_code}</td><td>{n.nta_name}</td><td>{n.borough}</td><td>{n.runs}</td><td><b>{num(n.median_implied, 3)}</b></td>
              <td>{num(n.p25, 2)} – {num(n.p75, 2)}</td><td>{num(n.current_multiple, 3)}{n.is_placeholder ? " (placeholder)" : ""}</td></tr>)}</tbody></table>
        </section>
      )}
      <section className="card">
        <h3>Runs</h3>
        <table>
          <thead><tr><th>#</th><th>Property</th><th>NTA</th><th>Structure</th><th>Price</th><th>Base $/BSF</th><th>All-in</th><th>Implied NTA</th><th>Implied factor</th><th>By</th><th></th></tr></thead>
          <tbody>{runs.map((r) => <tr key={r.id}><td>{r.id}</td><td>{r.label}</td><td>{r.nta_code}</td><td>{label(r.structure || "fee")}</td><td>{money(r.sale_price)}</td><td>{money(r.base_ppbsf)}</td>
            <td>{num(imp(r).all_in_multiple, 3)}</td><td>{num(imp(r).implied_nta_multiple, 3)}</td><td>{num(imp(r).implied_structure_factor, 3)}</td><td>{r.created_by}</td>
            <td>{["ground_lease", "air_rights"].includes(r.structure) && (r.structure_comp_id ? `comp #${r.structure_comp_id}` :
              <button className="chip" onClick={async () => { await api.post(`/admin/calibration/${r.id}/promote`); load(); }}>→ structure comp</button>)}</td></tr>)}</tbody>
        </table>
      </section>
    </>
  );
}

function Multiples() {
  const [rows, setRows] = useState([]);
  const [filter, setFilter] = useState("");
  useEffect(() => { api.get("/admin/nta-multiples").then(setRows); }, []);
  const pct = (v, d) => (v == null ? "-" : `${(Number(v) * 100).toFixed(d)}%`);
  const shown = rows.filter((r) => !filter || `${r.nta_code} ${r.nta_name} ${r.borough}`.toLowerCase().includes(filter.toLowerCase()));
  return (
    <section className="card">
      <h3>Air rights and ground lease multiples by NTA</h3>
      <p className="muted small">The conversion from land value to each structure: air rights price per SF as a share of land $/BSF
        (default 50%), and the total value of a ground lease as a share of land value (default 60%). Shifted from the defaults by the real deals
        in and near each NTA, fitted with a BYM2 model with lot features; each lot's size, density and transit adjust it further. Hard caps: air rights 75% of land $/BSF, ground leases 100%. Land $/BSF
        itself has no multiple: it is the comps' average.</p>
      <input placeholder="Filter neighborhoods…" value={filter} onChange={(e) => setFilter(e.target.value)} />
      <table>
        <thead><tr><th>NTA</th><th>Neighborhood</th><th>Borough</th><th>Air rights</th><th>AR deals</th><th>Ground lease</th><th>GL deals</th></tr></thead>
        <tbody>{shown.map((r) => (
          <tr key={r.nta_code}>
            <td>{r.nta_code}</td><td>{r.nta_name}</td><td>{r.borough}</td>
            <td>{pct(r.ar_multiple, 0)}</td><td>{r.ar_deals ?? 0}</td><td>{pct(r.gl_multiple, 1)}</td><td>{r.gl_deals ?? 0}</td>
          </tr>
        ))}</tbody>
      </table>
    </section>
  );
}

function Structure() {
  const [factors, setFactors] = useState([]);
  const [comps, setComps] = useState([]);
  const [syn, setSyn] = useState(false);
  const load = () => { api.get("/admin/structure-factors").then(setFactors); api.get(`/admin/structure-comps?synthetic=${syn}`).then(setComps); };
  useEffect(load, [syn]);
  return (
    <>
      <section className="card">
        <h3>Structure factors</h3>
        <table>
          <thead><tr><th>Structure</th><th>Factor</th><th>Status</th><th>By</th></tr></thead>
          <tbody>{factors.map((f) => (
            <tr key={f.structure}><td>{label(f.structure)}</td>
              <td><input className="tiny" defaultValue={f.factor} onBlur={async (e) => { if (Number(e.target.value) !== Number(f.factor)) { await api.put("/admin/structure-factors", { structure: f.structure, factor: Number(e.target.value) }); load(); } }} /></td>
              <td>{f.is_placeholder ? <span className="warn">placeholder</span> : "set"}</td><td>{f.updated_by}</td></tr>
          ))}</tbody>
        </table>
      </section>
      <section className="card">
        <h3>Verified structure comps (ground leases & air rights)</h3>
        <SimpleForm submitLabel="Add verified deal" onSubmit={async (f) => { await api.post("/admin/structure-comps", clean(f)); load(); }}
          fields={[["structure", "Structure", null, ["ground_lease", "air_rights"]], ["source", "Source", null, ["acris_review", "press_deal", "manual"]],
            ["source_ref", "Doc ID / URL"], ["address", "Address"], ["deal_date", "Deal date", "date"], ["price", "Price", "number"],
            ["sf", "SF", "number"], ["implied_multiple", "Implied multiple (from calibration)", "number"], ["notes", "Notes"]]} />
        <div className="chips">
          <button className={"chip" + (!syn ? " on" : "")} onClick={() => setSyn(false)}>Real deals</button>
          <button className={"chip" + (syn ? " on" : "")} onClick={() => setSyn(true)}>Synthetic (training only)</button>
        </div>
        <div className="table-wrap"><table>
          <thead><tr><th>Structure</th><th>Address</th><th>NTA</th><th>Date</th><th>Price / lease total</th><th>SF</th><th>$/SF</th><th>Fee $/BSF then</th><th>Implied multiple</th><th>Fit weight</th><th>Notes</th></tr></thead>
          <tbody>{comps.map((c) => <tr key={c.id}><td>{label(c.structure)}</td><td>{c.address || c.bbl}</td><td>{c.nta_code}</td><td>{c.deal_date}</td>
            <td>{money(c.comp_metric_value ?? c.price)}</td><td>{num(c.comp_metric_sf ?? c.sf)}</td>
            <td>{c.comp_metric_value && c.comp_metric_sf ? money(c.comp_metric_value / c.comp_metric_sf) : money(c.price_per_sf)}</td>
            <td>{money(c.engine_base_ppbsf)}</td><td>{num(c.implied_multiple, 4)}</td><td>{num(c.fit_weight, 2)}</td>
            <td className="small">{(c.notes || "").slice(0, 80)}</td></tr>)}</tbody>
        </table></div>
      </section>
    </>
  );
}

function Partners() {
  const [data, setData] = useState({ total: 0, rows: [], counts: [] });
  const [type, setType] = useState("");
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const [hand, setHand] = useState([]);
  const [brokers, setBrokers] = useState([]);
  const load = () => {
    api.get(`/admin/partners?limit=50&offset=${offset}${type ? "&partner_type=" + type : ""}${q ? "&q=" + encodeURIComponent(q) : ""}`).then(setData);
    api.get("/admin/handoffs").then(setHand);
    api.get("/admin/broker-referrals").then(setBrokers);
  };
  // eslint-disable-next-line react-hooks/exhaustive-deps -- the search box (q) runs only when Search is pressed
  useEffect(() => { load(); }, [type, offset]);
  const types = ["listing_broker", "appraiser", "valuation_firm", "attorney", "surveyor", "photographer", "expediter", "zoning_consultant"];
  return (
    <>
      <section className="card">
        <h3>Broker referrals</h3>
        <p className="muted small">What sellers saw on "Who to call" and which firm sites they opened, once per valuation. Monthly bids for the paid slots: group 1
          is a place among the three shown (from $250), group 2 the top spot among them (from $500). Only the 10 best fits for a site can win there.</p>
        <div className="picker table-wrap"><table>
          <thead><tr><th>Firm</th><th>Site sales on record</th><th>Shown</th><th>Opened</th><th>Group 1 bid</th><th>Group 2 bid</th></tr></thead>
          <tbody>{brokers.map((b) => <tr key={b.firm}><td>{b.firm}</td><td>{num(b.deals)}</td><td>{num(b.shown)}</td><td>{num(b.clicks)}</td>
            {[1, 2].map((g) => <td key={g}><input inputMode="numeric" size="6" aria-label={`${b.firm} group ${g} monthly bid`} defaultValue={b[`bid${g}`] ?? ""} placeholder="none" onBlur={async (e) => {
              const n = Number(e.target.value) || null;
              if (n === (b[`bid${g}`] ?? null)) return;
              try { await api.put("/admin/broker-bids", { firm: b.firm, group: g, monthly_bid: n }); load(); } catch (x) { alert(x.message); e.target.value = b[`bid${g}`] ?? ""; }
            }} /></td>)}</tr>)}</tbody>
        </table></div>
      </section>
      <section className="card">
        <h3>Referral partners ({num(data.total)})</h3>
        <p className="muted small">{data.counts.map((c) => `${label(c.partner_type)} · ${c.source}: ${num(c.n)}`).join("  |  ")}</p>
        <p className="muted small">NYS DOS licensees are the universe; desk research adds specialties, boroughs and deal history, which the matcher uses.</p>
        <SimpleForm submitLabel="Add partner" onSubmit={async (f) => { await api.post("/admin/partners", { ...clean(f), boroughs: f.boroughs ? f.boroughs.split(",").map((s) => s.trim()) : [] }); load(); }}
          fields={[["partner_type", "Type", null, types], ["name", "Name"], ["firm", "Firm"], ["website", "Website"], ["phone", "Phone"],
            ["email", "Email"], ["boroughs", "Boroughs (comma separated)"], ["specialties", "Specialties"], ["license_number", "License #"], ["notes", "Source / notes"]]} />
        <div className="row">
          <select value={type} onChange={(e) => { setType(e.target.value); setOffset(0); }}><option value="">All types</option>{types.map((t) => <option key={t} value={t}>{label(t)}</option>)}</select>
          <input placeholder="Search name, firm, specialty" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && (setOffset(0), load())} />
          <button className="secondary small" onClick={() => { setOffset(0); load(); }}>Search</button>
        </div>
        <table>
          <thead><tr><th>Type</th><th>Firm</th><th>Name</th><th>Boroughs</th><th>Specialties</th><th>Deals</th><th>License</th><th>Source</th><th></th></tr></thead>
          <tbody>{data.rows.map((p) => <tr key={p.id}><td>{label(p.partner_type)}</td><td>{p.website ? <a href={p.website} target="_blank" rel="noreferrer">{p.firm}</a> : p.firm}</td><td>{p.name}</td>
            <td>{(p.boroughs || []).join(", ")}</td><td className="small">{p.specialties}</td><td>{p.deals}</td><td className="small">{p.license_type} {p.license_number}</td><td>{p.source}</td>
            <td><button className="chip" onClick={async () => { const ref = prompt("Deal (address / BBL and year)"); if (ref) { await api.post(`/admin/partners/${p.id}/deals`, { sale_ref: ref, role: prompt("Role (e.g. seller broker)") || null }); load(); } }}>+ deal</button></td></tr>)}</tbody>
        </table>
        <div className="row">
          <button className="secondary small" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 50))}>Prev</button>
          <button className="secondary small" disabled={offset + 50 >= data.total} onClick={() => setOffset(offset + 50)}>Next</button>
        </div>
      </section>
      <section className="card">
        <h3>Referral handoffs (outcome labels for the matcher)</h3>
        <table><thead><tr><th>#</th><th>Valuation</th><th>Partner</th><th>Type</th><th>Score</th><th>Why</th><th>Outcome</th></tr></thead>
          <tbody>{hand.map((h) => <tr key={h.id}><td>{h.id}</td><td>{h.label}</td><td>{h.firm || h.name}</td><td>{label(h.partner_type)}</td><td>{num(h.score, 2)}</td><td className="small">{h.reasons}</td>
            <td><select value={h.status} onChange={async (e) => { await api.patch(`/admin/handoffs/${h.id}`, { status: e.target.value }); load(); }}>
              {["logged", "contacted", "engaged", "declined"].map((x) => <option key={x}>{x}</option>)}</select></td></tr>)}</tbody></table>
      </section>
    </>
  );
}

function Market() {
  const [area, setArea] = useState("NYC");
  const [gran, setGran] = useState("year");
  const [d, setD] = useState(null);
  useEffect(() => { api.get(`/admin/market-index?area=${encodeURIComponent(area)}&granularity=${gran}`).then(setD); }, [area, gran]);
  if (!d) return null;
  const pts = d.rows.map((r) => Number(r.median_ppbsf));
  const fc = d.forecast?.forecast_ppbsf || [];
  const all = [...pts, ...fc];
  const max = Math.max(...all, 1), W = 760, H = 170, n = all.length || 1;
  const xy = (v, i) => `${(i / Math.max(n - 1, 1)) * (W - 40) + 30},${H - 20 - (v / max) * (H - 40)}`;
  return (
    <section className="card">
      <h3>Median development-site $/BSF</h3>
      <div className="row">
        <select value={area} onChange={(e) => setArea(e.target.value)}>{["NYC", ...d.areas.filter((a) => a !== "NYC")].map((a) => <option key={a}>{a}</option>)}</select>
        <select value={gran} onChange={(e) => setGran(e.target.value)}><option value="year">Yearly</option><option value="quarter">Quarterly</option></select>
        <span className="muted small">{d.forecast ? `Forecast: ${d.forecast.version}` : "Forecast appears here after the hybrid LSTM is trained (models/train_price_forecast.py)."}</span>
      </div>
      <svg className="spark" viewBox={`0 0 ${W} ${H}`}>
        <polyline fill="none" stroke="#1f3a5f" strokeWidth="2" points={pts.map(xy).join(" ")} />
        {fc.length > 0 && <polyline fill="none" stroke="#c0392b" strokeDasharray="5 4" strokeWidth="2" points={[pts.length - 1, ...fc.map((_, i) => pts.length + i)].map((i) => xy(all[i], i)).join(" ")} />}
        {pts.map((v, i) => <circle key={i} cx={xy(v, i).split(",")[0]} cy={xy(v, i).split(",")[1]} r="3" fill="#1f3a5f"><title>{d.rows[i].period}: {money(v)} ({d.rows[i].n_sales} sales)</title></circle>)}
      </svg>
      <table><thead><tr><th>Period</th><th>Median $/BSF</th><th>Sales</th></tr></thead>
        <tbody>{d.rows.map((r) => <tr key={r.period}><td>{r.period}</td><td>{money(r.median_ppbsf)}</td><td>{r.n_sales}</td></tr>)}</tbody></table>
    </section>
  );
}

function Models() {
  const [models, setModels] = useState([]);
  const [settings, setSettings] = useState([]);
  useEffect(() => { api.get("/admin/models").then(setModels); api.get("/admin/settings").then(setSettings); }, []);
  return (
    <>
      <section className="card">
        <h3>Model registry</h3>
        <p className="muted small">Trained models are exported to <code>api/lotwise/model_store/</code> by the scripts in <code>models/</code>, registered with kind "trained",
          and picked up after a redeploy. Until then every slot runs its baseline.</p>
        <table><thead><tr><th>Name</th><th>Version</th><th>Kind</th><th>Metrics</th><th>Notes</th></tr></thead>
          <tbody>{models.map((m) => <tr key={m.name}><td>{m.name}</td><td>{m.version}</td><td>{m.kind}</td><td className="small">{JSON.stringify(m.metrics)}</td><td className="small">{m.notes}</td></tr>)}</tbody></table>
      </section>
      <section className="card">
        <h3>Settings</h3>
        <table><tbody>{settings.map((s) => <tr key={s.key}><td>{s.key}</td><td><code className="small">{JSON.stringify(s.value)}</code></td></tr>)}</tbody></table>
      </section>
    </>
  );
}

function Quality() {
  const [q, setQ] = useState(null);
  useEffect(() => { api.get("/admin/quality").then(setQ); }, []);
  if (!q) return <div className="muted">Loading…</div>;
  const ranker = q.models.find((m) => m.name === "comp_ranker");
  const rm = ranker?.metrics || {};
  const bt = q.backtest?.summary || {};
  const ci = (x) => (x ? `${num(x[0], 3)} (95% interval ${num(x[1], 3)} to ${num(x[2], 3)})` : "–");
  return (
    <>
      <section className="card">
        <h3>Comp universe</h3>
        <p className="muted small">Sales followed by an NB or DM permit on the lot, $/BSF outliers beyond 3 SD of their borough removed.</p>
        <div className="facts"><div>Sales<b>{num(q.universe?.sales)}</b></div><div>Usable<b>{num(q.universe?.usable)}</b></div>
          <div>Outliers removed<b>{num(q.universe?.outliers)}</b></div><div>From<b>{q.universe?.first}</b></div><div>To<b>{q.universe?.last}</b></div></div>
      </section>
      <section className="card">
        <h3>Earlier comp picker (replaced by the land value model)</h3>
        <p>Live: <b>{ranker?.version}</b> ({ranker?.kind})</p>
        <p className="muted small">Held-out sales {rm.test_period?.join(" to ")} (n = {num(rm.test)}). Median error of the 5-comp value, lower is better.</p>
        <table><tbody>
          <tr><td>Random 5 comps (baseline)</td><td>{num(rm.random_median_error, 3)}</td></tr>
          <tr><td>Hand-weighted similarity</td><td>{num(rm.similarity_median_error, 3)}</td></tr>
          <tr><td>Trained (PCA lot profiles)</td><td><b>{num(rm.trained_median_error, 3)}</b></td></tr>
          <tr><td>Trained minus random</td><td>{ci(rm.trained_minus_random)}</td></tr>
          <tr><td>Trained minus similarity</td><td>{ci(rm.trained_minus_similarity)}</td></tr>
        </tbody></table>
        {rm.top_features && <p className="muted small">Strongest signals: {rm.top_features.slice(0, 8).map((f) => f[0]).join(", ")}</p>}
      </section>
      <section className="card">
        <h3>Structure valuations (leave-one-out on real deals)</h3>
        <table><thead><tr><th>Structure</th><th>Deals</th><th>Model</th><th>0.50 / 0.60 default only</th><th>MN+BK level only</th><th>Within 25%</th></tr></thead>
          <tbody>{["air_rights", "ground_lease"].map((k) => bt[k] && (
            <tr key={k}><td>{label(k)}</td><td>{bt[k].n}</td><td><b>{num(bt[k].median_abs_log_error, 3)}</b></td><td>{num(bt[k].prior_only, 3)}</td>
              <td>{num(bt[k].level_only, 3)}</td><td>{bt[k].within_25pct != null ? Math.round(bt[k].within_25pct * 100) + "%" : "–"}</td></tr>))}</tbody></table>
        <p className="muted small">Errors are median |log(predicted / actual)|: 0.3 means a typical miss of about 35%.</p>
      </section>
      <section className="card">
        <h3>Calibration runs</h3>
        <table><thead><tr><th>#</th><th>When</th><th>Kind</th><th>By</th><th>Summary</th></tr></thead>
          <tbody>{q.batches.map((b) => <tr key={b.id}><td>{b.id}</td><td>{new Date(b.created_at).toLocaleString()}</td><td>{label(b.kind)}</td><td>{b.created_by}</td>
            <td className="small">{JSON.stringify(b.summary).slice(0, 160)}</td></tr>)}</tbody></table>
      </section>
    </>
  );
}
