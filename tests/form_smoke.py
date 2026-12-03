"""Form-flow smoke test (core service): guest session -> form -> lot lookup -> submit -> fee, ground lease and air rights.

Runs against the app in-process (FastAPI TestClient) on the local database. Values one Manhattan and one Brooklyn site
with all three structures and one Queens site (fee only: ground lease and air rights cover Manhattan and Brooklyn).

  cd lotwise/final_simple/api && LOTWISE_DATABASE_URL=postgresql:///lotwise_simple .venv/bin/python ../tests/form_smoke.py
"""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))

from lotwise.config import BASE_PATH  # noqa: E402
from lotwise.main import app  # noqa: E402

SITES = [("Manhattan", "237 East 55th Street, Manhattan", {"fee", "ground_lease", "air_rights"}),
         ("Brooklyn", "358 Flatbush Avenue, Brooklyn", {"fee", "ground_lease", "air_rights"}),
         ("Queens", "41-21 24th Street, Queens", {"fee"})]
FORM = {"current_use": "vacant_land", "is_vacant": True, "dob_plans": "__skip__", "air_rights_transfer": "__skip__",
        "environmental_issues": "__skip__", "encumbrances": "__skip__", "price_expectation": "__skip__",
        "target_sale_date": "__skip__", "prior_offers": "__skip__", "additional_lots": "__skip__",
        "valuation_use_cases": ["multifamily"], "sale_structures": ["fee", "ground_lease", "air_rights"], "air_rights_sf": "__skip__"}


def main():
    fails = 0
    with TestClient(app, base_url="https://testserver") as c:   # the session cookie is scoped to BASE_PATH (and HTTPS)
        me = c.get(f"{BASE_PATH}/api/auth/me").json()
        assert me.get("guest") and not me["features"]["ai_chat"], me
        assert c.get(f"{BASE_PATH}/api/voice/status").status_code == 404, "voice should be gone"
        schema = {f["key"] for f in c.get(f"{BASE_PATH}/api/intake/schema").json()["fields"]}
        assert "valuation_type" not in schema and "cap_rate" not in schema, "income fields should be gone"
        for boro, addr, want in SITES:
            s = c.post(f"{BASE_PATH}/api/intake/sessions", json={"mode": "form"}).json()
            s = c.put(f"{BASE_PATH}/api/intake/sessions/{s['id']}/fields", json={"fields": {**FORM, "address": addr}}).json()
            assert not s["missing"], s["missing"]
            s = c.post(f"{BASE_PATH}/api/intake/sessions/{s['id']}/resolve").json()
            assert s["subject"]["ok"], s["subject"]
            r = c.post(f"{BASE_PATH}/api/intake/sessions/{s['id']}/submit", json={"tc_accepted": True})
            assert r.status_code == 200, r.text
            got = {}
            for vid in r.json()["valuation_ids"]:
                v = c.get(f"{BASE_PATH}/api/valuations/{vid}").json()
                got[v.get("structure")] = v
            ok = set(got) == want and all(float(v["value"] or 0) > 0 for v in got.values())
            fails += not ok
            print(f"{'PASS' if ok else 'FAIL'} {boro}: {addr} -> " + ", ".join(
                f"{k} ${float(v['value']):,.0f}{'/yr' if k == 'ground_lease' else ''}" for k, v in got.items()))
    print("all passed" if not fails else f"{fails} failed")
    raise SystemExit(1 if fails else 0)


if __name__ == "__main__":
    main()
