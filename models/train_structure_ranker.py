"""Train the structure comp picker (which up-to-3 same-structure deals within 1 mile count first).

Training data: the synthetic comps (handoff: training and testing only). Each synthetic comp is valued as of its deal date
with candidates drawn from real + synthetic deals (its own parent and siblings excluded, so it cannot copy itself), and the
picker's linear weights are tuned by coordinate search to minimize the median |log error| of the live comp-anchored rule.
Test: the leave-one-out backtest on REAL comps (real candidates only), trained weights vs the baseline. Activated only if it
wins on real deals. Export: model_store/structure_ranker.py (pure Python, no dependencies).

  cd lotwise/final/api && ../models/.venv/bin/python ../models/train_structure_ranker.py [--activate-if-better]"""
import argparse
import json
import math
import statistics
from datetime import date

from _common import MODEL_STORE, open_db

db = open_db()
from lotwise import calibrate_v2 as K  # noqa: E402
from lotwise.engines import devsite  # noqa: E402
from lotwise.engines import structure_ranker as SR  # noqa: E402


class Linear:
    kind, version = "trained", "linear"

    def __init__(self, w):
        self.w = w

    def score(self, subject, rows):
        return [sum(self.w.get(k, 0) * SR.features(subject, r)[k] for k in SR.FEATURES) for r in rows]


def synthetic_error(rows_by_s, mults, ranker) -> float:
    devsite.get_structure_ranker = lambda: ranker
    errs = []
    for s, rows in rows_by_s.items():
        m_res, level = mults[s]
        for r in rows:
            parent = (r["detail"] or {}).get("synthetic_parent_id")
            fam = [x["id"] for x in rows if (x["detail"] or {}).get("synthetic_parent_id") == parent] + \
                  [x["id"] for x in db.all("SELECT id FROM structure_comps WHERE source_ref = %s", (parent,))]
            near = devsite.structure_comps_near(K.subject_from_comp(r), s, str(r["deal_date"]), exclude_ids=fam,
                                                include_synthetic=True, exclude_bbls=[r["bbl"]])
            m = m_res.get(r["nta_code"], {}).get("multiple", level)
            pred = devsite.structure_per_unit(s, float(r["engine_base_ppbsf"]), m, near)["per_unit"]
            actual = float(r["comp_metric_value"]) / float(r["comp_metric_sf"])
            errs.append(abs(math.log(pred / actual)))
    return statistics.median(errs)


def real_backtest(ranker) -> dict:
    devsite.get_structure_ranker = lambda: ranker
    bt = K.backtest_structures(log=lambda *a: None)
    db.run("DELETE FROM calibration_batches WHERE id = (SELECT max(id) FROM calibration_batches WHERE kind = 'backtest') RETURNING id")
    return {s: v["median_abs_log_error"] for s, v in bt.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--activate-if-better", action="store_true")
    a = ap.parse_args()
    rows_by_s, mults = {}, {}
    for s in ("air_rights", "ground_lease"):
        rows_by_s[s] = db.all("""SELECT * FROM structure_comps WHERE structure = %s AND is_synthetic AND implied_multiple > 0
                                   AND coalesce(detail->>'base_quality', 'ok') = 'ok'""", (s,))
        real = db.all("""SELECT * FROM structure_comps WHERE structure = %s AND NOT is_synthetic AND verified AND fit_weight > 0
                           AND implied_multiple > 0""", (s,))
        mults[s] = K.structure_multiples_from(real, s)
    w = dict(SR.BASELINE)
    best = synthetic_error(rows_by_s, mults, Linear(w))
    print(f"synthetic train error, baseline weights: {best:.4f}", flush=True)
    for rnd in range(2):
        for k in SR.FEATURES:
            for step in (-0.5, -0.25, 0.25, 0.5):
                cand = dict(w)
                cand[k] = round(cand.get(k, 0) + step, 3)
                e = synthetic_error(rows_by_s, mults, Linear(cand))
                if e < best - 1e-4:
                    best, w = e, cand
        print(f"round {rnd + 1}: synthetic train error {best:.4f}", flush=True)
    base_real = real_backtest(SR.Baseline())
    trained_real = real_backtest(Linear(w))
    better = trained_real["air_rights"] <= base_real["air_rights"] and trained_real["ground_lease"] <= base_real["ground_lease"] \
        and trained_real != base_real
    metrics = {"synthetic_train_error": round(best, 4), "real_backtest_baseline": base_real, "real_backtest_trained": trained_real,
               "weights": w}
    print(json.dumps(metrics, indent=1))
    version = f"linear-synthetic-{date.today().isoformat()}"
    if a.activate_if_better and better:
        (MODEL_STORE / "structure_ranker.py").write_text(
            f'"""Structure comp picker {version}: linear weights tuned on synthetic comps (models/train_structure_ranker.py)."""\n'
            f"FEATURES = {json.dumps(SR.FEATURES)}\nWEIGHTS = {json.dumps([w.get(k, 0) for k in SR.FEATURES])}\n\n\n"
            "def apply_catboost_model(x):\n    return sum(a * b for a, b in zip(WEIGHTS, x))\n")
        db.run("""INSERT INTO model_registry (name, version, kind, active, metrics, notes, updated_at)
                  VALUES ('structure_ranker', %s, 'trained', true, %s, 'models/train_structure_ranker.py', now())
                  ON CONFLICT (name) DO UPDATE SET version = EXCLUDED.version, kind = 'trained', active = true,
                    metrics = EXCLUDED.metrics, notes = EXCLUDED.notes, updated_at = now() RETURNING name""", (version, db.J(metrics)))
        print("activated", version)
    else:
        db.run("""INSERT INTO model_registry (name, version, kind, active, metrics, notes, updated_at)
                  VALUES ('structure_ranker', 'baseline-structure-v1', 'baseline', true, %s, 'trained candidate did not beat baseline on real deals', now())
                  ON CONFLICT (name) DO UPDATE SET version = EXCLUDED.version, kind = 'baseline', metrics = EXCLUDED.metrics,
                    notes = EXCLUDED.notes, updated_at = now() RETURNING name""", (db.J(metrics),))
        print("kept baseline")


if __name__ == "__main__":
    main()
