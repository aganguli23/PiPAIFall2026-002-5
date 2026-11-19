#!/usr/bin/env bash
# final_simple -> Railway Postgres: schema + comp/calibration/reference/profile/model data, WITHOUT touching users,
# sessions, intakes or valuations. Needs the Railway CLI logged in and linked (project renewed-creation) and the Postgres
# service's public TCP proxy on. A full backup of the Railway database is saved first.
#   lotwise/final_simple/deploy/migrate_railway.sh [local_db]      (run from anywhere)
set -euo pipefail
LOCALDB="${1:-lotwise_simple}"
APP=/Users/aganguli/Desktop/WebAppDev/lotwise/final_simple
FORK="${FORK_DIR:?set FORK_DIR to the linked fork checkout}"
PG=/opt/homebrew/opt/libpq/bin   # client tools must be at least the server version (Railway runs Postgres 18)
TABLES=(dev_site_sales comp_features structure_comps nta_adjacency nta_multiples nta_multiple_history structure_factors
        nta_structure_multiples calibration_batches ref_grid ref_points ref_precinct_crime ref_edesig ref_acs_tract lot_profiles
        model_registry far_lookup nta_2020 subway_stations ped_counts market_index)
URL=$(cd "$FORK" && railway variables --service Postgres --kv | grep '^DATABASE_PUBLIC_URL=' | cut -d= -f2-)
[ -n "$URL" ] || { echo "Postgres public access is off: turn on the TCP proxy first"; exit 1; }
WORK=$(mktemp -d); trap 'rm -rf "$WORK"' EXIT
mkdir -p "$APP/deploy/backups"
echo "== backup Railway database"
PGCONNECT_TIMEOUT=20 $PG/pg_dump -Fc --no-owner "$URL" > "$APP/deploy/backups/railway-before-$(date +%Y%m%d%H%M).dump"
echo "== schema"
PGCONNECT_TIMEOUT=20 $PG/psql -q "$URL" -f "$APP/db/schema.sql" 2>&1 | grep -v NOTICE || true
args=(); for t in "${TABLES[@]}"; do args+=(-t "$t"); done
echo "== dump ${#TABLES[@]} tables from $LOCALDB"
$PG/pg_dump -Fc --data-only --no-owner --no-privileges "${args[@]}" "$LOCALDB" > "$WORK/data.dump"
echo "== replace data"
PGCONNECT_TIMEOUT=20 $PG/psql -q "$URL" -c "TRUNCATE $(IFS=,; echo "${TABLES[*]}") CASCADE"
PGCONNECT_TIMEOUT=20 $PG/pg_restore --data-only --no-owner --disable-triggers -d "$URL" "$WORK/data.dump" 2>&1 | grep -v "disable-triggers\|superuser" || true
PGCONNECT_TIMEOUT=20 $PG/psql -tA "$URL" -c "SELECT 'sales', count(*) FROM dev_site_sales UNION ALL SELECT 'structure comps', count(*) FROM structure_comps UNION ALL SELECT 'lot profiles', count(*) FROM lot_profiles UNION ALL SELECT 'users kept', count(*) FROM users"
