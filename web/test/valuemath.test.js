import { describe, expect, it } from "vitest";
import { dropImpact } from "../src/valuemath.js";

describe("dropImpact", () => {
  it("matches re-computing the weighted geometric mean without the comp", () => {
    const comps = [
      { sale_id: "a", included: true, weight: 0.5, price_per_bsf: 100 },
      { sale_id: "b", included: true, weight: 0.3, price_per_bsf: 200 },
      { sale_id: "c", included: true, weight: "0.2", price_per_bsf: "400" },   // the API may send numbers as strings
      { sale_id: "x", included: false, weight: 0.4, price_per_bsf: 999 },
    ];
    const gm = (cs) => { const t = cs.reduce((a, c) => a + c[1], 0); return Math.exp(cs.reduce((a, c) => a + (c[1] / t) * Math.log(c[0]), 0)); };
    const all = gm([[100, 0.5], [200, 0.3], [400, 0.2]]);
    const r = dropImpact(comps);
    expect(r.a).toBeCloseTo(gm([[200, 0.3], [400, 0.2]]) / all - 1, 10);
    expect(r.c).toBeCloseTo(gm([[100, 0.5], [200, 0.3]]) / all - 1, 10);
    expect(r.a).toBeGreaterThan(0);   // dropping the cheapest comp raises the value
    expect(r.x).toBeUndefined();      // excluded comps have no effect to show
  });

  it("uses the adjusted price, which is what the value averages", () => {
    const r = dropImpact([{ sale_id: "a", included: true, weight: 0.5, price_per_bsf: 900, normalized_ppbsf: 100 }, { sale_id: "b", included: true, weight: 0.5, price_per_bsf: 50, normalized_ppbsf: 400 }]);
    expect(r.a).toBeCloseTo(1, 10);   // 200 today, 400 without the first
  });

  it("has nothing to say with fewer than two comps", () => {
    expect(dropImpact([{ sale_id: "a", included: true, weight: 1, price_per_bsf: 100 }])).toEqual({});
  });
});
