// Compare two to four lots side by side (2026-12-14): picked with the checkboxes on My valuations, ?ids= holds one
// valuation id per lot. Each column shows the lot, its three options and the land price per buildable SF.
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, money, num } from "../api.js";

const KINDS = [["fee", "Land sale"], ["ground_lease", "Ground lease (start)"], ["air_rights", "Air rights (start)"]];

export default function Compare() {
  const [params] = useSearchParams();
  const ids = (params.get("ids") || "").split(",").filter((x) => /^\d+$/.test(x)).slice(0, 4);
  const key = ids.join(",");
  const [rows, setRows] = useState(null);
  useEffect(() => {
    setRows(null);
    Promise.all(key.split(",").filter(Boolean).map((id) => api.get(`/valuations/${id}`).catch((x) => ({ id, error: x.message }))))
      .then(setRows);
  }, [key]);

  if (ids.length < 2) return (
    <div className="page"><section className="card"><h3>Compare lots</h3>
      <p className="muted">Tick two to four lots on <Link to="/">My valuations</Link>, then press Compare.</p></section></div>
  );
  if (!rows) return <div className="center muted">Loading…</div>;

  const cols = rows.map((v) => {
    const by = Object.fromEntries((v.siblings || [v]).map((t) => [t.structure || t.engine, t]));
    const s = v.subject || {};
    return { v, s, by, link: `/results/${(by.fee || v).id}` };
  });
  const best = (k) => Math.max(...cols.map((c) => (c.by[k]?.unit === "per_year" ? 0 : Number(c.by[k]?.value) || 0)));
  const psf = (c) => Number(c.v.explanation?.fee_ppbsf) || (c.by.fee && Number(c.s.bsf) ? Number(c.by.fee.value) / Number(c.s.bsf) : 0);
  const bestPsf = Math.max(...cols.map(psf));
  const line = (label, f) => <tr><th>{label}</th>{cols.map((c, i) => <td key={i}>{c.v.error ? "" : f(c)}</td>)}</tr>;

  return (
    <div className="page">
      <div className="crumbs"><Link to="/">My valuations</Link> › <span>Compare lots</span></div>
      <section className="card">
        <h3>Compare lots</h3>
        <div className="table-wrap">
          <table className="compare-table">
            <thead><tr><th></th>{cols.map((c, i) => <th key={i}>{c.v.error ? <span className="error">{c.v.error}</span>
              : <Link to={c.link}>{c.s.label || c.s.address}</Link>}</th>)}</tr></thead>
            <tbody>
              {line("Land $ per buildable SF", (c) => <span className={"psf" + (psf(c) && psf(c) === bestPsf ? " best" : "")}>{psf(c) ? money(psf(c)) : "–"}</span>)}
              {line("Neighborhood", (c) => c.s.nta_name || "–")}
              {line("Zoning", (c) => c.s.zonedist1 || "–")}
              {line("Lot area", (c) => `${num(c.s.lotarea)} SF`)}
              {line("Buildable SF", (c) => num(c.s.bsf))}
              {line("Unused buildable SF", (c) => num(Math.max((c.s.bsf || 0) - (c.s.bldgarea || 0), 0)))}
              {KINDS.map(([k, label]) => (
                <tr key={k}><th>{label}</th>{cols.map((c, i) => {
                  const t = c.by[k];
                  if (!t) return <td key={i} className="muted">–</td>;
                  const per = t.unit === "per_year" ? "/yr" : "";      // a lease valued before December 2026 is a yearly rent, not a total
                  const top = !per && Number(t.value) > 0 && Number(t.value) === best(k);
                  return <td key={i}><Link to={`/results/${t.id}`} className={top ? "best" : ""}>{money(t.value)}{per}</Link>
                    <div className="muted small">{money(t.value_low)} to {money(t.value_high)}{per}</div></td>;
                })}</tr>
              ))}
              {line("Valued", (c) => new Date(c.v.created_at).toLocaleDateString())}
            </tbody>
          </table>
        </div>
        <p className="muted small">The highest value in each row is in bold. Land $ per buildable SF is the fair way to compare lots of different sizes.</p>
      </section>
    </div>
  );
}
