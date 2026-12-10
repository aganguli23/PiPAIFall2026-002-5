#!/usr/bin/env bash
# Weekly refresh of "Brokers who just sold sites like yours": search every channel for new announced development site
# sales, read them, geocode, dedupe, then copy the deals table to the e2-micro (users and valuations untouched).
# About 28 SerpAPI searches per run (free plan: 250 a month). From the WebAppDev root:
#   bash lotwise/final/deploy/refresh_broker_deals.sh
set -euo pipefail
cd "$(dirname "$0")/../api"
PYTHONPATH=. ../models/.venv/bin/python -u ../pipelines/broker_deals.py --steps discover,extract,geocode,dedupe
cd ../../..
MIG_TABLES="broker_deals" bash lotwise/final/deploy/migrate_mvp_data.sh
