import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, money } from "../api.js";
import { useUser } from "../App.jsx";
import QuickValue from "./QuickValue.jsx";

// A lot valued before this quarter began gets re-checked against today's sales: a move of 10% or more shows on its row.
const quarterStart = () => { const d = new Date(); return new Date(d.getFullYear(), Math.floor(d.getMonth() / 3) * 3, 1); };

function Moved({ id }) {
  const [m, setM] = useState(null);
  useEffect(() => { api.get(`/valuations/${id}/today`).then(setM).catch(() => {}); }, [id]);
  if (!m?.alert) return null;
  const p = Math.round(m.change * 100);
  return (
    <Link to={`/results/${id}?tab=history`} className={"moved " + (p > 0 ? "up" : "down")} onClick={(e) => e.stopPropagation()}
      title={`Valued ${money(m.valued)} on ${m.valued_on}; today ${money(m.today.value)}`}>
      {p > 0 ? "Up" : "Down"} {Math.abs(p)}% since you valued it: {money(m.today.value)} today
    </Link>
  );
}

export default function Home() {
  const [rows, setRows] = useState([]);
  const [busy, setBusy] = useState(false);
  const nav = useNavigate();
  const ai = useUser()?.user?.features?.ai_chat;   // AI chat and voice are set aside for now: straight to the form
  const [drafts, setDrafts] = useState([]);
  const [pick, setPick] = useState([]);   // lots ticked for Compare (their first valuation id)
  const toggle = (id) => setPick((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id].slice(-4)));
  const [saved] = useState(() => new URLSearchParams(location.search).get("saved") === "1");
  useEffect(() => {
    api.get("/valuations").then(setRows).catch(() => {});
    api.get("/intake/drafts").then(setDrafts).catch(() => {});
  }, []);

  const [err, setErr] = useState("");
  const start = async (mode) => {
    setBusy(true);
    setErr("");
    try {
      const s = await api.post("/intake/sessions", { mode });
      nav(mode === "form" ? `/intake/${s.id}?form=1` : `/intake/${s.id}`);
    } catch (x) {
      setErr(x.message);
      setBusy(false);
    }
  };

  // one row per property (intake): the latest value for each structure, newest property first
  const groups = Object.values(rows.reduce((acc, r) => {
    const key = r.intake_session_id ? `s${r.intake_session_id}` : `v${r.id}`;
    const g = (acc[key] ||= { key, label: r.label, by: {}, date: r.created_at, first: r.id, newest: r.id });
    g.by[r.structure || r.engine] = r;
    if (r.structure === "fee" || r.engine === "fundamental") g.first = r.id;
    if (r.id > g.newest) { g.newest = r.id; g.date = r.created_at; }
    return acc;
  }, {})).sort((a, b) => b.newest - a.newest);

  return (
    <div className="page">
      <QuickValue />
      <section className="card">
        <div className="row-between">
          <div>
            <b>Have tenants, filed plans, or an income property?</b>
            <div className="muted small">Answer a few more questions and we account for them. You review everything before anything is valued.</div>
          </div>
          <div className="row">
            {ai && <button className="secondary small" disabled={busy} onClick={() => start("chat")}>Chat with the assistant</button>}
            <button className="secondary small" disabled={busy} onClick={() => start("form")}>Detailed valuation</button>
          </div>
        </div>
        {err && <div className="error">{err}</div>}
      </section>
      {saved && <div className="saved-note">Saved. You can finish anytime from "In progress" below.</div>}
      {drafts.length > 0 && (
        <section className="card">
          <h3>In progress</h3>
          <div className="table-wrap"><table>
            <thead><tr><th>Property</th><th>Questions left</th><th>Last edited</th><th></th></tr></thead>
            <tbody>{drafts.map((d) => (
              <tr key={d.id}>
                <td>{d.address || "Address not given yet"}</td>
                <td>{d.left === 0 ? "None, ready to submit" : d.left}</td>
                <td>{new Date(d.updated_at).toLocaleDateString()}</td>
                <td><button className="primary small" onClick={() => nav(`/intake/${d.id}?form=1`)}>Continue</button></td>
              </tr>))}</tbody>
          </table></div>
        </section>
      )}
      <section className="card">
        <div className="row-between">
          <h3>My valuations</h3>
          {groups.length > 1 && <button className="secondary small" disabled={pick.length < 2} onClick={() => nav(`/compare?ids=${pick.join(",")}`)}>
            {pick.length < 2 ? "Tick 2 to 4 lots to compare" : `Compare ${pick.length} lots`}</button>}
        </div>
        {rows.length === 0 ? <p className="muted">None yet. Enter a lot above: it takes a few seconds.</p> : (
          <div className="table-wrap">
            <table>
              <thead><tr>{groups.length > 1 && <th aria-label="Compare"></th>}<th>Property</th><th>Land sale</th><th>Air rights</th><th>Ground rent</th><th>Income value</th><th>Date</th></tr></thead>
              <tbody>
                {groups.map((g) => (
                  <tr key={g.key} className="rowlink" onClick={() => nav(`/results/${g.first}`)}>
                    {groups.length > 1 && <td onClick={(e) => e.stopPropagation()}>
                      <input type="checkbox" aria-label={`Compare ${g.label || "this lot"}`} checked={pick.includes(g.first)} onChange={() => toggle(g.first)} /></td>}
                    <td><Link to={`/results/${g.first}`} onClick={(e) => e.stopPropagation()}>{g.label || "–"}</Link>
                      {g.by.fee && new Date(g.date) < quarterStart() && <div><Moved id={g.by.fee.id} /></div>}</td>
                    {["fee", "air_rights", "ground_lease", "fundamental"].map((k) => (
                      <td key={k}>{g.by[k] ? (
                        <Link to={`/results/${g.by[k].id}`} onClick={(e) => e.stopPropagation()}>
                          {money(g.by[k].value)}{k === "ground_lease" ? "/yr" : ""}
                        </Link>) : <span className="muted">–</span>}</td>
                    ))}
                    <td>{new Date(g.date).toLocaleDateString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
