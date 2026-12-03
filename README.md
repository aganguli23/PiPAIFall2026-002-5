# Lotwise (final_simple)

NYC development-site valuation app. Python/Flask backend, one HTML/JavaScript page, Postgres on Railway.

Live: https://pipaifall2026-002-5-production.up.railway.app/lotwise/

The data and models live in a separate repo: https://github.com/aganguli23/lotwise-data-models

## Run locally

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
LOTWISE_DATABASE_URL=postgresql:///lotwise_simple .venv/bin/python app.py   # http://localhost:5050/lotwise/
```

`db/schema.sql` is the database schema. Valuations are made as of the data snapshot date (2026-12-03, set by
`LOTWISE_AS_OF`), so the 10 examples always give the same results. `model/` comes unchanged from the model repo's
`package/` (see `model/INTEGRATION.md`); `mockup/` is the page design and is not deployed.
