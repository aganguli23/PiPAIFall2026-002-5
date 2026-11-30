import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, label, money } from "../api.js";
import { useUser } from "../App.jsx";

export default function Home() {
  const [rows, setRows] = useState([]);
  const [busy, setBusy] = useState(false);
  const nav = useNavigate();
  const ai = useUser()?.user?.features?.ai_chat;   // AI chat and voice are set aside for now: straight to the form
  const [drafts, setDrafts] = useState([]);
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
      <section className="card start">
        <h2>Start a valuation</h2>
        {ai ? <>
        <p>The assistant asks a few questions about your property and fills in the form for you. You review everything before
          anything is valued.</p>
        <div className="row">
          <button className="primary" disabled={busy} onClick={() => start("chat")}>Chat with the assistant</button>
          <button className="secondary" disabled={busy} onClick={() => start("voice")}>Talk by voice</button>
        </div>
        </> : <>
        <p>Answer a few questions about your property. You review everything before anything is valued.</p>
        <div className="row">
          <button className="primary" disabled={busy} onClick={() => start("form")}>Start a valuation</button>
        </div>
        </>}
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
        <h3>My valuations</h3>
        {rows.length === 0 ? <p className="muted">None yet. Start one above: it takes a few minutes.</p> : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Property</th><th>Fee value</th><th>Air rights</th><th>Ground rent</th><th>Income value</th><th>Date</th></tr></thead>
              <tbody>
                {groups.map((g) => (
                  <tr key={g.key} className="rowlink" onClick={() => nav(`/results/${g.first}`)}>
                    <td><Link to={`/results/${g.first}`} onClick={(e) => e.stopPropagation()}>{g.label || "–"}</Link></td>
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
