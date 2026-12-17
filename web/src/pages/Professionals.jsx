// Who to call next. On top, three brokers ranked for this site by their own sales, each with a call button. Below, three
// appraisal firms that fit what is being valued and three environmental firms matched to this lot's own flags
// (E-designation, nearby cleanups, existing building, zoning).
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
        {f.phone && <a href={dial(f.phone)}>{f.phone}</a>}
      </div>
    </li>
  );
}

const dial = (p) => `tel:+1${p.replace(/[^\d]/g, "")}`;

// One broker: why this firm, its most similar sale as the proof, and a button to call. Without a phone number on file the website is the button.
function Broker({ b, n, onOpen }) {
  const first = b.phone ? "secondary" : "primary";
  return (
    <li className={"broker" + (b.sponsored ? " sponsored" : "")}>
      <div className="broker-head"><span className="broker-n">{n}</span><b>{b.broker_firm}</b>
        {b.sponsored && <span className="starttag paid">{b.paid === "top" ? "Sponsored top spot" : "Sponsored"}</span>}</div>
      <div className="broker-why">{b.why}.</div>
      <div className="muted small">Most like yours: {b.address}{b.neighborhood ? `, ${b.neighborhood}` : ""}, sold for {money(b.sale_price)}. {b.reason}.
        {b.named_brokers ? ` Brokers: ${b.named_brokers.split(/\s*;\s*/).slice(0, 3).join(", ")}.` : ""}
        {b.firm_then ? ` Sold as ${b.firm_then}, now part of ${b.broker_firm}.` : ""} <a href={b.source_url} target="_blank" rel="noreferrer">Source: {host(b.source_url)}</a></div>
      <div className="broker-actions">
        {b.phone && <a className="primary button call" href={dial(b.phone)} onClick={() => onOpen(b.broker_firm, "call")} aria-label={`Call ${b.broker_firm}, ${b.phone}`}>Call {b.phone}</a>}
        {b.website && <a className={`${first} button`} href={b.website} target="_blank" rel="noreferrer" onClick={() => onOpen(b.broker_firm, "website")}>Website</a>}
      </div>
    </li>
  );
}

const GROUP = {
  1: ["Group 1: a place among the three", "The winner is the first considered for the three spots. Past sales fill the rest."],
  2: ["Group 2: the top spot", "Only the three firms shown can win it. The winner goes first."],
};

// How the paid slots were filled. Only on the pitch demo, with made-up bids.
function Auction({ a }) {
  return (
    <div className="auction">
      <div className="pro-head"><b>How the paid spots were filled</b><span className="starttag paid">Demo bids, made up</span></div>
      <p className="muted small">A firm has to fit the site first: only the 10 firms with the most comparable past sales can win. Then each spot is drawn by lottery: a firm's chance is its share of the bids in the draw, so a bigger bid raises the odds but never guarantees the spot. Bids are paid on top of the broker plan, which is $250 a month and later $500. No firm here has bid or paid.
        {a.bids.some((b) => b.group === 1 && b.result === "won" && b.rank > 10) && " For this demo, the group 1 winner is treated as one of the 10."}</p>
      <div className="auction-groups">
        {[1, 2].map((g) => (
          <div key={g}>
            <b>{GROUP[g][0]}</b>
            <div className="muted small">{GROUP[g][1]} Bids start at {money(a.floor[g])} a month.</div>
            <table><tbody>
              {a.bids.filter((b) => b.group === g).map((b) => (
                <tr key={b.firm} className={b.result === "won" ? "won" : ""}><td>{b.firm}</td><td>{money(b.bid)}</td><td>{b.chance > 0 ? `${Math.round(b.chance * 100)}% chance` : ""}</td><td>{b.result === "won" ? "Drawn, won the spot" : b.result[0].toUpperCase() + b.result.slice(1)}</td></tr>
              ))}
            </tbody></table>
          </div>
        ))}
      </div>
    </div>
  );
}

export default function Professionals({ vid, demo }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    setD(null);
    api.get(`/valuations/${vid}/professionals${demo ? "?demo=true" : ""}`).then(setD).catch((x) => setErr(x.message || "Could not load recommendations."));
  }, [vid, demo]);

  const opened = (firm, event) => api.post(`/valuations/${vid}/broker-click`, { firm, event }).catch(() => {});

  if (err) return <section className="card"><p className="error">{err}</p></section>;
  if (!d) return <section className="card"><p className="muted small">Finding brokers, appraisers and environmental firms for this lot…</p></section>;

  return (
    <>
      <section className="card brokers">
        <h3>Brokers who sold sites like yours</h3>
        <p>Ask for a full consultation or an opinion of value on your site. Brokers usually give one for free.</p>
        {d.brokers.length === 0 ? <p className="muted small">No announced sales near this lot yet.</p> : (
          <ul className="broker-list">{d.brokers.map((b, i) => <Broker key={b.broker_firm} b={b} n={i + 1} onOpen={opened} />)}</ul>
        )}
        {d.auction && <Auction a={d.auction} />}
        <p className="muted small">Brokers are ranked by their single most comparable past sale: how close, how similar in price and how recent.
          A firm can pay for a spot only if it is already among the 10 best fits for the site, and a paid spot is always marked Sponsored.
          {d.auction ? " The bids on this page are a demo." : d.brokers.some((b) => b.sponsored) ? "" : " No broker on this page pays Lotwise."}</p>
      </section>

      <section className="card">
        <h3>Appraisers and environmental firms</h3>
        <p className="muted small">A lender or a court will want a formal appraisal, and most buyers will ask for an environmental report. These firms come from our research of their public work.</p>
        <div className="pros">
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
      </section>
    </>
  );
}
