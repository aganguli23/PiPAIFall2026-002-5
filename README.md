# Lotwise (final_simple)

AI valuation assistant for NYC property sellers: a conversation fills in the intake, then Lotwise values the site as a
**fee sale**, an **air rights sale** and a **ground lease** (Manhattan), with the comps and every step of the math shown.
FastAPI + React + Postgres. Deployed on Railway.

This is the **simple** version of the comp picker. The full version (`lotwise/final`, PCA over a 360-factor lot profile +
a CatBoost ranker) runs on the team's e2-micro. Everything else is the same.

## How a valuation works

1. **Comp universe.** Any NYC sale over $100K where a new building (NB) or demolition (DM) permit was filed on the lot after
   the sale and before the valuation date (DOB BIS + DOB NOW), so every comp is a verified development site. Frontage at
   least 25 ft and 0.5x to 2x the subject's. Sales more than 3 standard deviations from their borough's mean $/BSF are dropped.
2. **Comp picker (simple).**
   - *Market segment gate:* k-means on about 25 basic factors per lot (zoning density and use, lot size and frontage,
     distance to job centers, tract income, rent, home value and density, transit, surrounding heights and land use,
     assessed land value). A comp must share the subject's segment, widened to the next-closest segments only if fewer
     than 5 qualify.
   - *Regression weights:* each candidate's weight is softmax(-beta . features) over distance, time, size, FAR, frontage,
     neighborhood price level, permit timing and a few more. beta was fitted to minimize the error between the weighted comp
     value and the actual sale price over thousands of completed sales. The 5 highest-weighted comps are used.
   - It went live only after beating 5 random eligible comps on held-out sales (see Admin > Model quality).
3. **Fee value** = weighted comps $/BSF (each normalized by its neighborhood multiple) x the subject's neighborhood multiple
   x buildable SF. Neighborhood multiples are calibrated by re-valuing every completed sale as of its own date.
4. **Air rights and ground leases (Manhattan)** blend the nearby real deals (up to 3 within 1 mile, 2 years) with a
   calibrated multiple of the fee land value. Air rights are priced on the SF the seller wants to sell (default: all unused
   buildable SF). Ground leases show year-1 rent. Calibrated on 106 real OCR-verified deals; synthetic comps are used only
   for training and tests.
5. **Income properties** = annual net rent / cap rate, both supplied by the seller (no defaults).

## Run locally

```bash
cd api && .venv/bin/python -m uvicorn lotwise.main:app --port 8812     # http://127.0.0.1:8812/lotwise/
cd web && npx vite build                                              # or npx vite for hot reload
```

Configuration comes from environment variables only (never commit them): `LOTWISE_DATABASE_URL`, `ANTHROPIC_API_KEY`
(intake assistant), `OPENAI_API_KEY` (voice), `SOCRATA_APP_TOKEN` (NYC Open Data lookups), `LOTWISE_BASE_PATH`
(default `/lotwise`), `LOTWISE_COOKIE_SECURE=1` behind HTTPS. The seed step of `pipelines/build_db.py` needs
`LOTWISE_SEED_ADMIN_PASSWORD`; the tests read `LOTWISE_TEST_PASSWORD`.

## Rebuild the data and models (on a Mac)

| Step | Command (from `api/`) |
|---|---|
| Comp universe | `.venv/bin/python ../pipelines/universe_v2.py` |
| Lot profiles | `../models/.venv/bin/python ../pipelines/lot_profiles.py` (needs `CENSUS_API_KEY`) |
| Structure comps | `.venv/bin/python ../pipelines/mvp_data.py --steps geo,structure` |
| Simple picker | `../models/.venv/bin/python ../models/train_simple_picker.py --activate-if-better` |
| Fee calibration (fast, vectorized + parallel) | `../models/.venv/bin/python ../models/fast_calibrate.py` |
| Structure calibration + backtests | `.venv/bin/python -c "from lotwise import db, calibrate_v2 as K; db.pool.open(); K.backfill_structure(); K.calibrate_structures(); K.backtest_structures()"` |
| Tests | `.venv/bin/python ../tests/conversation_suite.py` and `../tests/simulated_sellers.py` |

Not in this version: valuation history, price forecast, referrals.
