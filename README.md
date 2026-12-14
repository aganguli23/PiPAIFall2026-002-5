# Lotwise (final)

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
and air rights at once (`POST /api/valuations/quick`). The results page shows the three options side by side with the
asking-price verdict (within 15% is in line), a quarterly value history (`GET /api/valuations/{id}/history`,
each quarter uses only sales and deals recorded before it), then the math, the editable comps, nearby deals and the PDF.
The detailed intake (tenants, plans, income property) is still there for sellers who need it. Tests: `tests/test_seller_v2.py`.

**Retrain v2 with new deals:** build the comps (`../data-structure-comps/scripts/build_v5_b3.py`), load them
(`pipelines/mvp_data.py --steps structure`), recalibrate (`python -m lotwise.calibrate_v2` from `api/`), retrain the
structure picker (`models/train_structure_ranker.py --activate-if-better`), then ship code with `CODE_ONLY=1 deploy/deploy.sh`
and the data with `MIG_TABLES="structure_comps nta_structure_multiples structure_factors calibration_batches model_registry
nta_multiples nta_multiple_history" deploy/migrate_mvp_data.sh` (users and valuations are kept).

## Learned comp model (2026-12-14, installed)

**Live since 2026-12-14: a 50/50 blend of two copies of this model, learned from the last 3.5 years and the last 10.5 years, no gap** (`models/chain/blend.py`, `ship.py`). The copies'
scores and adjustments are averaged before comps are picked, so the value is the weighted average of exactly the 4 to 8 adjusted sales shown, with nothing added. The range
also widens when the copies disagree, and held 71% of sales when set on past years only.

**Full rolling test, 2017 to October 2026**, 2,978 sales, typical miss and average log error: blend 32.3%, 0.383. 3.5 years alone 33.8%, 0.392. 10.5 years alone 33.9%, 0.386. 7 years
33.0%, 0.386 (p = 0.19 against the blend). Random nearby comps 44.7%. Manhattan 42.8%, Brooklyn 32.9%, other boroughs 30.2%. Backup of the 7 year version: `pipelines/.cache/before_blend`.

The sections below describe each copy and the earlier 7 year version.

Land $/BSF is a weighted average of 4 to 8 real, adjusted sales. Every number that picks, weighs and adjusts them is learned (`models/chain/`).

| Part | Model | Learns from | Output |
| --- | --- | --- | --- |
| 1 Fundamentals | 3 CatBoost models averaged | past site sales and facts about each lot | log $/BSF the lot's own facts suggest |
| 2 Validation | CatBoost, 250 trees | pairs of past sales: how far each sale landed from the sites around it | how noisy a sale is as evidence for this site, shown as an evidence score 0 to 100 |
| 3 Adjustment | linear, one share per area | final price error, jointly with 4 | share of the fundamentals gap each comp is moved by (25% Manhattan, 48% Brooklyn, 59% other) |
| 4 Similarity | log linear, 22 gaps (5 also in logs) plus part 2 | final price error, jointly with 3 | each comp's weight. A bigger gap can never raise it |
| 5 Comp average | softmax over the best 4 to 8 | parts 3 and 4 are trained through it | the land value |

Parts 3 and 4 are one city model with a learned offset per area, shrunk toward the city.

**7/1 walk forward, one clock for every part.** To value year Y, every part learns from the 7 years of sales right before Y, always 7, and only from sales and
permits known 90 days before that January (`WINDOW` in `chain.py`). 2021 is valued from 2014 to 2020, 2026 from 2019 to 2025. Data starts in 2010, so the
first full window values 2017. Scores that part 2 gives to training sites are cross fitted over time blocks. The design was chosen on 2016 to 2020 (72
designs, simplest within 0.5% of the best). **2021 to 2024 is the test** (`test.py`).

**Results of the installed 7/1 model** (typical miss, average log error):
| | 7/1 | Rule based |
| --- | --- | --- |
| 2016 to 2020 (design) | 37.2%, 0.424 | 35.4%, 0.422 |
| **Test 2021 to 2024**, 1,050 sales | **30.3%, 0.361** | 31.5%, 0.370 (p = 0.018) |
| Manhattan, Brooklyn, other | 34.9%, 30.6%, 29.1% | 36.4%, 32.7%, 28.5% |
| 2025 to October 2026, 587 sales | 30.4%, 0.360 | not run on this clock |

Parts on the test: without validation 31.2% (p = 0.001), without adjustment 33.4% (p < 0.001), without similarity 33.1% (p = 0.10). The range held 70%.
The window was picked after comparing 17 on these same test years, so the 30.3% is somewhat flattering.

**Tried and removed: measuring prices in units of the last 18 months' spread.** Citywide at half strength (`scale.py`): 32.4% over 2017 to 2026 against 33.0%
(p = 0.27). Blended by borough (partial pooling): 32.8% (p = 0.49).

**Tested, not installed: recency bias driven by borough price velocity** (`models/chain/velocity.py`). Velocity = sqrt(price change per year^2 + its standard error^2),
from sales of the last 2 years known that day. Average error 2017 to 2026 | 2019 to 2021: none 0.3855 | 0.3743, on comps 0.3848 | 0.3720, on comps and training 0.3838 |
0.3697, drift adjustment of comps 0.3839 | 0.3707, all three 0.3845 | 0.3666 (p = 0.08). No overall gain is significant.

**Hedge against price shifts, tested, not installed** (`models/chain/collar.py`). Average error 2017 to 2026 | 2019 to 2021 | 2021 to 2024: 7 year model 0.3855 | 0.3743 |
0.3605, average of the 3, 4, 5, 7 and 10 year models 0.3798 | 0.3598 | 0.3579 (p < 0.001, < 0.001, 0.39). A collar that keeps the 7 year model within a learned distance of that average
gives 0.3800: the learned floor and cap close to 0 to 2%, so it is the average. Where the five models disagree most the miss is 37.5%, where they agree 27.7%.

**Fixed by definition:** same borough, 5 km and 5 years at most, frontage over 25 ft, 4 to 8 comps (a comp past the fourth must earn 10% of the best one's weight).

**Earlier version of the same design**, learning from all sales since 2010 except the last year before Y (typical miss, against the rule based version below):
| | Rules | Learned | p |
| --- | --- | --- | --- |
| 2016 to 2020 (design) | 35.4% | 35.8% | 0.88 |
| **Test 2021 to 2024**, 1,050 sales | 31.5% | 32.1% | 0.09, average error 0.370 to 0.364 in favor of learned |
| **Later check**, 587 sales | 33.4% | 31.8% | 0.06, average error 0.370 to 0.362 |

Without validation 32.3% (p = 0.0007 on average error), without adjustment 33.6% (p = 0.005), without similarity 33.6% (p = 0.13). The range held 69%.
Manhattan leans 19% high on the test (96 sales) and 6% low in the later check (72 sales). The 2021 to 2024 sales were looked at in earlier rounds, and
the later check needs a permit already filed, so recent sites without one yet are missing.

**One frozen split instead** (`models/chain/split.py`): learn and choose everything before March 1, 2020 (77%), value the 1,231 sales after it (23%).
Data from 2010: 34.1%. Data from 2016 only: 36.7% (p = 0.003). Installed, retrained yearly: 32.4% (p = 0.03 against the 2010 version). With the split at
June 15, 2019: 37.1%, 35.7% (p = 0.10 between them) and 33.2%. What goes stale is the fundamentals model: frozen, the chain misses by 34.1% to 35.8% on
2021 to 2024 against 32.1%, with only the fundamentals retrained yearly it is back to 33.0% (p = 0.20). **So retrain every January.** (The older
finding that models up to 4 years old do as well is for the rule based version.)

**Training window** (`models/chain/windows.py`, same design, test 2021 to 2024, typical miss and average log error). Rolling windows keep one length:
| Window | Test | Worst year | Average lean | Value jump at a retrain |
| --- | --- | --- | --- | --- |
| Fixed 80/20 (2010 to 2020) | 34.2%, 0.374 | 37.8% | -5.6% | none |
| Expanding since 2010 | 32.1%, 0.364 | 35.1% | -0.8% | 5.5% |
| Rolling 10 years, one year gap, yearly | 31.8%, 0.366 | 32.7% | -0.7% | 6.2% |
| Rolling 7 years, gap, yearly | 30.7%, 0.361 | 34.7% | -1.7% | 7.4% |
| Rolling 5 years, gap, yearly | 31.3%, 0.359 | 33.4% | -2.9% | 8.0% |
| Rolling 4 years, gap, yearly | 31.2%, 0.362 | 33.2% | -3.9% | 9.5% |
| Rolling 3 years, gap, yearly | 30.4%, 0.369 | 34.2% | -3.8% | 9.7% |

Accuracy barely separates the rolling windows (best p = 0.015 out of 17 comparisons). Over all 9 test years from 2016 to 2024, the only lengths that are constant
throughout: 5 years 34.1% (0.399), 4 years 34.6% (0.404), p = 0.025 in favor of 5 (both with the gap). **7 years without the gap is installed** (30.3%, 0.361, worst year 33.3%, lean -3.0%).

**Can the spread of prices be predicted?** (`models/spread/`, research only.) Movement of the next 4 quarters against the last 4, 2011 to 2025, 60 signals
(own data and FRED). No signal beats luck over the whole period (best p = 0.98 after counting all 60), and no city forecast beats "no change" in real time.
About 25% of the measured movement is real, the rest is sampling noise, and outside 2018 to 2019 none of it can be told from noise. The best real time
estimate of next year's spread is the spread of the last 1.5 years (4.7% average miss). The range should be reset on recent errors at every retrain.

**Where the edge over 5 random nearby comps comes from** (average error; closest 8 first, the model adds the rest):
| | 8 closest | Model on top | 95% range of the model's share |
| --- | --- | --- | --- |
| Installed, test 2021 to 2024 | 39% | 61% | 49% to 72% |
| Installed, 2016 to 2020 | 11% | 89% | 80% to 98% |
| From 2010, frozen March 2020 | 48% | 52% | 37% to 65% |
| From 2016, frozen March 2020 | 56% | 44% | 25% to 59% |

## Rule based version by area (2026-12-14, replaced by the learned comp model above)

**The rule: land $/BSF is a weighted average of 4 to 8 real comps, each adjusted for how the site differs.** No price model is averaged in.

**Universe** (`pipelines/universe_cre.py` -> `dev_sites`): commercial sites only, 2010 to today, no 1 or 2 family homes (classes A, B). A site sale
means: NB or full DM permit within 2 years after it (sites whose only permit came before the sale are marked `early_permit` and left out), no
finished new building, buildable SF left, price at least 40% of the city's market value, sale record and lot file agreeing on land SF within
25%. Each sale is measured on the PLUTO file from before it sold. 5,959 clean sales.

**Every choice is made by a fixed rule at each retrain** (`models/areas/walk.py`). The model used in year Y learns only from sales before year Y-1, whose
permits have had time to show up, exactly as the installed model does. Each year picks: the gaps that predict price differences (from 22, at 1%
false discovery), the learner behind fundamentals (CatBoost won every year from 2017), and per area the weights, adjustment, distance cap, years
back and comp count, from 432 combinations, by that area's own past errors. Within 0.5% the simplest wins.

**Recipes for 2026** (`models/areas/recipe.py`). Distance never passes 5 km, and nearer sales are used first when there are 25 of them.
| Area | Weights | Adjustment | Years back | Average comp distance (test) |
| --- | --- | --- | --- | --- |
| Manhattan | appraisal logic | 75% of the fundamentals gap, 35% at most | 3 | 1.6 km |
| Brooklyn | appraisal logic | same | 3 | 1.5 km |
| Other boroughs | learned from their own sales, pulled toward the logic | same | 2 | 2.3 km |

Why, as hypotheses: Manhattan has few and unusual sales, so learned weights would fit oddities. Brooklyn prices change block by block (alike sites
differ by 51% inside 250 m and 105% at 3 to 5 km), which the logic already captures through distance and neighborhood price level. In the other boroughs
price hardly changes with distance (49% to 70%), so the learned weights cut distance and price level and lean on city valuation and lots in the sale.

**Test** (`models/areas/test.py`), 1,050 sales of 2021 to 2024, each valued 90 days before closing. Typical miss 33.5% (random nearby comps 43.5%, p < 0.001):
Manhattan 43.4% (random 46.7%, p = 0.19, 96 sales), Brooklyn 34.7%, other boroughs 31.6%. One recipe for the whole city: 33.8%, p = 0.06. The rule
that each area picks for itself was fixed on a first version whose yearly models learned from fresher sales (p = 0.05 before the test, 33.4% in it).
With the real learning delay the pre-test no longer favors it (p = 0.85), so the gain from separate areas is small. The ideas tried (which gaps,
which grids) come from earlier rounds that had seen 2022 to 2024, the numbers do not. The range held 70% of test sales (built for two in three).

**Error rounds** (`models/areas/rounds.py`): study what is linked to the 2016 to 2018 errors, try every fix it points to plus the standard comp grid
changes (754 tries), keep one only if it also holds on 2019 to 2020, repeat. Two fixes carried the gain and are installed (`ODD`, `FLAT` in
`recipe.py`): comps priced over 65% away from what their own facts suggest count less, and weights are more even. Test 2021 to 2024: 33.5% to 31.5%
(Manhattan 43.4% to 36.4%, Brooklyn 34.7% to 32.7%, other boroughs 31.6% to 28.5%). Six later fixes passed the pre-test rule but added nothing
measurable in the test and were left out.

**Retraining** (`models/areas/retrain_test.py`): whole model frozen as of a given January and used on later sales. Up to 4 years old it does as well as
a fresh one (p from 0.17 to 0.61). From 5 years on it is worse (p < 0.05), part of which is that the oldest models learned from fewer sales. Retrain
every second or third January.

**Data from 2003** (2026-12-14). `universe_cre.py` now also reads the city's 2003 to 2009 sales files and the 03c to 09v1 lot files (`.cache/hist/old`): 9,668 clean sites (5,959 from 2010).
Tables `dev_sites_03`, `lot_profiles_sites_03`. `LOTWISE_FROM=2010` still gives the shorter set. Full rolling test, typical miss and average error: from 2003 32.7%, 0.382, from 2010 32.3%,
0.383 (p = 0.35). What it buys is history: the 10.5 year memory is full from January 2014 instead of 2021.

**Gradual handover** (`land.blend`, test `models/chain/handover.py`). A January retrain moved the same site by 8.8% (one in ten by over 25%). Now last January's copies fade out and this
January's fade in day by day over the year, scores averaged before comps are picked, for today's values and for past ones. No loss: 32.8%, 0.382 (p = 0.95).

**Value history** (`routes_seller._history`): land value from Q1 2014, air rights and ground leases from Q1 2018 (two years of real deals). Every quarter is valued by the models of its
time (`model_store/years/<year>.json.gz`, January 2013 on), which never saw a later sale. `models/chain/history_check.py`: the live engine is within 0.14% of those models (typical gap). 2014
and 2015 are rougher, about 40% typical miss. The multiples are today's (54.6% and 56.8%).

**Results page tabs** (2026-12-14): Your options, Value history, Who to call, How we got here, Comps, Nearby deals (ground lease and air rights) and Your lot. The open tab is kept in `?tab=`.
From the team repo (PiPAIFall2026-002-5, up to 5f1d011), merged with the $/BSF layout. `npm test` and `npm run lint` in `web/`.

**Also from the team repo** (2026-12-14, commits 36f1ff1 to d1b556e, adapted to the $/BSF layout): the "If dropped" column and the filters in Comps, a reason when a value is $0, the land $/BSF
chart in the PDF, comparing 2 to 4 lots (`/compare?ids=`), and stricter prices, dates, duplicates and robots.txt in `broker_deals.py` (`tests/test_broker_deals.py`). Left out: the what-if FAR
slider (it holds $/BSF fixed, while the model gives 2% to 18% less per SF at twice the density) and the "moved 10% since you valued it" flag (it would read a model update as a market move).

**Who to call** (2026-12-14, `api/lotwise/engines/brokers.py`, `models/brokers/`): brokers are ranked by the average of a small learned choice model and the most similar past sale. Walk-forward on 192
announced sales since 2017 the firm that really made the sale is in the first three 68% of the time (old rule 62%, most active firms for everyone 55%, random walk on the deal graph 53%). A
firm needs two sales on record. Nobody can buy a place: a paying partner (Team admin, Referral partners) that ranks 4 to 8 for a site gets one extra card marked Sponsored. `broker_referrals` counts
what sellers saw and opened, once per valuation. Appraisers and environmental firms are drawn among those that fit the lot about equally well, fixed per lot. Retrain after new deals: `models/brokers/ship.py`.

**Landing page:** `web/public/welcome/index.html`, one static file at `/lotwise/welcome/`, not linked to the app.

**Memory:** every year's model is stored as small arrays (`model_store/years/`), not Python code, which took the app from about 300 MB to 170 MB with identical values.

**Broker deals** (2026-12-14, `pipelines/broker_archives.py`, adds to `broker_deals.py`): 317 announced development site sales with a broker, 2004 to 2026, 44 firms (84 sales and 17 firms before). From the
archives of Real Estate Weekly and REBusiness, IPRG's and Rosewood's own pages, and dated searches of Traded.co, NYREJ, Commercial Observer and others. robots.txt is obeyed, sites that bar AI
crawlers or need a subscription are left out, and Traded.co is read from search results only. Development sites only: a city permit on the lot or a source that plainly sells a site. City sales
records confirm and date most of them. Closed firms are kept but never recommended. Run after `broker_deals.py`, uses about 190 SerpAPI searches the first time.

**App:** land $/BSF is the headline. Ground leases and air rights are shown rounded and tagged as starting points, since terms decide them.

**Multiples:** same deals, refitted on the new land values. Priors by cross-validation (`models/structure_regularization.py`), smooth limits,
hard 75% cap on air rights. Air rights about 56% of land $/BSF.

**Ground leases are valued on the total value of the lease** (2026-12-14, `pipelines/lease_totals.py`), which is what ACRIS records: the present value of all rent. Before, each amount was
turned into a first year rent with an assumed length, rate and flat rent, which added error. Default 60% of land value (no market rule exists, it is the middle of the 137 real deals), hard
cap 100% since the owner also gets the land back, smooth limit 24% to 100%, range set to hold two in three deals. Leave one out miss 60% (81% before). Lot facts, neighborhoods and nearby lease
deals add nothing over the flat 60%, so they barely count. A first year rent is shown only as an example with terms the seller can change (`settings.lease_rent`).
Backup: `pipelines/.cache/before_lease_total`.

**To retrain:** refresh the raw city files in `pipelines/.cache`, then `models/chain/retrain.sh` (choices, test, install, parity,
multiples, tests). `--same-data` skips rebuilding the universe. `models/refine/` holds the shared data code and the previous design.
**Ship data** with `MIG_TABLES="dev_site_sales building_sales lot_profiles structure_comps
nta_structure_multiples structure_factors calibration_batches model_registry"`; `building_sales` (636,162 rows, 70 MB) is new on the VM.
Backups: `pipelines/.cache/before_7_1` (same design, expanding window), `before_chain` (rule based version, live since 2026-12-14), `before_areas` (previous single recipe), `before_refine.dump` (before the commercial only universe).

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
| Dev-site engine | comp picker scores candidates (baseline similarity ranker now; your trained CatBoost later) → top-k weighted, NTA-normalized $/BSF × NTA multiple × structure factor × (1 + sway from verified nearby ground-lease/air-rights comps) × BSF; range + confidence + warnings |
| Reverse engine | calibration workbench and batch: implied all-in multiple, implied NTA multiple, implied structure factor |
| Fundamental engine | annual net rents for the use case ÷ cap rate |
| Results | value, formula, lot facts, map, comps with weights and reasons, remove/add comps → re-valued (edits logged as training labels), PDF, referral opt-in |
| Referrals | rules-v1 matcher over 20,271 NYS DOS licensees (brokers, certified-general appraisers, AMCs) + your desk research; handoff outcomes logged as labels |
| Admin | ACRIS ground-lease (4,561 LEAS/MLEA) and air-rights (602 DEVR/AIRRIGHT) queues 2016–2026, index fields only (no OCR) → promote to structure comps; press deals; calibration (single, batch, per-NTA summary, promote); NTA multiples; structure factors/comps; partners + deal history + handoffs; market trend; model registry; settings |
| Data | 2,839 DOF development-site sales 2016–2025 (2,332 model-usable), 214 zoning codes, 262 NTAs, 493 stations, 114 pedestrian-count locations, market index |

Placeholders that you replace by entering data (no code changes): NTA multiples (1.0), structure factors (1.0), comp picker
(baseline), referral matcher (rules-v1), price forecast (none).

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
