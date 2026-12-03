"""Lotwise (final_simple): Flask backend. Serves one HTML page under /lotwise/, reads the Postgres database and values a
lot with the fitted model in model/ (lotwise_model.py + valuation_rules.py, from the model repo; see model/INTEGRATION.md)."""
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import date

import psycopg
from flask import Flask, jsonify, redirect, request, send_from_directory
from psycopg.rows import dict_row

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "model"))
import valuation_rules  # noqa: E402

DATABASE_URL = os.environ.get("LOTWISE_DATABASE_URL") or os.environ.get("DATABASE_URL") or "postgresql:///lotwise_simple"
BASE = "/lotwise"
# Valuation date. The database is a fixed snapshot (sales through September 2026, models fitted 2026-12-03), so every
# valuation is made as of the snapshot date: the 2-year comp window then always covers the data and the 10 examples always
# give the same results. Set LOTWISE_AS_OF to change it when the data is refreshed.
AS_OF = date.fromisoformat(os.environ.get("LOTWISE_AS_OF", "2026-12-03"))
HERE = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__, static_folder=None)


def query(sql, params=()):
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as cx:
        return cx.execute(sql, params).fetchall()


@app.get("/")
def root():
    return redirect(f"{BASE}/")


DIST = os.path.join(HERE, "frontend", "dist")   # the React app, built by `npm run build` in frontend/


@app.get(f"{BASE}/")
def index():
    return send_from_directory(DIST, "index.html")


@app.get(f"{BASE}/assets/<path:name>")
def assets(name):
    return send_from_directory(os.path.join(DIST, "assets"), name)


@app.get(f"{BASE}/api/health")
def health():
    """Up and able to read the database."""
    try:
        n = query("SELECT count(*) AS n FROM dev_site_sales WHERE usable_for_model")[0]["n"]
        return jsonify(ok=True, sales=n, as_of=str(AS_OF))
    except Exception:
        return jsonify(ok=False, error="database unavailable"), 503


@app.get(f"{BASE}/api/sample")
def sample():
    """A 3-row, 3-column sample of the development-site sales table."""
    rows = query("""SELECT sale_date, borough_name, round(price_per_bsf::numeric, 2) AS price_per_bsf FROM dev_site_sales
                    WHERE usable_for_model ORDER BY sale_date DESC, sale_id LIMIT 3""")
    return jsonify(table="dev_site_sales", columns=["sale_date", "borough_name", "price_per_bsf"],
                   rows=[{**r, "sale_date": str(r["sale_date"]), "price_per_bsf": float(r["price_per_bsf"])} for r in rows])


# ---------------------------------------------------------------- valuation (model/INTEGRATION.md, section 4 and 5)
LOT_SQL = """SELECT s.primary_bbl AS bbl, s.lat, s.lon, s.bsf, s.max_far, s.lotfront, s.zonedist1, s.nta_code, s.mih,
                    s.subway_dist_m, s.bldgarea, s.borough_name, f.ped_count, p.vec AS profile_vec, n.nta_name
             FROM dev_site_sales s LEFT JOIN comp_features f USING (sale_id) JOIN lot_profiles p ON p.bbl = s.primary_bbl
                  LEFT JOIN nta_2020 n ON n.nta_code = s.nta_code
             WHERE s.primary_bbl = %s AND s.lat IS NOT NULL AND s.bsf > 0 AND s.nta_code IS NOT NULL
             ORDER BY s.sale_date DESC LIMIT 1"""

SALES_SQL = """SELECT s.sale_id, s.sale_date, s.primary_bbl, s.lat, s.lon, s.price_per_bsf, s.bsf, s.max_far, s.lotfront,
                      s.nta_code, s.zoning_family, s.zonedist1, s.subway_dist_m, s.lots_in_sale, s.first_permit_date,
                      s.bldgclass_at_sale, s.cluster AS segment, f.ped_count
               FROM dev_site_sales s LEFT JOIN comp_features f USING (sale_id)
               WHERE s.usable_for_model AND NOT s.ppbsf_outlier AND s.lat IS NOT NULL AND s.borough_name = %s AND s.sale_date < %s"""

NTA_LEVELS_SQL = """SELECT nta_code, percentile_cont(0.5) WITHIN GROUP (ORDER BY price_per_bsf) AS med, count(*) AS n
                    FROM dev_site_sales WHERE usable_for_model AND NOT ppbsf_outlier AND sale_date < %s::date
                      AND sale_date >= %s::date - make_interval(months => 24) AND nta_code IS NOT NULL GROUP BY nta_code"""

STRUCTURE_DEALS_SQL = """SELECT structure, deal_date, bbl, lat, lon, lot_bsf, max_far, nta_code, zonedist1, subway_dist_m,
                                fit_weight, comp_metric_value, comp_metric_sf
                         FROM structure_comps WHERE lat IS NOT NULL AND implied_multiple IS NOT NULL AND fit_weight > 0
                           AND NOT is_synthetic AND verified"""

with open(os.path.join(HERE, "examples.json")) as f:
    EXAMPLES = json.load(f)


def money(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


@app.get(f"{BASE}/api/examples")
def examples():
    return jsonify(EXAMPLES)


@app.get(f"{BASE}/api/bbl")
def bbl_for_address():
    """Address -> BBL through NYC Planning's GeoSearch (free, no key)."""
    text = (request.args.get("address") or "").strip()
    if not text:
        return jsonify(error="Enter an address."), 400
    url = "https://geosearch.planninglabs.nyc/v2/search?size=1&text=" + urllib.parse.quote(text)
    try:
        feats = json.load(urllib.request.urlopen(url, timeout=15)).get("features") or []
    except Exception:
        return jsonify(error="The address lookup is not responding. Try the BBL instead."), 502
    if not feats:
        return jsonify(error="No match for that address in New York City."), 404
    p = feats[0]["properties"]
    return jsonify(bbl=(p.get("addendum") or {}).get("pad", {}).get("bbl"), label=p.get("label"))


@app.post(f"{BASE}/api/value")
def value():
    body = request.get_json(silent=True) or {}
    bbl = "".join(ch for ch in str(body.get("bbl") or "") if ch.isdigit())
    if len(bbl) != 10:
        return jsonify(error="A BBL has 10 digits: borough (1), block (5), lot (4)."), 400
    as_of = AS_OF
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as cx:
        lot = cx.execute(LOT_SQL, (bbl,)).fetchone()
        if not lot:
            return jsonify(error=f"BBL {bbl} is not in our data yet. We can value lots with a development-site sale on record."), 404
        lot = dict(lot, profile_vec=list(lot["profile_vec"]) if lot["profile_vec"] is not None else None)
        sales = [dict(r) for r in cx.execute(SALES_SQL, (lot["borough_name"], as_of)).fetchall()]
        levels = {r["nta_code"]: float(r["med"]) for r in cx.execute(NTA_LEVELS_SQL, (as_of, as_of)).fetchall() if r["n"] >= 3}
        deals = [dict(r) for r in cx.execute(STRUCTURE_DEALS_SQL).fetchall()]
    asking = {k: money((body.get("asking") or {}).get(k)) for k in ("fee", "ground_lease", "air_rights")}
    out = valuation_rules.value_lot(lot, sales, levels, deals, as_of, asking=asking, air_rights_sf=money(body.get("air_rights_sf")))
    return jsonify(bbl=bbl, as_of=str(as_of), borough=lot["borough_name"], neighborhood=lot["nta_name"],
                   zoning=lot["zonedist1"], buildable_sf=round(float(lot["bsf"])), result=out)


if __name__ == "__main__":
    app.run(port=int(os.environ.get("PORT", 5050)), debug=True)
