# Lotwise (final)

AI valuation assistant for NYC property sellers. Deployed at `https://35.211.113.29/lotwise/` (shared e2-micro).
The land model is described under "The land model" below. Every input, test and source is in `../docs/Lotwise_Factor_Study.docx`. The simpler version (k-means segments
and regression weights) is `../final_simple` (GitHub + Railway).

## Model v2 and app v2 (2026-12-10)

History. The land model in this section was replaced on 2026-12-16. Air rights, ground leases and the app flow still apply.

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
and air rights at once (`POST /api/valuations/quick`). The results page shows the three options side by side with the
asking-price verdict (within 15% is in line), a quarterly value history (`GET /api/valuations/{id}/history`,
each quarter uses only sales and deals recorded before it), then the math, the editable comps, nearby deals and the PDF.
The detailed intake (tenants, plans, income property) is still there for sellers who need it. Tests: `tests/test_seller_v2.py`.

**Retrain v2 with new deals:** build the comps (`../data-structure-comps/scripts/build_v5_b3.py`), load them
(`pipelines/mvp_data.py --steps structure`), recalibrate (`python -m lotwise.calibrate_v2` from `api/`), retrain the
structure picker (`models/train_structure_ranker.py --activate-if-better`), then ship code with `CODE_ONLY=1 deploy/deploy.sh`
and the data with `MIG_TABLES="structure_comps nta_structure_multiples structure_factors calibration_batches model_registry
nta_multiples nta_multiple_history" deploy/migrate_mvp_data.sh` (users and valuations are kept).

## The land model (2026-12-16)

Installed in this code. The live site changes only when it is deployed. Land $/BSF is the plain average of 4 to 8 real past sales, each adjusted to the lot.

| Step | What it does | How |
| --- | --- | --- |
| 1 Fundamentals | What should this lot be worth? | 3 CatBoost models averaged, 147 raw facts, log $/BSF |
| 2 Evidence | Can this past sale be trusted? | 1 CatBoost model, 43 inputs, predicts how far a sale lands from the sites around it |
| 3 Adjustment | What would that sale's price be for this lot? | one learned share of the step 1 gap for the whole city (0.81 and 0.73 today) |
| 4 Pick and average | Which sales count? | score from four parts: evidence, step 1 gap, sale date, distance. Weights are learned and can only count against a sale. The best 4 to 8 count the same |

Two copies run side by side, learned from the last 3.5 and 10.5 years. Their scores and adjustments are averaged before any sale is picked.

**Fixed rules:** same borough, at most 1.5 miles and 5 years, frontage of 25 ft or more, a new building or demolition permit after the sale. Fewer than 4 usable sales gives no value: the app calls it a
special site and points to a professional (about 2% of lots). Sales priced far from similar earlier sales are not used as comps or for training. They still count in the test.

**Accuracy**, 2,863 sales from 2016 to 2024, each valued only by models that knew earlier sales. Typical means median.

| | Typical miss |
| --- | --- |
| This model | 28.1% (Manhattan 36.8%, Brooklyn 27.3%, other boroughs 27.3%) |
| Same 2,691 lots, this model against the one before | 27.3% against 27.8%, p 0.02 |
| 8 closest sales | 36.5% |
| 5 random nearby sales | 39.1% |
| City assessments, level corrected | 59.7% |

Inputs were chosen on 2003 to 2015 sales. Several choices were settled after the 2016 to 2024 results had been seen, so the true gain is probably a little smaller.

**Retrain** every October, phased in at 25% a month from November to February. Run from `models/chain/`: `ship.py` (train and write `model_store/`), `handover.py` (the phase-in), `history_check.py` (live engine
against the trained models, typical gap under 0.5%), then `python -m lotwise.calibrate_v2` from `api/` for air rights and ground leases.

**Files:** training in `models/chain/` (inputs in `universe.json`), sale rules in `pipelines/universe_cre.py` and `deed_facts.py`, live engine in `api/lotwise/engines/land.py`, every test in `models/chain_study/`.

## Who to call (2026-12-10)

The results page card "Get a professional opinion" (`GET /api/valuations/{id}/professionals`) lists:
- **Brokers who sold sites like yours:** three firms, filled in two steps (`api/lotwise/engines/brokers.py`).
  1. **Merit.** Every firm is ranked by its single most comparable past sale. The weights on miles, price gap, years and borough come from a logistic regression on 48,657 pairs of past deals
     (`models/brokers/pairs.py`): what makes two sites likely to be sold by the same firm. Walk forward since 2017, the real broker is in the first three for 64.8% of 193 sales, against 62.7% for fixed weights
     (p 0.42). Deal counts are not used.
  2. **No paid placement (2026-12-20).** The list is merit only and cannot be bought: no bid, plan or payment changes which firms are shown or their order. Brokers pay flat subscriptions for tools
     and data instead: $250 a month for the platform tier (analytics and public-record lead lists) or $500 a month for the data marketplace (bidding on aggregated New York market data). Every firm gets the
     same profile and contact options. This keeps the page neutral under the CFPB's 2023 RESPA section 8 advisory opinion on comparison platforms and avoids sharing commissions with an unlicensed party
     (NY Real Property Law 442). `/lotwise/?demo=3009580002` values the pitch demo lot at once.
  Data: `broker_deals`, built by
  `pipelines/broker_deals.py` from the seed CSV plus one search "channel" per source (NYREJ, Marcus & Millichap, JLL, Matthews,
  Avison Young, Ariel, TerraCRG, RIPCO pages are read where robots.txt allows; Traded.co, Connect CRE, citybiz and Commercial
  Observer from search titles and snippets only). Claude (`claude-opus-5-5`, JSON schema output) reads each article.
- **Appraisers** and **environmental firms:** researched lists in `data/professionals.json` (loaded by `pipelines/professionals.py`),
  ranked by what the lot needs: air rights or ground lease appraisal, and for environmental work the lot's E-designation, NYC OER
  cleanup projects within half a mile (`oer_sites`, NYC Open Data 3279-pp7v), manufacturing zoning and an existing building.
Weekly refresh: `bash lotwise/final/deploy/refresh_broker_deals.sh` (about 28 SerpAPI searches, then copies the table to the VM).

## What is live
| Layer | First draft |
|---|---|
| Intake | Claude Sonnet 5.5 conversation (chat with streamed replies, or voice) fills the live form through tools (`update_form`, `lookup_property`); red outlines for gaps; seller edits; seller checks T&C manually. Rule-based fallback if the API is down. |
| Voice | RealtimeVoiceChat browser client (MIT, ported to React) + server: energy VAD → gpt-4o-mini-transcribe → same Sonnet agent → gpt-4o-mini-tts streamed sentence by sentence; barge-in. |
| Lookup | address → GeoSearch BBL → PLUTO → zoning-table FAR → NTA 2020 → BSF, subway distance, nearest pedestrian count |
| Dev-site engine | The land model above: 4 to 8 adjusted sales, counted the same, then $/BSF × BSF |
| Reverse engine | calibration workbench and batch: implied all-in multiple, implied NTA multiple, implied structure factor |
| Fundamental engine | annual net rents for the use case ÷ cap rate |
| Results | value, formula, lot facts, map, comps with weights and reasons, remove/add comps → re-valued (edits logged as training labels), PDF, referral opt-in |
| Referrals | rules-v1 matcher over 20,271 NYS DOS licensees (brokers, certified-general appraisers, AMCs) + your desk research; handoff outcomes logged as labels |
| Admin | ACRIS ground-lease (4,561 LEAS/MLEA) and air-rights (602 DEVR/AIRRIGHT) queues 2016–2026, index fields only (no OCR) → promote to structure comps; press deals; calibration (single, batch, per-NTA summary, promote); NTA multiples; structure factors/comps; partners + deal history + handoffs; market trend; model registry; settings |
| Data | 2,839 DOF development-site sales 2016–2025 (2,332 model-usable), 214 zoning codes, 262 NTAs, 493 stations, 114 pedestrian-count locations, market index |

## Your next steps (models/README.md has the commands)
1. Train the comp picker → export → activate → redeploy.
2. Review the ACRIS queues + add traded.co / The Real Deal deals.
3. Reverse-value them (all three structures) and batch-reverse sold development sites.
4. Set NTA multiples and structure factors; promote verified deals to structure comps.
5. Add desk-research partners (`data/partners_research.template.json` or the admin form), log handoff outcomes, train the matcher.
6. Train the hybrid LSTM forecast; turn on valuation history.

## Run locally (Mac)
```
cd api && .venv/bin/python -m uvicorn lotwise.main:app --port 8810       # API + built web at http://127.0.0.1:8810/lotwise/
cd web && npx vite                                              # or hot-reload UI at http://localhost:5180/lotwise/
```
Data: `cd api && .venv/bin/python ../pipelines/build_db.py --db postgresql:///lotwise --acris-from 2016-01-01`
(steps: reference, sales, acris, licensees, partners, market, seed). Keys come from the master `WebAppDev/.env`
(ANTHROPIC_API_KEY, OPENAI_API_KEY, SOCRATA_APP_TOKEN).

## Deploy (e2-micro, per the public-launch protocol)
capacity gate (`custom_tools/mcp-engine/scratch/lotwise-app/e2_gate.ts`) → `deploy/deploy.sh lotwise/final lotwise draft1` (or `CODE_ONLY=1 deploy/deploy.sh ...` to keep the live data)
→ soak + register (`e2_soak_register.ts`). The deploy ships the local DB (pg_dump), so anything you enter locally goes
live with it; data entered on the live admin stays on the VM: `pg_dump` it back before redeploying (see deploy/README).
