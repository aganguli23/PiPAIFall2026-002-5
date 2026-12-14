// Value math the results page does in the browser (2026-12-14). Both mirror api/lotwise/engines/devsite.py.

// The land $/BSF is the weighted geometric mean of the included comps' $/BSF. Dropping one comp renormalises the others'
// weights (the same softmax over fewer comps), so its effect is exact, before the comp picker fills the gap with another sale.
// Returns { sale_id: fractional change in land $/BSF if that comp alone were dropped }.
export function dropImpact(comps) {
  const used = comps.map((c) => ({ ...c, weight: Number(c.weight), price_per_bsf: Number(c.price_per_bsf) }))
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

// What each option would be worth at another max FAR, holding today's prices per SF. Land sale and ground lease scale with
// buildable SF (lot area x FAR); air rights scale with unused SF (buildable minus what is built), unless the seller gave a size.
export function atFar(sibs, subject, far, fixedRightsSf) {
  const area = Number(subject.lotarea) || 0, bsf = Number(subject.bsf) || 0, built = Number(subject.bldgarea) || 0;
  const newBsf = area * far;
  return Object.fromEntries(sibs.map((t) => {
    const k = t.structure || t.engine, val = Number(t.value) || 0;
    if (k === "air_rights") {
      if (fixedRightsSf) return [k, val];
      const was = Math.max(bsf - built, 0), now = Math.max(newBsf - built, 0);
      const per = was > 0 ? val / was : null;   // $ per rights SF; unknown when the lot had none to sell
      return [k, per == null ? null : per * now];
    }
    return [k, bsf > 0 ? (val / bsf) * newBsf : null];
  }));
}
