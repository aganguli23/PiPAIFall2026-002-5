"""Install the broker ranking (choice.py) for the app: model_store/broker_model.json, its test result in model_registry, and a check that the app's own code gives the same order.

  cd lotwise/final/api && PYTHONPATH=. ../models/.venv/bin/python ../models/brokers/ship.py"""
import json
from datetime import date
from pathlib import Path

import numpy as np

import choice as C
import test as T
from lotwise import db
from lotwise.engines import brokers as B

W = json.loads(Path(__file__).with_name("websites.json").read_text())
z = lambda s: np.argsort(np.argsort(-s))  # noqa: E731


def order(i, past, M):
    c, n = C.score(i, past, M), T.nearest(i, past, 0)
    o = np.argsort(z(c) + z(n) + 1e-3 * z(c) + 1e4 * (T.total(np.ones(len(past)), past) < 2))             # two deals on record before a firm can be in the first three
    return [T.FIRMS[f] for f in o if n[f] > -1e8]


M = C.train(99)
B.STORE.write_text(json.dumps({"version": f"choice-{date.today()}", "kernel": C.K, "own_weight": .6, "facts": C.NAMES, "mean": M[0].tolist(), "sd": M[1].tolist(), "weights": M[2].tolist(), "websites": W}, indent=1))
hit, base, press, par, shown = [], [], [], {}, {}
for i in [i for i in range(T.N) if T.scored(i) and T.day[i] >= 17]:
    y, past = int(T.day[i]), T.before(i)
    par.setdefault(y, None) or par.update({y: C.train(y)})
    o = order(i, past, par[y])[:3]
    hit.append(T.firm[i] in o); base.append(T.firm[i] in [T.FIRMS[f] for f in np.argsort(-T.nearest(i, past, 0))[:3]]); press.append(not T.own[i])
    for f in o: shown[f] = shown.get(f, 0) + 1
hit, base, press = map(np.array, (hit, base, press))
met = {"test": "walk-forward, announced sales since 2017, refitted every year on earlier deals", "deals": len(hit), "true_broker_in_top_3_pct": round(100 * hit.mean(), 1), "old_rule_pct": round(100 * base.mean(), 1),
       "press_deals": int(press.sum()), "press_top_3_pct": round(100 * hit[press].mean(), 1), "press_old_rule_pct": round(100 * base[press].mean(), 1), "firms_shown": len(shown)}
db.run("""INSERT INTO model_registry (name, version, kind, metrics, notes) VALUES ('broker_ranker', %s, 'trained', %s, 'models/brokers/ship.py') ON CONFLICT (name) DO UPDATE SET version = excluded.version, kind = excluded.kind,
          metrics = excluded.metrics, notes = excluded.notes, updated_at = now() RETURNING name""", (f"choice-{date.today()}", db.J(met)))
print(met); print("most shown:", sorted(shown.items(), key=lambda t: -t[1])[:6])
B.model.cache_clear(); bad = n = 0                                            # the app's code against the test's on the same past deals
for i in range(T.N - 60, T.N):
    past = T.before(i); r = T.R[i]; ids = {T.R[j]["id"] for j in past}
    rows = [{**x, "age": (r["d"] - x["announced"]).days / 365.25} for x in db.all("SELECT * FROM broker_deals WHERE id = ANY(%s)", (list(ids),))]
    n += 1; bad += [f["firm"] for f in B.rank(r["lat"], r["lon"], r["borough"], r["p"], rows)][:3] != order(i, past, M)[:3]
print(f"app against test code: {n - bad} of {n} lists the same")
