// The seller's front door: one lot (address or BBL), optional asking prices, one button. Values the land sale, ground lease
// and air rights together (POST /valuations/quick) and opens the results. The 10 example lots fill the form.
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api.js";

const ASK = [
  ["fee", "Land sale price", "$"],
  ["ground_lease", "Ground lease, total value", "$"],
  ["air_rights", "Air rights price", "$"],
];
const digits = (s) => String(s || "").replace(/[^\d]/g, "");
const commas = (s) => (digits(s) ? Number(digits(s)).toLocaleString() : "");

// The pitch link: /lotwise/?address=<address> opens this form with the address typed in, and the visitor presses the button.
// /lotwise/?demo=<BBL> values that lot at once and turns on the made-up broker bids for it, in this browser tab only.
const DEMO = digits(new URLSearchParams(location.search).get("demo"));
const ADDRESS = (new URLSearchParams(location.search).get("address") || "").slice(0, 120);

export default function QuickValue() {
  const nav = useNavigate();
  const [mode, setMode] = useState("address");
  const [text, setText] = useState(ADDRESS);
  const [asking, setAsking] = useState({});
  const [sf, setSf] = useState("");
  const [showAsk, setShowAsk] = useState(false);
  const [examples, setExamples] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const started = useRef(false);
  useEffect(() => { api.get("/examples").then(setExamples).catch(() => {}); }, []);
  useEffect(() => {
    if (DEMO.length !== 10 || started.current) return;
    started.current = true;
    sessionStorage.setItem("lotwise_demo", DEMO);
    setMode("bbl");
    setText(DEMO);
    setBusy(true);
    api.post("/valuations/quick", { bbl: DEMO, asking: {}, air_rights_sf: null }).then((r) => nav(`/results/${r.valuation_ids[0]}`, { replace: true }))
      .catch((x) => { setErr(x.message || "Could not value this lot."); setBusy(false); });
  }, [nav]);

  const pick = (x) => {
    setMode("bbl");
    setText(x.bbl);
    setAsking(Object.fromEntries(Object.entries(x.asking || {}).map(([k, v]) => [k, String(v)])));
    setShowAsk(true);
    setErr("");
  };

  const go = async (e) => {
    e.preventDefault();
    setBusy(true);
    setErr("");
    try {
      const body = { asking: Object.fromEntries(Object.entries(asking).map(([k, v]) => [k, Number(digits(v)) || null])),
        air_rights_sf: Number(digits(sf)) || null };
      if (mode === "bbl") body.bbl = digits(text); else body.address = text;
      const r = await api.post("/valuations/quick", body);
      nav(`/results/${r.valuation_ids[0]}`);
    } catch (x) {
      setErr(x.message || "Could not value this lot.");
      setBusy(false);
    }
  };

  return (
    <section className="card start">
      <h2>What is your site worth?</h2>
      <p>Enter the lot. We work out what your land is worth per buildable SF from real nearby sales, then what that means
        for selling the land, ground leasing it, or selling its unused air rights. Add your asking prices to see whether they are in line with the market.</p>
      <form onSubmit={go}>
        <div className="tabs">
          <button type="button" className={mode === "address" ? "on" : ""} onClick={() => { setMode("address"); setText(""); }}>Address</button>
          <button type="button" className={mode === "bbl" ? "on" : ""} onClick={() => { setMode("bbl"); setText(""); }}>BBL</button>
        </div>
        <div className="row quick-row">
          <input value={text} onChange={(e) => setText(e.target.value)} required
            placeholder={mode === "bbl" ? "10 digits, for example 3005550005" : "Street address and borough, for example 155 King St, Brooklyn"} />
          <button className="primary" disabled={busy || !text.trim()}>{busy ? "Valuing…" : "Value my site"}</button>
        </div>
        <button type="button" className="link small" onClick={() => setShowAsk(!showAsk)}>
          {showAsk ? "Hide asking prices" : "Add your asking prices (optional)"}
        </button>
        {showAsk && (
          <div className="ask-grid">
            {ASK.map(([k, lbl, unit]) => (
              <label key={k}>{lbl} <span className="muted small">{unit}</span>
                <input inputMode="numeric" value={commas(asking[k])} placeholder="optional"
                  onChange={(e) => setAsking({ ...asking, [k]: digits(e.target.value) })} />
              </label>
            ))}
            <label>Air rights to sell <span className="muted small">SF, blank means all unused</span>
              <input inputMode="numeric" value={commas(sf)} placeholder="optional" onChange={(e) => setSf(digits(e.target.value))} />
            </label>
          </div>
        )}
        {err && <div className="error">{err}</div>}
      </form>
      {examples.length > 0 && (
        <div className="examples">
          <div className="muted small">Or try an example lot (fills the form with a sample asking price):</div>
          <div className="chips">
            {examples.map((x) => (
              <button key={x.bbl} type="button" className="chip" onClick={() => pick(x)} title={`BBL ${x.bbl}`}>
                {x.address}<span className="muted"> · {x.neighborhood}</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
