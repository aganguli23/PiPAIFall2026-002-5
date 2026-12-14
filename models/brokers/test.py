"""Who to recommend? Walk-forward test of ways to rank broker firms for a site (2026-12-14). Every announced development site sale is taken in date order: each method sees only the deals
announced before it and ranks the firms, and we look at where the firm that really brokered the sale lands.

  popular   most deals in the last 5 years, the same list for everyone
  nearest   the rule the app had: the firm of the single most similar deal, then the next firm
  graph     random walk with restart on the deal graph (site -> neighborhood, borough, price bracket, size bracket, named broker -> deals -> firms)
  votes     every past deal votes for its firm, the more so the closer, the more alike in price and the more recent it is (a kernel), plus a small prior for active firms
  votes+graph  both, mixed
The votes' few numbers are refitted every year on earlier deals only.

  cd lotwise/final/api && PYTHONPATH=. ../models/.venv/bin/python ../models/brokers/test.py"""
import itertools
import sys
from datetime import date

import numpy as np

from lotwise import db

db.pool.open()
R = db.all("""SELECT id, broker_firm f, named_brokers nb, sale_price::float8 p, buildable_sf::float8 b, announced d, lat, lon, borough, nta_code n, origin, source,
              coalesce((raw->>'firm_closed')::bool, false) closed FROM broker_deals WHERE usable AND announced IS NOT NULL AND lat IS NOT NULL AND sale_price > 0 ORDER BY announced, id""")
N = len(R)
day = np.array([(r["d"] - date(2000, 1, 1)).days for r in R]) / 365.25
firm = np.array([r["f"] for r in R])
closed = np.array([r["closed"] for r in R])
own = np.array([r["origin"] == "broker_page" for r in R])                 # read from the broker's own site, where we have all of its deals and not just the announced ones
lat, lon = np.array([r["lat"] for r in R]), np.array([r["lon"] for r in R])
lp = np.log([r["p"] for r in R])
KM = np.hypot((lat[:, None] - lat) * 111.2, (lon[:, None] - lon) * 84.3)
LP = np.abs(lp[:, None] - lp)
AGE = day[:, None] - day
HOOD = np.array([r["n"] or "" for r in R])
BORO = np.array([r["borough"] or "" for r in R])
SAME = (BORO[:, None] == BORO)
FIRMS = sorted(set(firm[~closed]))
FI = {f: k for k, f in enumerate(FIRMS)}
fi = np.array([FI.get(f, -1) for f in firm])


def before(i):                                                            # a deal announced the same week may be the same news: leave it out
    return np.where((day[:i] < day[i] - 7 / 365.25) & (fi[:i] >= 0))[0]


def total(w, past):
    return np.bincount(fi[past], w, minlength=len(FIRMS))


def popular(i, past, _):
    return total((AGE[i, past] < 5) + .01, past)


def nearest(i, past, _):
    s = -np.minimum(KM[i, past], 25) / 2.5 - .6 * LP[i, past] - .4 * AGE[i, past] + .6 * SAME[i, past]
    out = np.full(len(FIRMS), -1e9)
    np.maximum.at(out, fi[past], s)
    return out


def votes(i, past, t):
    km, lprice, yrs, prior, own_w, out_boro = t
    w = np.exp(-KM[i, past] / km - LP[i, past] / lprice - AGE[i, past] / yrs) * np.where(own[past], own_w, 1) * np.where(SAME[i, past], 1, out_boro)
    act = total(np.exp(-AGE[i, past] / yrs) * np.where(own[past], own_w, 1), past)
    return total(w, past) + prior * act


def graph(i, past, _, restart=.25, steps=12):
    feats = []
    for j in [*past, i]:
        x = {("h", HOOD[j]), ("b", BORO[j]), ("p", int(lp[j] / np.log(2))), ("p", int(lp[j] / np.log(2) + .5) + .5)}
        x |= {("c", round(lat[j] / .018), round(lon[j] / .024)), ("y", int(day[j] // 3))}
        feats.append(x)
    ids = {k: n for n, k in enumerate(set().union(*feats))}
    B = np.zeros((len(feats), len(ids)))
    for a, x in enumerate(feats):
        for k in x:
            B[a, ids[k]] = {"h": 3, "c": 3, "b": .7, "p": 1, "y": 1}[k[0]]
    B = np.hstack([B, np.vstack([np.eye(len(FIRMS))[fi[past]] * 1.5, np.zeros((1, len(FIRMS)))])])
    to, back = B / B.sum(1, keepdims=True), (B / np.maximum(B.sum(0), 1e-9)).T
    q = np.zeros(len(feats)); q[-1] = 1
    x = q.copy()
    for _ in range(steps):
        x = restart * q + (1 - restart) * (x @ to) @ back
    x[-1] = 0
    return total(x[:-1], past)


GRID = list(itertools.product((1, 2, 4, 8), (.7, 1.5, 4), (2, 4, 8), (.02, .1, .3), (.3, .6, 1), (.3, 1)))


def loss(i, t):
    past = before(i)
    s = votes(i, past, t)
    s = (s + 1e-6) / (s + 1e-6).sum()
    return -np.log(s[fi[i]] + 1e-3)


def scored(i):
    past = before(i)
    return fi[i] >= 0 and len(past) >= 25


def fit(upto):
    """the kernel that gave the true firm the best odds on deals before this date, every firm's deals counting with a cap so that one firm cannot set the rules"""
    ev = [i for i in range(N) if day[i] < upto and scored(i)]
    c = np.bincount(fi[ev], minlength=len(FIRMS))
    w = np.array([min(1, 12 / c[fi[i]]) for i in ev])
    L = np.array([[loss(i, t) for i in ev] for t in GRID]) @ w
    return GRID[int(np.argmin(L))]


def rank(s, f):
    return 1 + int((s > s[f]).sum()) + (0 if s[f] > -1e8 and s[f] > 0 or s[f] > -1e8 and s.min() < -1e8 else 99)


def main():
    test = [i for i in range(N) if scored(i) and day[i] >= 17]
    par, out = {}, {k: [] for k in ("popular", "nearest", "graph", "votes", "votes+graph")}
    top = {k: [] for k in out}
    for i in test:
        y = int(day[i])
        if y not in par:
            par[y] = fit(y)
            print(2000 + y, "kernel", par[y], flush=True)
        past = before(i)
        S = {"popular": popular(i, past, 0), "nearest": nearest(i, past, 0), "graph": graph(i, past, 0), "votes": votes(i, past, par[y])}
        S["votes+graph"] = S["votes"] / S["votes"].sum() + S["graph"] / S["graph"].sum()
        for k, s in S.items():
            out[k].append(rank(s, fi[i]))
            top[k].append(tuple(np.argsort(-s)[:3]))
    seen = np.array([fi[i] in fi[before(i)] for i in test])
    o = own[test]
    print(len(test), "test deals since 2017,", f"{1 - seen.mean():.0%} by a firm with no earlier deal on record (nobody can get those)")
    rng = np.random.default_rng(0)
    for name, m in (("all", np.ones(len(test), bool)), ("announced in the press", ~o), ("since 2023", day[test] >= 23)):
        print(f"\n{name}: {m.sum()} deals\n{'':14}first  top 3  top 5  1/rank   p vs nearest (top 3)   different top 3 lists   firms shown")
        base = np.array(out["nearest"])[m] <= 3
        for k, v in out.items():
            v = np.array(v)[m]
            d = (v <= 3).astype(float) - base
            b = np.array([d[rng.integers(0, len(d), len(d))].mean() for _ in range(4000)])
            p = min(1, 2 * min((b <= 0).mean(), (b >= 0).mean()))
            T = [t for t, x in zip(top[k], m) if x]
            print(f"{k:14}{np.mean(v == 1):5.0%}  {np.mean(v <= 3):5.0%}  {np.mean(v <= 5):5.0%}  {np.mean(1 / v):5.2f}    {p:6.3f}   {len({frozenset(t) for t in T}):20} {len(set().union(*T)):16}")
    print("\nkernel for today:", fit(99))


if __name__ == "__main__":
    main()
