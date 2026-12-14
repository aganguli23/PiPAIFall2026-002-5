# Lotwise: App V2

**Submission summary (App V1 vs App V2, links, features): [SUBMISSION.md](SUBMISSION.md).** Model summary slide:
[slides/Lotwise_Model_v2_Summary.pdf](slides/Lotwise_Model_v2_Summary.pdf). App V1 (the earlier Flask app) is kept on the
[`app-v1` branch](https://github.com/aganguli23/PiPAIFall2026-002-5/tree/app-v1) and tag.

AI valuation assistant for NYC property sellers. Deployed at `https://35.211.113.29/lotwise/` (shared e2-micro).
This is the **full** comp picker: a 360-factor lot profile (PLUTO, zoning, Census ACS, city facilities, surrounding land use,
crime, flood, E-designations) compressed with PCA, then a CatBoost YetiRank ranker that beat 5 random eligible comps and the
hand-weighted score on held-out sales. The simpler version (k-means segments + regression weights) is `../final_simple`
(GitHub + Railway). Plan and decisions: `../PLAN_mvp_v1.md`. Fast vectorized fee calibration: `models/fast_calibrate.py`.

## Model v2 and app v2 (2026-12-10)

**v1** is final_simple as submitted (k-means + linear regression comp picker, capped linear multiples). **v2** is this app.
v2 serves v1's endpoint unchanged: `POST /lotwise/api/value` takes the same request (`bbl`, `asking`, `air_rights_sf`) and returns
the same fields, now from the v2 model, and also accepts an `address` and values any lot (v1 only valued lots with a past
development sale). Also public: `GET /lotwise/api/examples` (v1's 10 example lots) and `GET /lotwise/api/bbl?address=`.

| | v1 | v2 |
|---|---|---|
| Comp picker | k-means gate + linear regression, 13 Xs | hand-set appraisal score + CatBoost correction, 58 Xs |
| Air rights / ground lease multiples | ridge regression, capped 20-75% / 2-10% | BYM2 spatial model with lot features, benchmarks not caps |
| Real structure deals | 202 (161 Manhattan, 41 Brooklyn) | 263 (161 Manhattan, 102 Brooklyn): v5 adds ACRIS Batch 3 (all 893 new Brooklyn documents from 2015 on read, 61 kept) |

**Same test, same baseline** (`models/eval_v2/slide_eval.py`, 1,007 held-out sales from 2024-12-13 both models can value):
typical miss on land $/BSF v1 30.4%, v2 26.7%, random comps 35.6%. R2 of log $/BSF 0.48, 0.55, 0.45. Paired Wilcoxon v2 vs
v1 p = 0.000006. Median dollar miss $300K, $274K, $406K. No drift over 21 months after training (+0.8 points a year, p = 0.72). Structure leave-one-out (calibration_batches 48 vs 51): air rights 0.249 to 0.250 log error on 84 to 112 deals, ground lease 0.648 to 0.621 on 98 to 131 deals, now better than the plain 4% default (0.642).
Slide: `../slides/Lotwise_Model_v2_Summary.pdf` (built by `../slides/build_v2_slide.py`).

**Seller app v2:** one form (address or BBL, optional asking prices, 10 example lots) values the land sale, ground lease
and air rights at once (`POST /api/valuations/quick`). The results page has tabs at the top instead of one long page (the
open tab is kept in `?tab=`): Your options (the three options side by side with the asking-price verdict, within 15% is in
line, and the PDF), Value history (the value every quarter since Q1 2019, `GET /api/valuations/{id}/history`, each quarter
uses only sales and deals recorded before it), Who to call, How we got here (the math), Comps (editable, on a map), Nearby
deals and Your lot.
Also on the results page: a what-if max FAR slider, an "If dropped" column showing how much each comp moves the land value, filters on Add a comp, and a reason plus the other options when a value is $0. The PDF charts the quarterly value. My valuations can compare 2 to 4 lots (`/compare?ids=`) and flags a lot valued before this quarter whose value has moved 10% or more (`GET /api/valuations/{id}/today`). Front end: `npm run lint`, `npm test` in `web/`.
The detailed intake (tenants, plans, income property) is still there for sellers who need it. Tests: `tests/test_seller_v2.py`.

**Retrain v2 with new deals:** build the comps (`../data-structure-comps/scripts/build_v5_b3.py`), load them
(`pipelines/mvp_data.py --steps structure`), recalibrate (`python -m lotwise.calibrate_v2` from `api/`), retrain the
structure picker (`models/train_structure_ranker.py --activate-if-better`), then ship code with `CODE_ONLY=1 deploy/deploy.sh`
and the data with `MIG_TABLES="structure_comps nta_structure_multiples structure_factors calibration_batches model_registry
nta_multiples nta_multiple_history" deploy/migrate_mvp_data.sh` (users and valuations are kept).

## Who to call (2026-12-10)

The results page card "Get a professional opinion" (`GET /api/valuations/{id}/professionals`) lists:
- **Brokers who just sold sites like yours:** the 3 announced development site sales most like the lot (distance, buildable SF,
  $/BSF, recency, same borough), with the brokerage, named brokers and the press release. Data: `broker_deals`, built by
  `pipelines/broker_deals.py` from the seed CSV plus one search "channel" per source (NYREJ, Marcus & Millichap, JLL, Matthews,
  Avison Young, Ariel, TerraCRG, RIPCO pages are read where robots.txt allows; Traded.co, Connect CRE, citybiz and Commercial
  Observer from search titles and snippets only). Claude (`claude-opus-5-5`, JSON schema output) reads each article.
- **Appraisers** and **environmental firms:** researched lists in `data/professionals.json` (loaded by `pipelines/professionals.py`),
  ranked by what the lot needs: air rights or ground lease appraisal, and for environmental work the lot's E-designation, NYC OER
  cleanup projects within half a mile (`oer_sites`, NYC Open Data 3279-pp7v), manufacturing zoning and an existing building.
Weekly refresh: `bash lotwise/final/deploy/refresh_broker_deals.sh` (about 28 SerpAPI searches, then copies the table to the VM).

## The model: the Y and the Xs

The model is standalone: `pipelines/lot_profiles.py` builds the lot profiles and PCA, and `models/train_comp_ranker.py` trains the ranker outside the app. The app only loads `api/lotwise/model_store/lot_pca.json` and `comp_ranker.py`.

### Step 1: lot profile + PCA (no Y)

**X:** 360 lot profile columns per lot (below, with categories one hot). Skewed counts and amounts are log transformed, then everything is standardized. **Output:** 60 principal components per lot (they keep 55% of the variance, since the many one hot columns each carry a sliver). There is no Y because PCA only compresses the profile. Fields that change when a lot is built on (floor area, floors, year built, units, building class, land use) are left out because PLUTO shows today's lot.

| Category | Columns | Examples |
|---|---|---|
| Zoning and land rules | 175 | aff_res_far, comm_far, e_air, e_designation, e_hazmat, e_noise, facil_far, family=*, has_overlay, has_special, historic_district, landmark, limited_height, max_far ... |
| Location and access | 120 | boro=*, cd=*, km_bronx_hub, km_dt_brooklyn, km_fidi, km_flushing, km_jamaica, km_lic, km_midtown, km_nearest_center, lat, lon, pt_cultural_n1k, pt_cultural_n500 ... |
| Neighborhood market and context | 43 | acs_avg_hh_size, acs_bachelors_plus, acs_built_2010_plus, acs_foreign_born, acs_housing_units, acs_median_age, acs_median_gross_rent, acs_median_hh_income, acs_median_home_value, acs_median_year_built, acs_no_vehicle, acs_per_capita_income, acs_pop_density_km2, acs_population ... |
| The lot itself | 22 | assess_land_psf, easements, flood_2007, flood_2015, front_to_depth, irregular, log_lot_area, lot_area, lot_depth, lot_front, lottype=*, public_owner ... |

<details><summary>All 360 lot profile columns by category</summary>

**Zoning and land rules (175):** `aff_res_far`, `comm_far`, `e_air`, `e_designation`, `e_hazmat`, `e_noise`, `facil_far`, `family=C`, `family=M`, `family=MX`, `family=R`, `family=X`, `family=other`, `has_overlay`, `has_special`, `historic_district`, `landmark`, `limited_height`, `max_far`, `mih`, `mih_workforce`, `mnf_far`, `n_zones`, `overlay=C1-1`, `overlay=C1-2`, `overlay=C1-3`, `overlay=C1-4`, `overlay=C1-5`, `overlay=C2-1`, `overlay=C2-2`, `overlay=C2-3`, `overlay=C2-4`, `overlay=C2-5`, `overlay=other`, `res_eq_rank`, `resid_far`, `special=125TH`, `special=AAM`, `special=BR`, `special=C`, `special=CD`, `special=CL`, `special=CR-1`, `special=CR-2`, `special=CR-3`, `special=CR-4`, `special=CR-5`, `special=DB`, `special=DJ`, `special=EC-2`, `special=EC-5`, `special=EC-6`, `special=EHC`, `special=ETC`, `special=G`, `special=HP`, `special=HS`, `special=HY`, `special=J`, `special=LI`, `special=LIC`, `special=LM`, `special=MID`, `special=MP`, `special=MSX`, `special=MX-1`, `special=MX-8`, `special=NA-1`, `special=NA-2`, `special=OP`, `special=PC`, `special=PI`, `special=SNX`, `special=SRD`, `special=TA`, `special=TMU`, `special=other`, `split_zone`, `transitzone=BEYOND THE GREATER TRANSIT ZONE`, `transitzone=INNER TRANSIT ZONE`, `transitzone=MANHATTAN CORE AND LONG ISLAND CITY PARKING AREAS`, `transitzone=OUTER TRANSIT ZONE`, `transitzone=SPECIAL 25-241 PARKING PROVISIONS`, `transitzone=other`, `zone=C1-6`, `zone=C1-6A`, `zone=C1-8X`, `zone=C1-9`, `zone=C2-8`, `zone=C3`, `zone=C3A`, `zone=C4-1`, `zone=C4-2`, `zone=C4-2A`, `zone=C4-3`, `zone=C4-3A`, `zone=C4-4`, `zone=C4-4A`, `zone=C4-4D`, `zone=C4-4L`, `zone=C4-5D`, `zone=C4-6A`, `zone=C5-1`, `zone=C5-2`, `zone=C5-3`, `zone=C5-5`, `zone=C6-1`, `zone=C6-1G`, `zone=C6-2`, `zone=C6-2A`, `zone=C6-2G`, `zone=C6-3`, `zone=C6-3A`, `zone=C6-4`, `zone=C6-4.5`, `zone=C6-4A`, `zone=C6-6`, `zone=C8-1`, `zone=C8-2`, `zone=C8-3`, `zone=M1-1`, `zone=M1-1D`, `zone=M1-2`, `zone=M1-2/R6`, `zone=M1-2/R6A`, `zone=M1-2/R6B`, `zone=M1-2A`, `zone=M1-2D`, `zone=M1-3`, `zone=M1-4`, `zone=M1-4/R6A`, `zone=M1-4/R6B`, `zone=M1-4/R7A`, `zone=M1-4D`, `zone=M1-5`, `zone=M1-5/R7X`, `zone=M1-9A/R12`, `zone=M2-1`, `zone=M3-1`, `zone=PARK`, `zone=R1-1`, `zone=R1-2`, `zone=R1-2A`, `zone=R10`, `zone=R10A`, `zone=R2`, `zone=R2A`, `zone=R2X`, `zone=R3-1`, `zone=R3-2`, `zone=R3A`, `zone=R3X`, `zone=R4`, `zone=R4-1`, `zone=R4A`, `zone=R4B`, `zone=R5`, `zone=R5A`, `zone=R5B`, `zone=R5D`, `zone=R6`, `zone=R6A`, `zone=R6B`, `zone=R7-1`, `zone=R7-2`, `zone=R7A`, `zone=R7B`, `zone=R7D`, `zone=R7X`, `zone=R8`, `zone=R8A`, `zone=R8B`, `zone=R9`, `zone=R9A`, `zone=other`

**Location and access (120):** `boro=1`, `boro=2`, `boro=3`, `boro=4`, `boro=5`, `boro=other`, `cd=101`, `cd=102`, `cd=103`, `cd=104`, `cd=105`, `cd=106`, `cd=107`, `cd=108`, `cd=109`, `cd=110`, `cd=111`, `cd=112`, `cd=201`, `cd=202`, `cd=203`, `cd=204`, `cd=205`, `cd=206`, `cd=207`, `cd=208`, `cd=209`, `cd=210`, `cd=211`, `cd=212`, `cd=301`, `cd=302`, `cd=303`, `cd=304`, `cd=305`, `cd=306`, `cd=307`, `cd=308`, `cd=309`, `cd=310`, `cd=311`, `cd=312`, `cd=313`, `cd=314`, `cd=315`, `cd=316`, `cd=317`, `cd=318`, `cd=401`, `cd=402`, `cd=403`, `cd=404`, `cd=405`, `cd=406`, `cd=407`, `cd=408`, `cd=409`, `cd=410`, `cd=411`, `cd=412`, `cd=413`, `cd=414`, `cd=501`, `cd=502`, `cd=503`, `cd=other`, `km_bronx_hub`, `km_dt_brooklyn`, `km_fidi`, `km_flushing`, `km_jamaica`, `km_lic`, `km_midtown`, `km_nearest_center`, `lat`, `lon`, `pt_cultural_n1k`, `pt_cultural_n500`, `pt_cultural_nearest_m`, `pt_day_care_n1k`, `pt_day_care_n500`, `pt_day_care_nearest_m`, `pt_emergency_n1k`, `pt_emergency_n500`, `pt_emergency_nearest_m`, `pt_health_care_n1k`, `pt_health_care_n500`, `pt_health_care_nearest_m`, `pt_higher_ed_n1k`, `pt_higher_ed_n500`, `pt_higher_ed_nearest_m`, `pt_human_services_n1k`, `pt_human_services_n500`, `pt_human_services_nearest_m`, `pt_justice_n1k`, `pt_justice_n500`, `pt_justice_nearest_m`, `pt_libraries_n1k`, `pt_libraries_n500`, `pt_libraries_nearest_m`, `pt_parks_n1k`, `pt_parks_n500`, `pt_parks_nearest_m`, `pt_schools_n1k`, `pt_schools_n500`, `pt_schools_nearest_m`, `pt_solid_waste_n1k`, `pt_solid_waste_n500`, `pt_solid_waste_nearest_m`, `pt_subway_n1k`, `pt_subway_n500`, `pt_subway_nearest_m`, `pt_transportation_n1k`, `pt_transportation_n500`, `pt_transportation_nearest_m`, `pt_water_wastewater_n1k`, `pt_water_wastewater_n500`, `pt_water_wastewater_nearest_m`, `xcoord`, `ycoord`

**Neighborhood market and context (43):** `acs_avg_hh_size`, `acs_bachelors_plus`, `acs_built_2010_plus`, `acs_foreign_born`, `acs_housing_units`, `acs_median_age`, `acs_median_gross_rent`, `acs_median_hh_income`, `acs_median_home_value`, `acs_median_year_built`, `acs_no_vehicle`, `acs_per_capita_income`, `acs_pop_density_km2`, `acs_population`, `acs_poverty_rate`, `acs_rent_burden_50`, `acs_renter_share`, `acs_transit_commute`, `acs_under_18`, `acs_unemployment`, `acs_units_20plus`, `acs_vacancy_rate`, `acs_walk_commute`, `crime_felonies_km2`, `ctx_assess_land_psf`, `ctx_built_far`, `ctx_floors`, `ctx_highrise`, `ctx_lots`, `ctx_lu_01`, `ctx_lu_02`, `ctx_lu_03`, `ctx_lu_04`, `ctx_lu_05`, `ctx_lu_06`, `ctx_lu_07`, `ctx_lu_08`, `ctx_lu_09`, `ctx_lu_10`, `ctx_lu_11`, `ctx_new_2010`, `ctx_pre_1940`, `ctx_units_per_10k_sf`

**The lot itself (22):** `assess_land_psf`, `easements`, `flood_2007`, `flood_2015`, `front_to_depth`, `irregular`, `log_lot_area`, `lot_area`, `lot_depth`, `lot_front`, `lottype=0`, `lottype=1`, `lottype=2`, `lottype=3`, `lottype=4`, `lottype=5`, `lottype=6`, `lottype=7`, `lottype=8`, `lottype=9`, `lottype=other`, `public_owner`

</details>

### Step 2: ranker (has a Y)

- **Y:** a 0 to 4 relevance label for each candidate comp of a completed sale: how close the comp's NTA normalized $/BSF is to the site's actual normalized $/BSF (|log gap| under 0.10 = 4, 0.20 = 3, 0.35 = 2, 0.60 = 1, else 0). Seller and team comp edits override it (removed = 0, added = 4).
- **Xs:** 58 comp vs site features (below).
- **Output:** a score per candidate. The top 5 become the comps, weighted by softmax(score / 0.6), and their normalized $/BSF sets the value.
- **Fit:** CatBoost YetiRank (learning to rank), depth 5, L2 10, early stopping on a validation slice, over completed sales (oldest 80% train, newest 20% test). Importance below is CatBoost's prediction value change.

**Location (4)**

| X | What it compares | Importance |
|---|---|---|
| `dist_km` | Distance between the two lots (km) | 6.8 |
| `same_nta` | 1 if same neighborhood (NTA 2020), else 0 |  |
| `subway_diff_km` | Difference in distance to the nearest subway (km) | 2.0 |
| `log_ped_ratio` | Log ratio of nearby pedestrian counts |  |

**Lot, size and zoning (10)**

| X | What it compares | Importance |
|---|---|---|
| `log_bsf_ratio` | Log ratio of buildable SF | 14.9 |
| `log_front_ratio` | Log ratio of lot frontage | 4.2 |
| `lots_in_sale` | Number of lots in the comp's sale |  |
| `far_diff` | Difference in max FAR | 4.9 |
| `same_family` | 1 if same zoning family (R / C / M / mixed), else 0 |  |
| `cand_far` | The comp's max FAR | 3.5 |
| `subject_far` | The site's max FAR | 5.3 |
| `cand_mih` | 1 if the comp is in an MIH area, else 0 |  |
| `subject_mih` | 1 if the site is in an MIH area, else 0 |  |
| `cand_vacant` | 1 if the comp was a vacant lot when it sold, else 0 |  |

**Market and timing (3)**

| X | What it compares | Importance |
|---|---|---|
| `years_before` | Years between the comp's sale and the valuation date |  |
| `permit_lag_years` | Years from the comp's sale to its first NB/DM permit | 2.0 |
| `log_nta_level_ratio` | Log ratio of the two neighborhoods' recent median $/BSF | 27.6 |

**Lot profile similarity (PCA) (41)**

| X | What it compares | Importance |
|---|---|---|
| `pca_dist` | Overall distance between the two lots' lot profiles (all 60 PCA components) | 3.2 |
| `pc_d0` ... `pc_d39` | Absolute difference on each of the first 40 principal components | pc_d31 3.9, pc_d4 2.0 (top two) |

### Fit vs the baselines (1,336 held-out sales, Dec 2024 to Sep 2026)

|  | Random 5 comps | Hand weighted | v1 ranker |
|---|---|---|---|
| Typical miss (median abs log error) | 0.426 | 0.335 | 0.324 |
| Closer than random |  |  | 67% of sales |

One sided Wilcoxon signed rank test on the same sales: v1 vs random p = 3.1 x 10^-39, v1 vs hand weighted p = 0.0004 (closer on 49% of sales: it wins by more than it loses).

## What is live
| Layer | First draft |
|---|---|
| Intake | Claude Sonnet 5.5 conversation (chat with streamed replies, or voice) fills the live form through tools (`update_form`, `lookup_property`); red outlines for gaps; seller edits; seller checks T&C manually. Rule-based fallback if the API is down. |
| Voice | RealtimeVoiceChat browser client (MIT, ported to React) + server: energy VAD → gpt-4o-mini-transcribe → same Sonnet agent → gpt-4o-mini-tts streamed sentence by sentence; barge-in. |
| Lookup | address → GeoSearch BBL → PLUTO → zoning-table FAR → NTA 2020 → BSF, subway distance, nearest pedestrian count |
| Dev-site engine | comp picker scores candidates (hand-weighted similarity plus a trained CatBoost correction) → top-k weighted, NTA-normalized $/BSF × NTA multiple × structure factor × (1 + sway from verified nearby ground-lease/air-rights comps) × BSF; range + confidence + warnings |
| Reverse engine | calibration workbench and batch: implied all-in multiple, implied NTA multiple, implied structure factor |
| Fundamental engine | annual net rents for the use case ÷ cap rate |
| Results | value, formula, lot facts, map, comps with weights and reasons, remove/add comps → re-valued (edits logged as training labels), PDF, referral opt-in |
| Referrals | rules-v1 matcher over 20,271 NYS DOS licensees (brokers, certified-general appraisers, AMCs) + your desk research; handoff outcomes logged as labels |
| Admin | ACRIS ground-lease (4,561 LEAS/MLEA) and air-rights (602 DEVR/AIRRIGHT) queues 2016–2026, index fields only (no OCR) → promote to structure comps; press deals; calibration (single, batch, per-NTA summary, promote); NTA multiples; structure factors/comps; partners + deal history + handoffs; market trend; model registry; settings |
| Data | 2,839 DOF development-site sales 2016–2025 (2,332 model-usable), 214 zoning codes, 262 NTAs, 493 stations, 114 pedestrian-count locations, market index |

Placeholders that you replace by entering data (no code changes): NTA multiples (1.0), structure factors (1.0), comp picker
(hand-weighted score plus CatBoost correction), referral matcher (rules-v1), price forecast (none).

## Your next steps (models/README.md has the commands)
1. Evaluate the comp picker on new sales → retrain and redeploy if it improves held-out accuracy.
2. Review the ACRIS queues + add traded.co / The Real Deal deals.
3. Reverse-value them (all three structures) and batch-reverse sold development sites.
4. Set NTA multiples and structure factors; promote verified deals to structure comps.
5. Add desk-research partners (`data/partners_research.template.json` or the admin form), log handoff outcomes, train the matcher.
6. Train the hybrid LSTM forecast; turn on valuation history.

## Run locally (Mac)
```
cd api && .venv/bin/uvicorn lotwise.main:app --port 8810       # API + built web at http://127.0.0.1:8810/lotwise/
cd web && npx vite                                              # or hot-reload UI at http://localhost:5180/lotwise/
```
Data: `cd api && .venv/bin/python ../pipelines/build_db.py --db postgresql:///lotwise --acris-from 2016-01-01`
(steps: reference, sales, acris, licensees, partners, market, seed). Keys come from the master `WebAppDev/.env`
(ANTHROPIC_API_KEY, OPENAI_API_KEY, SOCRATA_APP_TOKEN).

## Deploy (e2-micro, per the public-launch protocol)
capacity gate (`custom_tools/mcp-engine/scratch/lotwise-app/e2_gate.ts`) → `deploy/deploy.sh lotwise/final lotwise draft1` (or `CODE_ONLY=1 deploy/deploy.sh ...` to keep the live data)
→ soak + register (`e2_soak_register.ts`). The deploy ships the local DB (pg_dump), so anything you enter locally goes
live with it; data entered on the live admin stays on the VM: `pg_dump` it back before redeploying (see deploy/README).
