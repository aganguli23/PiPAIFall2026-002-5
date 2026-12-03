import { useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router-dom";
import { api, label, money, num } from "../api.js";

const TABS = [
  ["", "Overview"], ["calibration", "Calibration workbench"], ["multiples", "Structure multiples"], ["structure", "Structure factors & comps"],
  ["quality", "Model quality"], ["models", "Models & settings"],
];

export default function Admin() {
  return (
    <div className="page admin">
      <nav className="tabs">{TABS.map(([p, t]) => <NavLink key={p} end to={`/admin/${p}`}>{t}</NavLink>)}</nav>
      <Routes>
        <Route index element={<Overview />} />
        <Route path="calibration" element={<Calibration />} />
        <Route path="quality" element={<Quality />} />
        <Route path="multiples" element={<Multiples />} />
        <Route path="structure" element={<Structure />} />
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
        <li>Retrain the comp picker (<code>models/train_simple_picker.py</code>) and the structure picker (<code>models/train_structure_ranker.py</code>) on the Mac, then redeploy.</li>
        <li>Run the calibration (structure comps backfill, structure multiples by NTA with the pull from adjacent NTAs, backtest) and review it in the Calibration workbench.</li>
        <li>Check the held-out accuracy under Model quality before switching a model on in Models &amp; settings.</li>
      </ol>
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
        (default 50%), and year-1 ground rent as a share of land value (default 4%). Shifted from the defaults by the real deals
        in and near each NTA, fitted with a ridge linear regression with lot features; each lot's size, density and transit adjust it further. Capped at air rights 20-75% and ground lease 2-10%. Land $/BSF
        itself has no multiple: it is the comps' weighted average.</p>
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
          <thead><tr><th>Structure</th><th>Address</th><th>NTA</th><th>Date</th><th>Price / yr-1 rent</th><th>SF</th><th>$/SF</th><th>Fee $/BSF then</th><th>Implied multiple</th><th>Fit weight</th><th>Notes</th></tr></thead>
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
        <h3>Fee comp picker</h3>
        <p>Live: <b>{ranker?.version}</b> ({ranker?.kind})</p>
        <p className="muted small">Held-out sales {rm.test_period?.join(" to ")} (n = {num(rm.test)}). Median error of the 5-comp value, lower is better.</p>
        <table><tbody>
          <tr><td>Random 5 comps (baseline)</td><td>{num(rm.random_median_error, 3)}</td></tr>
          <tr><td>Hand-weighted similarity</td><td>{num(rm.similarity_median_error, 3)}</td></tr>
          <tr><td>{rm.k ? "Simple picker (segments + regression)" : "Trained (PCA lot profiles)"}</td><td><b>{num(rm.trained_median_error, 3)}</b></td></tr>
          <tr><td>Trained minus random</td><td>{ci(rm.trained_minus_random)}</td></tr>
          <tr><td>Trained minus similarity</td><td>{ci(rm.trained_minus_similarity)}</td></tr>
        </tbody></table>
        {rm.top_features && <p className="muted small">Strongest signals: {rm.top_features.slice(0, 8).map((f) => f[0]).join(", ")}</p>}
        {rm.k && (
          <>
            <p className="muted small">Simple picker: comps must share the subject's market segment (k-means, {rm.k} segments, widened to the
              next-closest segments only if fewer than 5 qualify). Comp weights come from a regression fitted to minimize price error on
              completed sales: a positive weight means the comp counts less as that feature grows.</p>
            <table><thead><tr><th>Feature</th><th>Weight (per unit)</th></tr></thead>
              <tbody>{Object.entries(rm.beta || {}).map(([f, b]) => <tr key={f}><td>{label(f)}</td><td>{num(b, 4)}</td></tr>)}</tbody></table>
          </>
        )}
      </section>
      <section className="card">
        <h3>Structure valuations (leave-one-out on real deals)</h3>
        <table><thead><tr><th>Structure</th><th>Deals</th><th>Model</th><th>0.50 / 0.04 prior only</th><th>MN+BK level only</th><th>Within 25%</th></tr></thead>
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
