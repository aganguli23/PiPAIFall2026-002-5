// "Get a professional opinion": who to call next. Three brokers who just sold development sites like this one (ask them
// for a full consultation or an opinion of value), three appraisal firms that fit what is being valued, and three
// environmental firms matched to this lot's own flags (E-designation, nearby cleanups, existing building, zoning).
import { useEffect, useState } from "react";
import { api, money, num } from "../api.js";

const host = (u) => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return ""; } };

function Firm({ f }) {
  return (
    <li className="pro">
      <div className="pro-head">
        <b>{f.firm}</b>
        <span className="muted small">{f.office}</span>
      </div>
      <div className="small">{f.reason}.</div>
      <div className="muted small">{f.evidence} {f.evidence_url && <a href={f.evidence_url} target="_blank" rel="noreferrer">source</a>}</div>
      <div className="pro-links small">
        {f.website && <a href={f.website} target="_blank" rel="noreferrer">Website</a>}
        {f.phone && <a href={`tel:${f.phone.replace(/[^\d]/g, "")}`}>{f.phone}</a>}
      </div>
    </li>
  );
}

export default function Professionals({ vid }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    setD(null);
    api.get(`/valuations/${vid}/professionals`).then(setD).catch((x) => setErr(x.message || "Could not load recommendations."));
  }, [vid]);

  return (
    <section className="card">
      <h3>Get a professional opinion</h3>
      <p className="muted small">Our number is a starting point. Before you list, talk to the people who price sites like yours for a living.
        Brokers usually give a consultation or an opinion of value for free. A lender or a court will want a formal appraisal, and most
        buyers will ask for an environmental report.</p>
      {err && <p className="error">{err}</p>}
      {!d && !err && <p className="muted small">Finding brokers, appraisers and environmental firms for this lot…</p>}
      {d && (
        <div className="pros">
          <div>
            <h4>Brokers who just sold sites like yours</h4>
            {d.brokers.length === 0 ? <p className="muted small">No announced sales near this lot yet.</p> : (
              <ul className="pro-list">
                {d.brokers.map((b, i) => (
                  <li key={i} className="pro">
                    <div className="pro-head"><b>{b.broker_firm}</b><span className="muted small">{b.named_brokers}</span></div>
                    <div className="small">Sold {b.address}{b.neighborhood ? `, ${b.neighborhood}` : ""}
                      {b.sale_price ? ` for ${money(b.sale_price)}` : ""}.</div>
                    <div className="muted small">{b.reason}. <a href={b.source_url} target="_blank" rel="noreferrer">{host(b.source_url)}</a></div>
                  </li>
                ))}
              </ul>
            )}
            {d.brokers.length > 0 && <p className="small tip-line">Ask them for a full consultation or a broker opinion of value on your site.</p>}
          </div>
          <div>
            <h4>Appraisers</h4>
            <ul className="pro-list">{d.appraisers.map((f) => <Firm key={f.firm} f={f} />)}</ul>
            <p className="small tip-line">Ask for an MAI appraisal if you need a number a lender, partner or court will accept.</p>
          </div>
          <div>
            <h4>Environmental firms</h4>
            <ul className="env-signals small">{d.env_signals.map((s, i) => <li key={i}>{s}</li>)}</ul>
            <ul className="pro-list">{d.environmental.map((f) => <Firm key={f.firm} f={f} />)}</ul>
            {d.oer_nearby.length > 0 && (
              <div className="muted small">Nearest city cleanup projects: {d.oer_nearby.map((o, i) => (
                <span key={i}>{i ? "; " : ""}<a href={o.doc_url} target="_blank" rel="noreferrer">{o.project}</a> ({num(o.distance_mi, 2)} mi, {o.phase})</span>
              ))}</div>
            )}
          </div>
        </div>
      )}
      <p className="muted small">Brokers come from public sale announcements (press releases and news). Appraisal and environmental firms come
        from our research of their public work. Lotwise is not paid for these recommendations.</p>
    </section>
  );
}
