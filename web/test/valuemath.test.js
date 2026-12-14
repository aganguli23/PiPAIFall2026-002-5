import { describe, expect, it } from "vitest";
import { atFar, dropImpact } from "../src/valuemath.js";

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

  it("has nothing to say with fewer than two comps", () => {
    expect(dropImpact([{ sale_id: "a", included: true, weight: 1, price_per_bsf: 100 }])).toEqual({});
  });
});

describe("atFar", () => {
  const subject = { lotarea: 2000, bsf: 8000, bldgarea: 3000 };   // FAR 4, 5,000 unused SF
  const sibs = [{ structure: "fee", value: 800000 }, { structure: "ground_lease", value: 40000 }, { structure: "air_rights", value: 250000 }];

  it("scales land and ground rent with buildable SF and air rights with unused SF", () => {
    const r = atFar(sibs, subject, 6);   // 12,000 buildable, 9,000 unused
    expect(r.fee).toBeCloseTo(1200000);
    expect(r.ground_lease).toBeCloseTo(60000);
    expect(r.air_rights).toBeCloseTo(450000);
  });

  it("keeps air rights fixed when the seller gave the SF, and floors unused SF at 0", () => {
    expect(atFar(sibs, subject, 6, 1000).air_rights).toBe(250000);
    expect(atFar(sibs, subject, 1).air_rights).toBe(0);
  });
});
