import { useEffect, useRef, useState } from "react";

// Same page as the HTML version: examples, the lot form, results and the data sample. API unchanged.
const API = "api";
const LABEL = { fee: "Land sale", ground_lease: "Ground lease", air_rights: "Air rights" };
const VCLASS = { "Above market": "v-above", "Below market": "v-below", "In line with market": "v-inline" };
const usd = (v) => "$" + Math.round(v).toLocaleString("en-US");
const num = (s) => { const v = Number(String(s || "").replace(/[^0-9.]/g, "")); return v > 0 ? v : null; };
const plural = (n, w) => `${n} ${w}${n > 1 ? "s" : ""}`;

function Examples({ onPick }) {
  const [list, setList] = useState([]);
  useEffect(() => { fetch(`${API}/examples`).then((r) => r.json()).then(setList); }, []);
  return (
    <div className="examples">
      {list.map((ex) => (
        <button type="button" key={ex.bbl} onClick={() => onPick(ex)}>
          <b>{ex.address}</b><span>{ex.neighborhood}, {ex.borough}</span>
        </button>
      ))}
    </div>
  );
}

function ResultCard({ kind, r }) {
  if (!r.ok) {
    return <div className="card"><div className="kind">{LABEL[kind]}</div><p className="small">{r.message || "Not available."}</p></div>;
  }
  const yr = kind === "ground_lease" ? "/yr" : "";
  let detail = "";
  if (kind === "fee") detail = `${usd(r.land_ppbsf)} per buildable SF x ${r.bsf.toLocaleString("en-US")} SF`;
  if (kind === "ground_lease") detail = `Year-1 rent = ${(r.multiple * 100).toFixed(1)}% of land value` +
    (r.nearby_deals ? `, swayed by ${plural(r.nearby_deals, "nearby deal")}` : "");
  if (kind === "air_rights") detail = `${usd(r.per_unit)} per SF x ${r.quantity_sf.toLocaleString("en-US")} SF ` +
    `(${Math.round(r.multiple * 100)}% of land $/BSF` + (r.nearby_deals ? `, ${plural(r.nearby_deals, "nearby deal")}` : "") + ")";
  return (
    <div className="card">
      <div className="kind">{LABEL[kind]}</div>
      <div className="big">{usd(r.value)}{yr}</div>
      <div className="small">Range {usd(r.low)} to {usd(r.high)}{yr}</div>
      <div className="small">{detail}</div>
      {r.verdict && (
        <>
          <span className={`verdict ${VCLASS[r.verdict.label]}`}>{r.verdict.label}</span>
          <div className="small">Asking {usd(r.verdict.asking)}{yr}: {r.verdict.gap_pct > 0 ? "+" : ""}{r.verdict.gap_pct}% vs estimate</div>
        </>
      )}
    </div>
  );
}

// comps table columns: [field to sort by (null = not sortable), header]
const COMP_COLUMNS = [["sale_date", "Sale date"], [null, "BBL"], ["price_per_bsf", "$/BSF"], ["distance_km", "Distance"], ["weight", "Weight"]];

function Results({ data, title }) {
  const ref = useRef(null);
  const [sort, setSort] = useState({ key: "weight", asc: false });   // default: the comps' model order, heaviest first
  useEffect(() => { ref.current?.scrollIntoView({ behavior: "smooth" }); }, [data]);
  const sortBy = (key) => setSort((s) => ({ key, asc: s.key === key ? !s.asc : true }));
  const comps = [...(data.result.fee.comps || [])].sort((a, b) => {
    const x = a[sort.key], y = b[sort.key];
    return (x < y ? -1 : x > y ? 1 : 0) * (sort.asc ? 1 : -1);
  });
  return (
    <section ref={ref}>
      <h2>{title}</h2>
      <p className="small">
        BBL {data.bbl} · {data.neighborhood}, {data.borough} · zoning {data.zoning} · {data.buildable_sf.toLocaleString("en-US")} buildable SF ·
        valued as of {data.as_of} (data snapshot)
      </p>
      <div className="results">
        {["fee", "ground_lease", "air_rights"].map((k) => <ResultCard key={k} kind={k} r={data.result[k]} />)}
      </div>
      <h2>The 5 comps behind the land value</h2>
      <p className="small">Click a column header to sort; click it again to reverse.</p>
      <table>
        <thead><tr>
          {COMP_COLUMNS.map(([key, label]) => (
            <th key={key} className={key ? "sortable" : ""} onClick={() => key && sortBy(key)}>
              {label}{sort.key === key ? (sort.asc ? " ▲" : " ▼") : ""}
            </th>
          ))}
        </tr></thead>
        <tbody>
          {comps.map((c) => (
            <tr key={c.sale_id}><td>{c.sale_date}</td><td>{c.bbl}</td><td>{usd(c.price_per_bsf)}</td><td>{c.distance_km} km</td>
              <td>{Math.round(c.weight * 100)}%</td></tr>
          ))}
        </tbody>
      </table>
      <p className="small">Land value = the comps' weighted average $/BSF x the lot's buildable SF. Ground lease and air rights convert it
        with the fitted multiples. A verdict compares each asking price with the estimate: more than 15% apart is above or below market.</p>
    </section>
  );
}

function Sample() {
  const [d, setD] = useState(null);
  useEffect(() => { fetch(`${API}/sample`).then((r) => r.json()).then(setD); }, []);
  return (
    <>
      <h2>Data sample</h2>
      <p className="small">3 rows from the <code>dev_site_sales</code> table.</p>
      <table>
        {d ? (
          <>
            <thead><tr>{d.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
            <tbody>{d.rows.map((r, i) => <tr key={i}>{d.columns.map((c) => <td key={c}>{r[c]}</td>)}</tr>)}</tbody>
          </>
        ) : <tbody><tr><td>Loading…</td></tr></tbody>}
      </table>
    </>
  );
}

export default function App() {
  const [mode, setMode] = useState("address");
  const [form, setForm] = useState({ address: "", bbl: "", fee: "", gl: "", ar: "", arSf: "" });
  const [example, setExample] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [data, setData] = useState(null);
  const goRef = useRef(null);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const pick = (ex) => {
    setMode("bbl");
    setExample(ex);
    setForm({ address: `${ex.address}, ${ex.borough}`, bbl: ex.bbl, fee: ex.asking.fee.toLocaleString("en-US"),
              gl: ex.asking.ground_lease.toLocaleString("en-US"), ar: ex.asking.air_rights.toLocaleString("en-US"), arSf: "" });
    goRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
  };

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      let bbl = form.bbl.replace(/\D/g, "");
      let ex = example;
      if (mode === "address") {
        if (!ex || `${ex.address}, ${ex.borough}` !== form.address.trim()) ex = null;
        const g = await fetch(`${API}/bbl?address=${encodeURIComponent(form.address.trim())}`).then((r) => r.json());
        if (g.error) throw new Error(g.error);
        bbl = g.bbl;
      }
      const body = { bbl, air_rights_sf: num(form.arSf), asking: { fee: num(form.fee), ground_lease: num(form.gl), air_rights: num(form.ar) } };
      const d = await fetch(`${API}/value`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
        .then((r) => r.json());
      if (d.error) throw new Error(d.error);
      if (!d.result.fee.ok) throw new Error(d.result.fee.message);
      setData({ ...d, title: ex && ex.bbl === d.bbl ? `${ex.address}, ${ex.borough}` : `BBL ${d.bbl}` });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <main>
      <h1>Lotwise</h1>
      <p className="lead">Value a New York City development site three ways (land sale, ground lease, air rights) and see whether an
        asking price is above, below or in line with market.</p>

      <h2>Examples</h2>
      <p className="small">Pick one to fill the form, then press "Value this lot".</p>
      <Examples onPick={pick} />

      <h2>The lot</h2>
      <form className="card" onSubmit={submit}>
        <div className="toggle" role="tablist">
          <button type="button" className={mode === "address" ? "on" : ""} onClick={() => setMode("address")}>Address</button>
          <button type="button" className={mode === "bbl" ? "on" : ""} onClick={() => setMode("bbl")}>BBL</button>
        </div>
        {mode === "address" ? (
          <div>
            <label htmlFor="address">Address</label>
            <input id="address" placeholder="e.g. 333 Bedford Avenue, Brooklyn" value={form.address} onChange={set("address")} />
          </div>
        ) : (
          <div>
            <label htmlFor="bbl">BBL (10 digits: borough, block, lot)</label>
            <input id="bbl" inputMode="numeric" placeholder="e.g. 3024180001" value={form.bbl} onChange={set("bbl")} />
          </div>
        )}
        <div className="row">
          <div><label htmlFor="ask-fee">Asking price, land sale ($)</label>
            <input id="ask-fee" inputMode="numeric" placeholder="optional" value={form.fee} onChange={set("fee")} /></div>
          <div><label htmlFor="ask-gl">Asking ground rent, year 1 ($/yr)</label>
            <input id="ask-gl" inputMode="numeric" placeholder="optional" value={form.gl} onChange={set("gl")} /></div>
          <div><label htmlFor="ask-ar">Asking price, air rights ($)</label>
            <input id="ask-ar" inputMode="numeric" placeholder="optional" value={form.ar} onChange={set("ar")} /></div>
          <div><label htmlFor="ar-sf">Air rights SF to sell</label>
            <input id="ar-sf" inputMode="numeric" placeholder="all unused buildable SF" value={form.arSf} onChange={set("arSf")} /></div>
        </div>
        <button id="go" ref={goRef} type="submit" disabled={busy}>Value this lot</button>
        <div className="error">{error}</div>
      </form>

      {data && <Results data={data} title={data.title} />}
      <Sample />
    </main>
  );
}
