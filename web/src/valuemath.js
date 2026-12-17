// Value math the results page does in the browser (2026-12-14). Mirrors api/lotwise/engines/devsite.py.

// The land $/BSF is the weighted geometric mean of the included comps' adjusted $/BSF. Dropping one comp renormalises the others'
// weights (the same softmax over fewer comps), so its effect is exact, before the comp picker fills the gap with another sale.
// Returns { sale_id: fractional change in land $/BSF if that comp alone were dropped }.
export function dropImpact(comps) {
  const used = comps.map((c) => ({ ...c, weight: Number(c.weight), price_per_bsf: Number(c.normalized_ppbsf ?? c.price_per_bsf) }))
    .filter((c) => c.included && c.weight > 0 && c.price_per_bsf > 0);
  if (used.length < 2) return {};
  const total = used.reduce((a, c) => a + c.weight, 0);
  const lg = (c) => Math.log(Math.max(Number(c.price_per_bsf), 1));
  const all = used.reduce((a, c) => a + (c.weight / total) * lg(c), 0);
  return Object.fromEntries(used.map((c) => {
    const rest = total - c.weight;
    const without = used.reduce((a, d) => (d === c ? a : a + (d.weight / rest) * lg(d)), 0);
    return [c.sale_id, Math.exp(without - all) - 1];
  }));
}

// What a seller keeps from a land sale (2026-12-16). Sellers pay both NYC transfer taxes on a commercial / vacant-land sale:
// NYC Real Property Transfer Tax 1.425% up to $500,000 and 2.625% above it (on the whole price, not a marginal rate), and
// NYS transfer tax 0.4%, or 0.65% for a non-residential sale in NYC of $2 million or more. Commission and other costs are the
// seller's own numbers. Not tax advice: the page says so.
export function transferTaxRates(price) {
  const p = Number(price) || 0;
  return { nyc: p > 500000 ? 0.02625 : 0.01425, nys: p >= 2000000 ? 0.0065 : 0.004 };
}

export function netProceeds(price, { commissionPct = 0, otherCosts = 0 } = {}) {
  const p = Math.max(Number(price) || 0, 0);
  const r = transferTaxRates(p);
  const nycTax = p * r.nyc, nysTax = p * r.nys;
  const commission = p * Math.max(Number(commissionPct) || 0, 0) / 100;
  const other = Math.max(Number(otherCosts) || 0, 0);
  const costs = nycTax + nysTax + commission + other;
  return { price: p, rates: r, nycTax, nysTax, commission, other, costs, net: p - costs, netPct: p ? (p - costs) / p : 0 };
}
