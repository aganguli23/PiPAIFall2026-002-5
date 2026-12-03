# Lotwise (final_simple)

Valuation tool for NYC development sites: the seller fills in a short form, then Lotwise values the site as a
**fee sale**, an **air rights sale** and a **ground lease** (Manhattan and Brooklyn), with the comps and every step of the
math shown. FastAPI + React + Postgres. Deployed on Railway.

This is the **core service** with the **simple** comp picker: comps are scored by linear regression only (k-means gate +
regression weights). No AI chat or voice, no income-property valuation, no ACRIS review queues, press deals or referral
partners. The team keeps the admin Calibration workbench, NTA multiples, structure factors and comps, model quality and
model settings. The full MVP (`lotwise/final`: PCA over a 360-factor lot profile + a CatBoost ranker, chat, referrals,
price forecast) runs on the team's e2-micro.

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
4. **Air rights and ground leases (Manhattan and Brooklyn)** blend the nearby real deals (up to 3 within 1 mile, 2 years) with a
   calibrated multiple of the fee land value. Air rights are priced on the SF the seller wants to sell (default: all unused
   buildable SF). Ground leases show year-1 rent. Calibrated on 197 real OCR-verified deals (161 Manhattan, 36 Brooklyn).
   Each Manhattan and Brooklyn NTA gets its own multiple: its own deals, a half-weight pull from the deals in adjacent NTAs
   (so an NTA with no deals borrows from its neighbors) and the broker prior.

## The model: the Y and the Xs

The model is standalone: `models/train_simple_picker.py` trains it outside the app (it reads the comp database) and writes `api/lotwise/model_store/simple_picker.json`, which the app only loads.

### Step 1: k-means (no Y)

**X:** 28 lot profile columns (below), standardized, with skewed ones log transformed. **Output:** each lot's market segment (12 segments, chosen on a validation slice from 8, 12, 16, 24 and 32). There is no Y because it only groups similar lots and never predicts a price. A comp must share the site's segment, widened to the next closest segments only if fewer than 5 qualify.

**Zoning and density (9)**

| Column | What it measures |
|---|---|
| `res_eq_rank` | Residential density rank of the zoning (R1 = 1 ... R10 = 10) |
| `max_far` | Max FAR (highest of residential, commercial, manufacturing) |
| `resid_far` | Residential FAR |
| `comm_far` | Commercial FAR |
| `mnf_far` | Manufacturing FAR |
| `family=R` | Residential zoning (1/0) |
| `family=C` | Commercial zoning (1/0) |
| `family=M` | Manufacturing zoning (1/0) |
| `family=MX` | Mixed M/R zoning (1/0) |

**The lot (3)**

| Column | What it measures |
|---|---|
| `lot_area` | Lot area, SF (log) |
| `lot_front` | Lot frontage, ft (log) |
| `assess_land_psf` | Assessed land value per SF (log) |

**Location and transit (5)**

| Column | What it measures |
|---|---|
| `km_midtown` | Distance to Midtown (km) |
| `km_nearest_center` | Distance to the nearest job center (km) |
| `pt_subway_nearest_m` | Distance to the nearest subway station (log) |
| `pt_subway_n1k` | Subway stations within 1 km (log) |
| `acs_transit_commute` | Share of tract commuting by transit (Census ACS) |

**Neighborhood market and context (11)**

| Column | What it measures |
|---|---|
| `acs_median_hh_income` | Tract median household income (log) |
| `acs_median_gross_rent` | Tract median gross rent (log) |
| `acs_median_home_value` | Tract median home value (log) |
| `acs_pop_density_km2` | Tract population per km2 (log) |
| `ctx_floors` | Average floors of surrounding buildings |
| `ctx_highrise` | Share of surrounding buildings with 10+ floors |
| `ctx_built_far` | Average built FAR around the lot |
| `ctx_lu_01` | Share of surrounding lots that are 1 and 2 family homes |
| `ctx_lu_04` | Share that are mixed residential and commercial |
| `ctx_lu_06` | Share that are industrial |
| `ctx_lu_11` | Share that are vacant land |

### Step 2: regression (has a Y)

- **Y:** the log of the site's actual sale $/BSF, divided by its neighborhood multiplier. This puts cheap and expensive neighborhoods on one scale.
- **Xs:** 13 differences between each candidate comp and the site (below).
- **Output:** the weighted average of the comps' normalized log $/BSF, where weight = softmax(-beta . X) over the candidates.
- **Fit:** choose beta to shrink the squared gap between that average and Y over 5,284 completed sales (L-BFGS, small L2 penalty). Live, the 5 highest weighted comps set the value.
- **Reading beta:** per unit of each X. Positive means a comp counts less as that X grows (it is less similar). Negative means it counts more (for example, same neighborhood).

**Location (4)**

| X | What it compares | beta |
|---|---|---|
| `dist_km` | Distance between the two lots (km) | +0.093 |
| `same_nta` | 1 if same neighborhood (NTA 2020), else 0 | -1.191 |
| `subway_diff_km` | Difference in distance to the nearest subway (km) | +0.086 |
| `log_ped_ratio` | Log ratio of nearby pedestrian counts | +0.054 |

**Size and shape (3)**

| X | What it compares | beta |
|---|---|---|
| `log_bsf_ratio` | Log ratio of buildable SF | +0.765 |
| `log_front_ratio` | Log ratio of lot frontage | +0.401 |
| `lots_in_sale` | Number of lots in the comp's sale | +0.618 |

**Zoning and site type (3)**

| X | What it compares | beta |
|---|---|---|
| `far_diff` | Difference in max FAR | +0.291 |
| `same_family` | 1 if same zoning family (R / C / M / mixed), else 0 | -0.639 |
| `cand_vacant` | 1 if the comp was a vacant lot when it sold, else 0 | +0.565 |

**Market and timing (3)**

| X | What it compares | beta |
|---|---|---|
| `years_before` | Years between the comp's sale and the valuation date | -0.069 |
| `log_nta_level_ratio` | Log ratio of the two neighborhoods' recent median $/BSF | +0.898 |
| `permit_lag_years` | Years from the comp's sale to its first NB/DM permit | -0.065 |

### Fit vs the baseline (1,322 held-out sales, Dec 2024 to Sep 2026)

|  | Random 5 comps | v1 |
|---|---|---|
| Typical miss (median gap to the sale price) | 54% | 39% |
| Within 25% of the sale price | 33% | 43% |
| Closer to the real price |  | 67% of sales |

One sided Wilcoxon signed rank test, v1 vs random on the same sales: p = 9.7 x 10^-41.

## Run locally

```bash
cd api && .venv/bin/python -m uvicorn lotwise.main:app --port 8812     # http://127.0.0.1:8812/lotwise/
cd web && npx vite build                                              # or npx vite for hot reload
```

Configuration comes from environment variables only (never commit them): `LOTWISE_DATABASE_URL`, `SOCRATA_APP_TOKEN` (NYC Open Data lookups), `LOTWISE_BASE_PATH`
(default `/lotwise`), `LOTWISE_COOKIE_SECURE=1` behind HTTPS. The seed step of `pipelines/build_db.py` needs
`LOTWISE_SEED_ADMIN_PASSWORD`.

## Rebuild the data and models (on a Mac)

| Step | Command (from `api/`) |
|---|---|
| Comp universe | `.venv/bin/python ../pipelines/universe_v2.py` |
| Lot profiles | `../models/.venv/bin/python ../pipelines/lot_profiles.py` (needs `CENSUS_API_KEY`) |
| Structure comps | `.venv/bin/python ../pipelines/mvp_data.py --steps geo,structure` |
| Simple picker (standalone model) | `../models/.venv/bin/python ../models/train_simple_picker.py --activate-if-better` |
| Fee calibration (fast, vectorized + parallel) | `../models/.venv/bin/python ../models/fast_calibrate.py` |
| Structure calibration + backtests | `.venv/bin/python -c "from lotwise import db, calibrate_v2 as K; db.pool.open(); K.backfill_structure(); K.calibrate_structures(); K.backtest_structures()"` |
| Smoke test (form flow, Manhattan + Brooklyn + Queens) | `.venv/bin/python ../tests/form_smoke.py` |

Not in this version: AI chat and voice, income valuation, review queues, press deals, valuation history, price forecast, referrals.
