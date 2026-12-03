"""The accuracy standard: held-out $/BSF error of this app's fee estimate (2026-12-03).

Test set: every cleaned development-site sale dated on or after --from (the newest sales; --from is set to the later of
the two pickers' test-period starts, so neither picker trained on a test sale). Each test sale is valued as the app values
a lot on that date: its live picker chooses 5 comps sold in the 2 years before (same rules as engines.devsite, through
the fast path that is identity-checked against it), the comps are normalized by their own fee multiples, and the base is
scaled by the subject lot's fee multiple. The multiples (BYM2 area part + lot part) are refit on sales before --from only,
two passes, so no test sale feeds a multiple. Multiples are used, never scored on their own.

  cd lotwise/<app>/api && LOTWISE_DATABASE_URL=postgresql:///<db> PYTHONPATH=.:../models \\
      ../models/.venv/bin/python ../models/eval_dollar_bsf.py --from 2025-03-01 --out preds.json
Compare the two apps with final/models/compare_dollar_bsf.py."""
import argparse
import json
import math
import multiprocessing as mp
from datetime import date

import fast_calibrate as FC
from _common import open_db

db = open_db()
from lotwise import calibrate_v2 as K  # noqa: E402
from lotwise.engines import lotmult, params  # noqa: E402


def _work(idx):
    return [(i, FC.fee_base(i)) for i in idx]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="start", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=max(2, mp.cpu_count() - 1))
    a = ap.parse_args()
    A = FC.load()
    picker = db.one("SELECT version, kind FROM model_registry WHERE name = 'comp_ranker'")
    # multiples refit on pre-cutoff sales only (pass 1 normalizes comps with the live multiples, pass 2 with pass 1's)
    mults, lm = None, None
    for _ in range(2):
        res = K.fee_multiples_from(FC.fee_implied_fast(A, 2018, a.start, a.workers, mults=mults, lm=lm))
        mults = {k: v["multiple"] for k, v in res.items() if not k.startswith("_")}
        lm = res["_lot_model"]
    cut = date.fromisoformat(a.start)
    test = [i for i, r in enumerate(A["rows"]) if r["sale_date"] >= cut and r["nta_code"] and r["first_permit_date"]]
    FC._init(A, params.setting("comp_rules"), mults, lm)
    for d in sorted({int(A["day"][i]) for i in test}):
        FC.G["levels"].setdefault(d, FC.nta_levels_for(A, d))
    with mp.get_context("fork").Pool(a.workers) as pool:
        got = dict(x for part in pool.map(_work, [test[j::a.workers] for j in range(a.workers)]) for x in part)
    preds = []
    for i in test:
        r, b = A["rows"][i], got.get(i)
        ok = bool(b and b[0] and not b[2])
        mult = mults.get(r["nta_code"], 1.0) * lotmult.factor(r, lm)
        preds.append({"sale_id": r["sale_id"], "borough": r["borough_name"], "nta_code": r["nta_code"],
                      "sale_date": str(r["sale_date"]), "actual": float(r["price_per_bsf"]), "ok": ok,
                      "base": b[0] if b else None, "multiple": round(mult, 4),
                      "pred": b[0] * mult if ok else None})
    json.dump({"from": a.start, "picker": picker, "sales": len(test), "valued": sum(p["ok"] for p in preds),
               "multiples": {"fit_before": a.start, "sales": lm["sales"], "rho": lm["rho"], "sigma_u": lm["sigma_u"]},
               "preds": preds}, open(a.out, "w"), indent=1, default=str)
    print(f"{len(test)} test sales from {a.start}, {sum(p['ok'] for p in preds)} valued; picker {picker}")


if __name__ == "__main__":
    main()
