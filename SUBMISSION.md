# Lotwise: final submission

Lotwise tells a New York property owner what a developer could pay for their land, with the real sales behind the price. Owners use it for free. Brokers pay.

## Links

| | Link |
|---|---|
| 1. Live app | https://35.211.113.29/lotwise/ |
| Demo lot, 249 4th Avenue, Brooklyn (address typed in, press Value my site) | https://35.211.113.29/lotwise/?address=249%204th%20Avenue%2C%20Brooklyn |
| Landing page | https://35.211.113.29/lotwise/welcome/ |
| 2. Database | Read-only Postgres link, shared with the instructor directly. It is not written here because this repo is public |
| 3. Model repo | https://github.com/aganguli23/lotwise-data-models |
| 4. App repo | https://github.com/aganguli23/PiPAIFall2026-002-5 (this repo) |

Try the public endpoint:

```bash
curl -X POST https://35.211.113.29/lotwise/api/value -H 'content-type: application/json' -d '{"bbl": "3009580002"}'
```

## The land model

A price is the average of 4 to 8 real development site sales, each adjusted to the owner's lot, in four layers:

| Layer | Plain question | How |
|---|---|---|
| 1 Fundamentals | What should a lot like this sell for on its own facts? | 3 CatBoost models, 147 inputs, log $ per buildable SF |
| 2 Evidence | Is this past sale a fair guide? | CatBoost, 43 inputs, predicts how far off a sale would be as a comp |
| 3 Adjustment | What would that sale have fetched as the owner's lot? | one learned share (0.81 and 0.73) of the layer 1 gap |
| 4 Selection | Which sales count? | trust, layer 1 gap, date and distance pick the best 4 to 8, averaged equally |

Two copies run side by side, trained on the last 3.5 and 10.5 years, and their scores are averaged before the sales are picked. Comps are in the same borough, within 1.5 miles and 5 years. The model is retrained every October and phased in at 25% a month from November to February.

**Accuracy**, 2,863 sales from 2016 to 2024, each valued only by models that knew earlier sales: median miss 28.1%. A linear regression comp picker misses by 32.7%, the 8 closest comps by 36.5%, city assessments by 59.7%.

Air rights and ground leases are priced from 263 deeds read one by one (246 with usable terms), with a BYM2 spatial model. Brokers are ranked by their single most comparable past sale. The real broker is in our top 3 for 65% of 193 past sales.

## How brokers pay

- **Platform tier, $250 a month:** analytics and public-record lead lists.
- **Data marketplace, $500 a month:** adds bidding on aggregated New York market data.
- **No paid placement:** the brokers an owner sees are ranked only by their most comparable past sale. No payment changes who is shown or the order, and every broker gets the same profile and contact options. Subscription fees are flat, never a payment per referral, which keeps the page neutral under the CFPB's 2023 RESPA section 8 advisory opinion. A 25% share of commissions starts only after we hire a licensed broker, as New York bans sharing commissions with unlicensed parties (Real Property Law 442). No firm has paid yet.

## Run it

See README.md for running locally, training, and deploying. Tests: `api/.venv/bin/python -m pytest -q tests` (22) and `cd web && npm test` (24).

## Team

Dev Ganguli, Mukund Sundar, Ali Shehadi.
