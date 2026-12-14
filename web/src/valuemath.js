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
