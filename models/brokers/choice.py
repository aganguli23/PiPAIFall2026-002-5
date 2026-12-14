"""Second round: a small learned choice model on top of the votes, and lists that do not always name the same big firms (2026-12-14). Same walk-forward test as test.py.

  choice    which of the firms gets the deal, a conditional logit on 6 facts about each firm for this site: votes, its single most similar deal, deals within 2 miles, share of its deals in this
            borough, how its usual price compares with this one, and how active it is. Refitted every year on earlier deals, shrunk towards zero
  +local    the first two firms by score, the third is the local specialist: the best scoring firm that does clearly more of its deals around here than elsewhere"""
import numpy as np
from scipy.optimize import minimize

import test as T

K = (8, .7, 4, .02, 1, 1)
NAMES = ("votes", "closest deal", "deals within 2 mi", "share in borough", "price fit", "active")


def facts(i, past, t=K):
    v = T.votes(i, past, t)
    own = np.where(T.own[past], .6, 1)
    n = T.total(own, past)
    best = np.full(len(T.FIRMS), -6.)
    np.maximum.at(best, T.fi[past], np.maximum(-T.KM[i, past] / 5 - T.LP[i, past] - T.AGE[i, past] / 6, -6))
    near = T.total((T.KM[i, past] < 3.2) * own, past)
    boro = (T.total(T.SAME[i, past] * own, past) + 1) / (n + 3)
    mean = T.total(T.lp[past], past) / np.maximum(T.total(np.ones(len(past)), past), 1)
    act = T.total((T.AGE[i, past] < 3) * own, past)
    return np.c_[np.log(v + .05), best, np.log1p(near), boro, -np.abs(T.lp[i] - mean), np.log1p(act)], n > 0


def train(upto, ridge=3.):
    ev = [i for i in range(T.N) if T.day[i] < upto and T.scored(i)]
    D = []
    c = np.bincount(T.fi[ev], minlength=len(T.FIRMS))
    for i in ev:
        X, m = facts(i, T.before(i))
        if m[T.fi[i]]:
            D.append((X[m], int(np.where(np.where(m)[0] == T.fi[i])[0][0]), min(1, 12 / c[T.fi[i]])))
    A = np.vstack([d[0] for d in D]); mu, sd = A.mean(0), A.std(0) + 1e-9
    D = [((X - mu) / sd, y, w) for X, y, w in D]

    def f(b):
        L, G = ridge * b @ b / 2, ridge * b
        for X, y, w in D:
            u = X @ b; u -= u.max(); p = np.exp(u); p /= p.sum()
            L -= w * np.log(p[y]); G = G - w * (X[y] - p @ X)
        return L, G
    b = minimize(f, np.zeros(len(mu)), jac=True, method="L-BFGS-B", bounds=[(0, None)] * len(mu)).x              # more of any of these can only help a firm
    return mu, sd, b


def score(i, past, M):
    X, m = facts(i, past)
    return np.where(m, (X - M[0]) / M[1] @ M[2], -99.)


def with_local(s, i, past):
    """first two by score, then the best firm whose deals lean to this area"""
    near = T.KM[i, past] < 5
    n, here = T.total(np.ones(len(past)), past), T.total(near * 1., past)
    lean = (here + .5 * near.mean()) / (n + .5) / max(near.mean(), .02)
    o = list(np.argsort(-s)); L = o[:2]
    rest = [f for f in o[2:12] if here[f] >= 1 and lean[f] >= 1.5]
    return L + (rest[:1] or [o[2]])


def main():
    test = [i for i in range(T.N) if T.scored(i) and T.day[i] >= 17]
    par, res = {}, {}
    add = lambda k, i, L: res.setdefault(k, []).append((T.fi[i] == L[0], T.fi[i] in L[:3], tuple(L[:3])))  # noqa: E731
    for i in test:
        y = int(T.day[i]); past = T.before(i)
        if y not in par:
            par[y] = (T.fit(y), train(y))
        v, c, n = T.votes(i, past, par[y][0]), score(i, past, par[y][1]), T.nearest(i, past, 0)
        add("nearest (app now)", i, np.argsort(-n)); add("votes", i, np.argsort(-v)); add("choice", i, np.argsort(-c))
        add("votes +local", i, with_local(v, i, past)); add("choice +local", i, with_local(c, i, past))
        z = lambda s: np.argsort(np.argsort(-s))  # noqa: E731
        add("choice & nearest", i, np.argsort(z(c) + z(n) + 1e-3 * z(c)))
    rng = np.random.default_rng(0); press = ~T.own[test]
    for name, m in (("all", press | True), ("announced in the press", press), ("press, not Ariel/IPRG/Cushman", press & ~np.isin(T.firm[test], ["Ariel Property Advisors", "Investment Property Realty Group", "Cushman & Wakefield"]))):
        print(f"\n{name}: {m.sum()}\n{'':20}first  top 3   p first  p top 3   firms shown   most shown firm is in")
        B = np.array([r[:2] for r in res["nearest (app now)"]], float)[m]
        for k, r in res.items():
            A = np.array([x[:2] for x in r], float)[m]; D = A - B; I = rng.integers(0, len(D), (4000, len(D))); b = D[I].mean(1); p = np.minimum(1, 2 * np.minimum((b <= 0).mean(0), (b >= 0).mean(0)))
            L = [x[2] for x, q in zip(r, m) if q]; cnt = np.bincount(np.concatenate(L), minlength=len(T.FIRMS))
            print(f"{k:20}{A[:, 0].mean():5.0%}  {A[:, 1].mean():5.0%}  {p[0]:7.3f}  {p[1]:7.3f}  {(cnt > 0).sum():10}   {cnt.max() / len(L):14.0%}")
    M = train(99); print("\nweights today:", dict(zip(NAMES, np.round(M[2], 2))))


if __name__ == "__main__":
    main()
