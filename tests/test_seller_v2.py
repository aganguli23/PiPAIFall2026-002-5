"""v2 seller endpoints: v1's /api/value contract, the one-step valuation and the quarterly history.

  cd lotwise/final/api && .venv/bin/python -m pytest -q ../tests/test_seller_v2.py      (needs the local lotwise DB)"""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from lotwise.main import app
from lotwise.routes_seller import quarter_ends, verdict

# the keys v1 (final_simple, commit 1412a96) returns from POST /lotwise/api/value; v2 must keep every one of them
V1_TOP = {"bbl", "as_of", "borough", "neighborhood", "zoning", "buildable_sf", "result"}
V1_FEE = {"ok", "land_ppbsf", "bsf", "value", "low", "high", "comps", "window_years", "verdict"}
V1_STRUCT = {"ok", "multiple", "per_unit", "quantity_sf", "value", "low", "high", "nearby_deals", "deals_share", "verdict", "message"}
V1_COMP = {"sale_id", "bbl", "sale_date", "price_per_bsf", "bsf", "distance_km", "nta_code", "weight"}


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:          # one client: the app's DB pool opens once per process
        yield client


def test_verdict_band():
    assert verdict(100, 116)["label"] == "Above market"
    assert verdict(100, 115)["label"] == "In line with market"
    assert verdict(100, 84)["label"] == "Below market"
    assert verdict(100, None) is None


def test_quarter_ends():
    q = quarter_ends(date(2026, 12, 10), date(2018, 2, 23))
    assert q[0] == ("Q1 2018", date(2018, 3, 31))
    assert q[-1] == ("Q4 2026", date(2026, 12, 10))
    assert len(q) == 36


def test_structure_limits(c):
    from lotwise.engines import devsite, params
    assert params.limit_share(3.0, "air_rights") == params.limit_share(0.9, "air_rights") == 0.75       # hard cap
    assert abs(params.limit_share(0.5, "air_rights") - 0.5) < 1e-9                                      # the default is untouched
    assert 0.23 <= params.limit_share(0.0001, "ground_lease") < params.limit_share(5.0, "ground_lease") == 1.0      # never worth more than the land
    deal = [{"comp_metric_value": 900.0, "comp_metric_sf": 1.0, "fit_weight": 1.0}]                     # one deal at 3x the land value
    assert devsite.structure_per_unit("air_rights", 300.0, 0.6, deal)["per_unit"] <= 0.75 * 300 + 1e-6


def test_land_value_is_the_weighted_average_of_adjusted_comps(c):
    import math
    from lotwise import db
    from lotwise import property_lookup as PL
    from lotwise.engines import devsite, land
    s = PL.resolve_subject(None, bbl="1006990014")
    o = devsite.fee_ppbsf(s, exclude_bbl=s["bbl"])
    assert 4 <= len(o["chosen"]) <= 8
    assert abs(math.log(o["fee_ppbsf"]) - sum(k["weight"] * math.log(k["normalized_ppbsf"]) for k in o["chosen"])) < 1e-6      # comps only
    assert min(k["normalized_ppbsf"] for k in o["chosen"]) <= o["fee_ppbsf"] <= max(k["normalized_ppbsf"] for k in o["chosen"])
    copies = land.model()["models"]
    assert [m["window"] for m in copies] == [3.5, 10.5]
    assert all(k["factors"]["dist_km"] <= 5 and k["factors"]["years_before"] <= 5 for k in o["chosen"])  # the only fixed limits
    assert all(w >= 0 for m in copies for a in m["weights"] for w in a) and all(0 < x < 1 for m in copies for x in m["share"])           # a bigger gap never helps, comps move part of the way
    rows = land.pool(s, date.today(), s["bbl"])
    land.score(s, land.site(s, date.today()), rows, date.today())
    top = land.choose(rows)
    assert 4 <= len(top) <= 8 and all(0 <= k["evidence"] <= 100 for k in top)
    plain, odd = dict(o["chosen"][0]), dict(o["chosen"][0])
    plain["price_per_bsf"], odd["price_per_bsf"] = math.exp(plain["l_fund"]), math.exp(plain["l_fund"] + 1.5)
    for k in (plain, odd):
        k["added_by_user"] = True
    for m in copies:
        plain[m["fund"]] = odd[m["fund"]] = plain["l_fund"]
    land.score(s, land.site(s, date.today()), [plain, odd], date.today())
    assert plain["score"] > odd["score"] and plain["evidence"] > odd["evidence"]                                                 # an oddly priced sale is weaker evidence
    assert 0.15 <= o["half_width"] <= 0.9
    assert all(k["bldgclass_at_sale"][:1] not in ("A", "B") for k in o["chosen"])                        # no 1 or 2 family homes
    assert o["chosen"][0]["score"] >= o["chosen"][-1]["score"] and abs(sum(k["weight"] for k in o["chosen"]) - 1) < 1e-6
    assert db.one("SELECT count(*) n FROM dev_site_sales WHERE usable_for_model AND bldgclass_at_sale ~ '^[AB]'")["n"] == 0
    old = {k: v for k, v in s.items() if k not in ("facts", "pluto")}                                    # a subject saved before facts existed
    assert abs(devsite.fee_ppbsf(old, exclude_bbl=s["bbl"])["fee_ppbsf"] / o["fee_ppbsf"] - 1) < 0.02
    past = devsite.fee_ppbsf(s, as_of="2020-06-30", exclude_bbl=s["bbl"])
    assert all(str(k["sale_date"]) < "2020-06-30" and str(k["first_permit_date"]) < "2020-06-30" for k in past["chosen"])


def test_value_keeps_v1_contract(c):
    r = c.post("/lotwise/api/value", json={"bbl": "1008400081", "asking": {"fee": 19300000}})
    assert r.status_code == 200
    d = r.json()
    assert V1_TOP <= set(d)
    assert V1_FEE <= set(d["result"]["fee"])
    assert all(V1_COMP <= set(x) for x in d["result"]["fee"]["comps"])
    gl, fee = d["result"]["ground_lease"], d["result"]["fee"]
    assert 0.3 < gl["value"] / fee["value"] <= 1.0 and 0 < gl["first_year_rent"] < 0.06 * gl["value"]      # a total, with a rent only as an example
    for k in ("ground_lease", "air_rights"):
        assert V1_STRUCT <= set(d["result"][k])
    assert d["result"]["fee"]["verdict"]["label"] in ("Above market", "In line with market", "Below market")
    assert c.post("/lotwise/api/value", json={"bbl": "123"}).status_code == 400


def test_quick_and_history(c):
    c.get("/lotwise/api/auth/me")                         # guest seller session
    q = c.post("/lotwise/api/valuations/quick", json={"bbl": "3005550005", "asking": {"fee": 12000000}})
    assert q.status_code == 200 and len(q.json()["valuation_ids"]) == 3
    h = c.get(f"/lotwise/api/valuations/{q.json()['valuation_ids'][0]}/history").json()
    assert h["rows"][0]["quarter"] == "Q1 2014" and h["rows"][0]["fee"]["value"] > 0 and "ground_lease" not in h["rows"][0]
    assert next(r for r in h["rows"] if "ground_lease" in r)["quarter"] == "Q1 2018" and h["rows"][-1]["fee"]["value"] == next(v["value"] for v in [c.get(f"/lotwise/api/valuations/{q.json()['valuation_ids'][0]}").json()])


def test_professionals(c):
    c.get("/lotwise/api/auth/me")
    q = c.post("/lotwise/api/valuations/quick", json={"bbl": "3005550005"})
    p = c.get(f"/lotwise/api/valuations/{q.json()['valuation_ids'][0]}/professionals").json()
    assert len(p["brokers"]) == 3 and all(b["broker_firm"] and b["source_url"].startswith("http") for b in p["brokers"])
    assert len(p["appraisers"]) == 3 and len(p["environmental"]) == 3
    assert p["env_signals"]


def test_brokers_merit_first_then_paid_slots(c):
    from lotwise import routes_seller as RS
    from lotwise.engines import brokers as BR
    lots = [RS.subject_for(None, b) for b in ("1006990014", "3005550005", "2023160001", "4004300001", "3032590001")]
    lists = []
    for s in lots:
        top, offers = RS.broker_cards(s, 10e6)
        assert len(top) == 3 and len({b["broker_firm"] for b in top}) == 3 and not offers and not any(b["sponsored"] for b in top)     # no real bids yet: merit only
        assert all(b["why"] and b["source_url"].startswith("http") for b in top)
        lists.append(tuple(b["broker_firm"] for b in top))
    assert len(set(lists)) >= 4                                                                          # the list follows the site
    order = [{"firm": f"f{n}"} for n in range(1, 16)]
    bid = lambda f, g, b, **k: {"firm": f, "grp": g, "bid": b, **k}  # noqa: E731
    go = lambda *o, seed="x": [(f["firm"], f["paid"]) for f in BR.place(order, list(o), seed)[0]]  # noqa: E731
    assert go() == [("f1", None), ("f2", None), ("f3", None)]
    assert go(bid("f9", 1, 400)) == [("f1", None), ("f2", None), ("f9", "spot")]                      # the only firm in the draw always wins it, merit keeps the order
    assert go(bid("f12", 1, 9000), bid("f7", 1, 300)) == [("f1", None), ("f2", None), ("f7", "spot")]    # outside the first ten money does not help
    assert go(bid("f3", 2, 600), bid("f8", 2, 9000)) == [("f3", "top"), ("f1", None), ("f2", None)]      # the top spot is only for the three shown
    assert go(bid("f9", 1, 400), bid("f9", 2, 700)) == [("f9", "top"), ("f1", None), ("f2", None)]       # both groups
    assert go(bid("f7", 1, 100)) == [("f1", None), ("f2", None), ("f3", None)]                           # below the lowest bid
    two = (bid("f7", 1, 300), bid("f9", 1, 600))
    assert go(*two, seed="lot:2026-12") == go(*two, seed="lot:2026-12")                                  # the same lot and month always draw the same way
    wins = sum(("f9", "spot") in go(*two, seed=str(k)) for k in range(3000)) / 3000
    assert 0.62 < wins < 0.72                                                                            # a lottery: the bigger bid wins about 600 / 900 of the time, never always
    bids_ = BR.place(order, list(two), "x")[1]
    assert [b["chance"] for b in bids_] == [0.6667, 0.3333]


def test_demo_bids_only_on_request(c):
    c.get("/lotwise/api/auth/me")
    ids = c.post("/lotwise/api/valuations/quick", json={"bbl": "1006990014"}).json()["valuation_ids"]
    real, demo = (c.get(f"/lotwise/api/valuations/{ids[0]}/professionals{q}").json() for q in ("", "?demo=true"))
    assert real["auction"] is None and not any(b["sponsored"] for b in real["brokers"])
    assert len(demo["auction"]["bids"]) == 6 and all("chance" in b for b in demo["auction"]["bids"])
    for g in (1, 2):                                                                                     # the chances in each draw add up to 1
        ch = [b["chance"] for b in demo["auction"]["bids"] if b["group"] == g and b["chance"] > 0]
        assert not ch or abs(sum(ch) - 1) < 0.001


def test_other_firms_vary_by_lot_and_stay_put(c):
    from lotwise.routes_seller import _rank_firms
    for kind, needs, least in (("appraiser", ["ground_lease", "development_site", "land", "certified_general"], 15), ("environmental", ["phase_1", "phase_2", "remediation", "oer_vendor"], 40)):
        seen = [tuple(f["firm"] for f in _rank_firms(kind, needs, {"bbl": f"30{k:08d}"})) for k in range(40)]
        assert seen[0] == tuple(f["firm"] for f in _rank_firms(kind, needs, {"bbl": "3000000000"}))
        assert len({f for t in seen for f in t}) >= least and len(set(seen)) > 10
        assert all(len(f["matches"]) >= len(needs) / 2 and (f["website"] or f["phone"]) for f in _rank_firms(kind, needs, {"bbl": "3000000007"}))
