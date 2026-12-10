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
    q = quarter_ends(date(2026, 12, 10))
    assert q[0] == ("Q1 2019", date(2019, 3, 31))
    assert q[-1] == ("Q4 2026", date(2026, 12, 10))
    assert len(q) == 32


def test_value_keeps_v1_contract(c):
    r = c.post("/lotwise/api/value", json={"bbl": "1008400081", "asking": {"fee": 19300000}})
    assert r.status_code == 200
    d = r.json()
    assert V1_TOP <= set(d)
    assert V1_FEE <= set(d["result"]["fee"])
    assert all(V1_COMP <= set(x) for x in d["result"]["fee"]["comps"])
    for k in ("ground_lease", "air_rights"):
        assert V1_STRUCT <= set(d["result"][k])
    assert d["result"]["fee"]["verdict"]["label"] in ("Above market", "In line with market", "Below market")
    assert c.post("/lotwise/api/value", json={"bbl": "123"}).status_code == 400


def test_quick_and_history(c):
    c.get("/lotwise/api/auth/me")                         # guest seller session
    q = c.post("/lotwise/api/valuations/quick", json={"bbl": "3005550005", "asking": {"fee": 12000000}})
    assert q.status_code == 200 and len(q.json()["valuation_ids"]) == 3
    h = c.get(f"/lotwise/api/valuations/{q.json()['valuation_ids'][0]}/history").json()
    assert h["rows"][0]["quarter"] == "Q1 2019" and h["rows"][0]["fee"]["value"] > 0


def test_professionals(c):
    c.get("/lotwise/api/auth/me")
    q = c.post("/lotwise/api/valuations/quick", json={"bbl": "3005550005"})
    p = c.get(f"/lotwise/api/valuations/{q.json()['valuation_ids'][0]}/professionals").json()
    assert len(p["brokers"]) == 3 and all(b["broker_firm"] and b["source_url"].startswith("http") for b in p["brokers"])
    assert len(p["appraisers"]) == 3 and len(p["environmental"]) == 3
    assert p["env_signals"]
