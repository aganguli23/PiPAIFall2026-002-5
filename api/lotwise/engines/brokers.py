"""Which broker firms to recommend for a site (2026-12-14). The candidates are the firms behind the announced development site sales in broker_deals, and the order is earned: it is the average of
two rankings, the mix that put the firm that really made the sale in its first three most often in a walk-forward test (models/brokers/choice.py, numbers in model_registry.broker_ranker).

  learned    a conditional logit on six facts about each firm for this site: how strongly its past deals vote for it (closer, alike in price, recent), its closest match, its deals within 2 miles,
             the share of its deals in this borough, how its usual price compares, and how active it has been in the last 3 years
  nearest    the firm of the single most similar past deal first

A firm needs two site sales on record to be in the first three (same accuracy in the test, better evidence for the seller).

Nobody can buy a place in this order. A paying partner (broker_partners) that also earns a place in the first EIGHT gets its own card, marked as sponsored, after the three earned ones."""
import json
import math
from datetime import date
from functools import lru_cache
from pathlib import Path

from .. import db

STORE = Path(__file__).resolve().parents[1] / "model_store" / "broker_model.json"
EIGHT = 8


@lru_cache(maxsize=1)
def model() -> dict:
    return json.loads(STORE.read_text())


@lru_cache(maxsize=1)
def phones() -> dict[str, str]:
    """Each firm's public office line, for the Call button (model_store/broker_phones.json, {firm: "(212) 555-0100"}).
    A firm without one gets a Contact button to its website instead."""
    p = STORE.with_name("broker_phones.json")
    return json.loads(p.read_text()) if p.exists() else {}


def deals(today: date, bbl: str | None) -> list[dict]:
    """Deals of firms still in business. The site's own past sale is left out."""
    rows = db.all("""SELECT * FROM broker_deals WHERE usable AND lat IS NOT NULL AND sale_price > 0 AND broker_firm IS NOT NULL AND bbl IS DISTINCT FROM %s
                     AND NOT coalesce((raw->>'firm_closed')::bool, false) AND (announced IS NULL OR announced <= %s)""", (bbl, today))
    for r in rows:
        r["age"] = (today - r["announced"]).days / 365.25 if r["announced"] else 5.0
    return rows


def rank(lat: float, lon: float, borough: str | None, price: float | None, rows: list[dict]) -> list[dict]:
    """Every firm, best first: [{firm, deal (its most similar one), near (deals within 3 miles), in_boro, total, recent}]. price is what the whole site is worth, when known."""
    m = model()
    (km0, lp0, yrs0, prior, own_w, out_boro), by = m["kernel"], {}
    lp = math.log(price) if price else None
    for r in rows:
        km = math.hypot((r["lat"] - lat) * 111.2, (r["lon"] - lon) * 84.3)
        x = math.log(float(r["sale_price"]))
        gap = abs(x - lp) if lp is not None else 1.0
        same, own = r["borough"] == borough, r["origin"] == "broker_page"
        w = own_w if own else 1.0
        c = m["own_weight"] if own else 1.0                                # a firm's own site lists all of its deals, the press only some
        f = by.setdefault(r["broker_firm"], {"votes": 0.0, "best": -6.0, "near2": 0.0, "boro": 0.0, "n": 0.0, "all": 0, "lp": 0.0, "act": 0.0, "nearest": -1e9, "near": 0, "in_boro": 0, "recent": 0})
        f["votes"] += math.exp(-km / km0 - gap / lp0 - r["age"] / yrs0) * w * (1 if same else out_boro) + prior * math.exp(-r["age"] / yrs0) * w
        f["best"] = max(f["best"], -km / 5 - gap - r["age"] / 6)
        f["near2"] += c * (km < 3.2)
        f["boro"] += c * same
        f["n"] += c
        f["all"] += 1
        f["lp"] += x
        f["act"] += c * (r["age"] < 3)
        f["near"] += km <= 4.83
        f["in_boro"] += same
        f["recent"] += r["age"] < 3
        s = -min(km, 25) / 2.5 - .6 * gap - .4 * r["age"] + .6 * same
        if s > f["nearest"]:
            f.update(nearest=s, deal=r, km=km)
    out = []
    for name, f in by.items():
        v = [math.log(f["votes"] + .05), f["best"], math.log1p(f["near2"]), (f["boro"] + 1) / (f["n"] + 3), -abs((lp if lp is not None else f["lp"] / f["all"]) - f["lp"] / f["all"]), math.log1p(f["act"])]
        out.append({"firm": name, "deal": f["deal"], "km": f["km"], "near": f["near"], "in_boro": f["in_boro"], "total": f["all"], "recent": f["recent"], "nearest": f["nearest"],
                    "learned": sum((a - mu) / sd * b for a, mu, sd, b in zip(v, m["mean"], m["sd"], m["weights"]))})
    for key in ("learned", "nearest"):
        for k, f in enumerate(sorted(out, key=lambda f: -f[key])):
            f["r_" + key] = k
    return sorted(out, key=lambda f: 1e4 * (f["total"] < 2) + f["r_learned"] + f["r_nearest"] + 1e-3 * f["r_learned"])


def partners() -> dict[str, dict]:
    return {r["firm"]: r for r in db.all("SELECT * FROM broker_partners WHERE active AND (until IS NULL OR until >= current_date)")}


def pick(order: list[dict], k: int = 3) -> tuple[list[dict], dict | None]:
    """(the first k by merit, a sponsored firm or None). A partner already among the first k needs no second card."""
    paid = partners()
    for f in order[:EIGHT]:
        f["partner"] = f["firm"] in paid
    return order[:k], next((f for f in order[k:EIGHT] if f["partner"]), None)
