"""Lotwise (final_simple): Flask backend. Serves one HTML page under /lotwise/ and reads the Postgres database."""
import os

import psycopg
from flask import Flask, jsonify, redirect, send_from_directory
from psycopg.rows import dict_row

DATABASE_URL = os.environ.get("LOTWISE_DATABASE_URL") or os.environ.get("DATABASE_URL") or "postgresql:///lotwise_simple"
BASE = "/lotwise"
HERE = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__, static_folder=None)


def query(sql, params=()):
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as cx:
        return cx.execute(sql, params).fetchall()


@app.get("/")
def root():
    return redirect(f"{BASE}/")


@app.get(f"{BASE}/")
def index():
    return send_from_directory(os.path.join(HERE, "static"), "index.html")


@app.get(f"{BASE}/api/health")
def health():
    return jsonify(ok=True)


@app.get(f"{BASE}/api/sample")
def sample():
    """A 3-row, 3-column sample of the development-site sales table."""
    rows = query("""SELECT sale_date, borough_name, round(price_per_bsf::numeric, 2) AS price_per_bsf FROM dev_site_sales
                    WHERE usable_for_model ORDER BY sale_date DESC, sale_id LIMIT 3""")
    return jsonify(table="dev_site_sales", columns=["sale_date", "borough_name", "price_per_bsf"],
                   rows=[{**r, "sale_date": str(r["sale_date"]), "price_per_bsf": float(r["price_per_bsf"])} for r in rows])


if __name__ == "__main__":
    app.run(port=int(os.environ.get("PORT", 5050)), debug=True)
