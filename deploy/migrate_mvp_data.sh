#!/usr/bin/env bash
# MVP v1 data migration to the e2-micro, WITHOUT touching users, sessions, intakes or valuations.
#   lotwise/final/deploy/migrate_mvp_data.sh            (after CODE_ONLY=1 deploy.sh, from the WebAppDev root)
# 1. applies db/schema.sql on the VM (idempotent: adds new columns/tables only)
# 2. replaces the data of the comp/calibration/reference tables with the local ones (pg_dump --data-only)
set -euo pipefail
ROOT=/Users/aganguli/Desktop/WebAppDev
APP="$ROOT/lotwise/final"
LOCALDB="${1:-lotwise}"
VM=basic-test-web; ZONE=us-east1-b; PROJECT=rc-connect-page
TABLES=(dev_site_sales comp_features structure_comps nta_adjacency nta_multiples nta_multiple_history structure_factors
        nta_structure_multiples calibration_batches ref_grid ref_points ref_precinct_crime ref_edesig ref_acs_tract lot_profiles
        model_registry)
# MIG_TABLES="structure_comps nta_structure_multiples ..." migrates only those tables (v2, 2026-12-10: structure data only)
if [ -n "${MIG_TABLES:-}" ]; then read -r -a TABLES <<< "$MIG_TABLES"; fi
WORK=$(mktemp -d); trap 'rm -rf "$WORK"' EXIT
args=(); for t in "${TABLES[@]}"; do args+=(-t "$t"); done
echo "== dump ${#TABLES[@]} tables (data only) from $LOCALDB"
/opt/homebrew/opt/postgresql@15/bin/pg_dump -Fc --data-only --no-owner --no-privileges "${args[@]}" "$LOCALDB" > "$WORK/mvp_data.dump"
ls -la "$WORK/mvp_data.dump" | awk '{print "   dump size", $5}'
cp "$APP/db/schema.sql" "$WORK/schema.sql"
printf '%s\n' "${TABLES[@]}" > "$WORK/tables.txt"
gcloud compute ssh "$VM" --zone "$ZONE" --project "$PROJECT" --command 'rm -rf /tmp/lotwise-mig && mkdir -p /tmp/lotwise-mig' >/dev/null
gcloud compute scp --zone "$ZONE" --project "$PROJECT" "$WORK"/{mvp_data.dump,schema.sql,tables.txt} "$VM":/tmp/lotwise-mig/ >/dev/null
echo "== apply on VM"
gcloud compute ssh "$VM" --zone "$ZONE" --project "$PROJECT" --command 'set -e
D=/tmp/lotwise-mig
sudo -u postgres pg_dump -Fc lotwise > /tmp/lotwise-mig/before.dump && sudo mkdir -p /var/backups/lotwise && sudo cp $D/before.dump /var/backups/lotwise/before-mvp-$(date +%Y%m%d%H%M).dump
sudo -u lotwise psql -q -d lotwise -f $D/schema.sql 2>&1 | grep -v NOTICE || true
sudo -u postgres psql -q -d lotwise -c "TRUNCATE $(paste -sd, $D/tables.txt) CASCADE"
sudo -u postgres pg_restore --data-only --disable-triggers --no-owner -d lotwise $D/mvp_data.dump
sudo -u postgres psql -q -d lotwise -c "GRANT ALL ON ALL TABLES IN SCHEMA public TO lotwise; GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO lotwise;"
sudo systemctl restart lotwise-api
for k in $(seq 20); do sleep 3; curl -sf -m 3 http://127.0.0.1:8810/api/health && break; done || true; echo
sudo rm -rf $D'
echo "== migrated (VM backup of the previous database kept in /var/backups/lotwise)"
