// "Get a professional opinion": who to call next. Three brokers ranked for this site by their own sales (ask them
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

// One broker: why this firm, then its most similar sale as the proof, and a button to call it. The first earned pick is
// marked as the best match for this site (2026-12-14).
function Broker({ b, n, onOpen }) {
  const top = n === 1 && !b.sponsored;
  const tel = b.phone && `tel:${b.phone.replace(/[^\d+]/g, "")}`;
  return (
    <li className={"pro" + (b.sponsored ? " sponsored" : "") + (top ? " top" : "")}>
      {top && <div className="bestmatch">Best match for your site</div>}
      <div className="pro-head"><b>{n ? `${n}. ` : ""}{b.broker_firm}</b>
        {b.sponsored ? <span className="starttag">Sponsored</span> : b.partner && <span className="starttag">Lotwise partner</span>}</div>
      {top && <div className="small"><b>Our top pick:</b> ranked first for your site on how close, how similar and how recent its site sales are.</div>}
      <div className="small">{b.why}.</div>
      <div className="muted small">Most like yours: {b.address}{b.neighborhood ? `, ${b.neighborhood}` : ""}, sold for {money(b.sale_price)}. {b.reason}.
        {b.named_brokers ? ` Brokers: ${b.named_brokers.split(/\s*;\s*/).slice(0, 3).join(", ")}.` : ""}
        {b.firm_then ? ` Sold as ${b.firm_then}, now part of ${b.broker_firm}.` : ""}</div>
      <div className="pro-cta">
        {tel ? <a className={(top ? "primary" : "secondary") + " button small"} href={tel} onClick={() => onOpen(b.broker_firm, "call")}
          aria-label={`Call ${b.broker_firm} at ${b.phone}`}>Call {b.phone}</a>
          : b.website && <a className={(top ? "primary" : "secondary") + " button small"} href={b.website} target="_blank" rel="noreferrer"
            onClick={() => onOpen(b.broker_firm)}>Contact {b.broker_firm}</a>}
        {top && tel && <span className="muted small">Ask for a free broker opinion of value.</span>}
      </div>
      <div className="pro-links small">
        {b.website && tel && <a href={b.website} target="_blank" rel="noreferrer" onClick={() => onOpen(b.broker_firm)}>Website</a>}
        <a href={b.source_url} target="_blank" rel="noreferrer">Source: {host(b.source_url)}</a>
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

  const opened = (firm, event = "website") => api.post(`/valuations/${vid}/broker-click`, { firm, event }).catch(() => {});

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
            <h4>Brokers who sold sites like yours</h4>
            {d.brokers.length === 0 ? <p className="muted small">No announced sales near this lot yet.</p> : (
              <ul className="pro-list">
                {d.brokers.map((b, i) => <Broker key={b.broker_firm} b={b} n={i + 1} onOpen={opened} />)}
                {d.sponsored && <Broker b={d.sponsored} onOpen={opened} />}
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
      <p className="muted small">Brokers are ranked by their announced site sales: how close, how similar and how recent. Nobody can pay to change that
        order. {d?.sponsored || d?.brokers?.some((b) => b.partner) ? "Firms marked Sponsored or Lotwise partner pay Lotwise." : "No firm on this page pays Lotwise."} Appraisal and
        environmental firms come from our research of their public work.</p>
    </section>
  );
}
