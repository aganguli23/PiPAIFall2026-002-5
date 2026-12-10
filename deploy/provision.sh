#!/usr/bin/env bash
# One-time / idempotent VM setup for Lotwise (run on the e2-micro via sudo). Installs Postgres 15 + Python venv,
# tunes Postgres small, creates the lotwise system user, DB role and database, nightly backups.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
if ! command -v psql >/dev/null; then apt-get update -qq && apt-get install -y -qq postgresql python3-venv python3-pip >/dev/null; fi
apt-get install -y -qq python3-venv >/dev/null
PGCONF=/etc/postgresql/15/main/conf.d
mkdir -p $PGCONF && cp /tmp/lotwise-deploy/postgres-lotwise.conf $PGCONF/lotwise.conf
systemctl restart postgresql
id lotwise >/dev/null 2>&1 || useradd --system --home /opt/lotwise --shell /usr/sbin/nologin lotwise
mkdir -p /opt/lotwise /var/backups/lotwise && chown lotwise:lotwise /opt/lotwise /var/backups/lotwise
sudo -u postgres psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='lotwise'" | grep -q 1 || sudo -u postgres createuser lotwise
sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname='lotwise'" | grep -q 1 || sudo -u postgres createdb -O lotwise lotwise
[ -d /opt/lotwise/venv ] || sudo -u lotwise python3 -m venv /opt/lotwise/venv
cat > /etc/cron.d/lotwise-backup <<'CRON'
# nightly Lotwise DB backup, keep 7 days
15 4 * * * lotwise pg_dump -Fc lotwise > /var/backups/lotwise/lotwise-$(date +\%a).dump 2>/dev/null
CRON
echo provisioned
