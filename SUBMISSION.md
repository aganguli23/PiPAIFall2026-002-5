# Lotwise: App V1 vs App V2

## Submission links

| | Link |
|---|---|
| 1. Live app, App V2 model behind App V1's endpoint | https://35.211.113.29/lotwise/ |
| The endpoint | `POST https://35.211.113.29/lotwise/api/value` |
| 2. Model summary slide (PDF) | `slides/Lotwise_Model_v2_Summary.pdf` in the code repo |
| Code (App V2 on `main`, App V1 kept on branch `app-v1`) | https://github.com/aganguli23/PiPAIFall2026-002-5 |
| Data and packaged models | https://github.com/aganguli23/lotwise-data-models |

Try the endpoint:

```bash
curl -X POST https://35.211.113.29/lotwise/api/value -H 'content-type: application/json' -d '{"bbl": "1006990014", "asking": {"fee": 28300000}}'
```

## App V1 vs App V2

| | App V1 | App V2 |
|---|---|---|
| Where it runs | Railway (trial ended Dec 6 2026, so that URL is offline). Moved unchanged to https://35.211.113.29/lotwise-simple/ | https://35.211.113.29/lotwise/ |
| `POST /api/value` | BBL in, land sale, ground lease and air rights values out | Same request and same response fields, now from model V2. Also accepts an address |
| Lots it can value | Only lots with a past development site sale | Any NYC lot |
| Comp picker | k-means segments + linear regression on 13 comp traits | Appraiser's similarity score + CatBoost correction on 58 traits |
| Air rights and ground lease multiples | Linear regression, hard caps | BYM2 spatial model, no hard caps |
| Real ground lease and air rights deals | 202 | 263 (all 893 new ACRIS Batch 3 documents read) |
| Typical miss on land $/BSF (same 1,007 held-out sales) | 30.4% | 26.7% (random comps 35.6%) |
| R² of log $/BSF | 0.48 | 0.55 |
| Typical dollar miss per site | $300K | $274K |
| Seller features | One page: value a lot, asking-price verdict, 10 examples | The five below |

Paired test, App V2 vs App V1: p = 0.000006. App V2's error did not grow over the 21 months after training, so the plan is
monthly sales loads, a quarterly drift check, and a yearly retrain of the comp picker.

## App V2 features for paired-team testing (in the order a seller sees them)

1. **Value your site:** address or BBL, optional asking prices, 10 example lots. No sign-in needed.
2. **Your options:** land sale, ground lease and air rights side by side, each with an asking-price verdict (within 15% is in line).
3. **Value history:** the lot's value every quarter since Q1 2019, with the asking price drawn on the chart.
4. **Get a professional opinion:** brokers who just sold 3 similar sites (from announced sales, refreshed weekly), plus
   matched appraisers and environmental firms, with the lot's own environmental flags.
5. **Why:** the math step by step, the comps on a map (remove or add comps and re-value), nearby deals, PDF report.
