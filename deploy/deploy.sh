#!/usr/bin/env bash
# Deploy a Lotwise build from this Mac to the shared e2-micro under /lotwise/.
#   deploy/deploy.sh <app dir> <local db name> <stage>
#   e.g. deploy/deploy.sh lotwise/app-skeleton lotwise_skeleton skeleton
#   CODE_ONLY=1 deploy/deploy.sh lotwise/final lotwise draft1   -> ship code + web only; the VM database is left untouched
# Run the capacity gate (e2Gate) BEFORE this script and the soak + register (e2Soak, e2Register) after it.
set -euo pipefail
ROOT=/Users/aganguli/Desktop/WebAppDev
APP="$ROOT/${1:?app dir}"
LOCALDB="${2:?local db}"
STAGE="${3:-skeleton}"
VM=basic-test-web; ZONE=us-east1-b; PROJECT=rc-connect-page
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

echo "== build web"
(cd "$APP/web" && npx vite build >/dev/null)

CODE_ONLY="${CODE_ONLY:-0}"
if [ "$CODE_ONLY" = "1" ]; then
  echo "== CODE_ONLY: keeping the VM database"
  : > "$WORK/lotwise.dump"
else
  echo "== dump local db $LOCALDB (REPLACES the VM database)"
  /opt/homebrew/opt/postgresql@15/bin/pg_dump -Fc --no-owner --no-privileges "$LOCALDB" > "$WORK/lotwise.dump"
fi

echo "== package app"
COPYFILE_DISABLE=1 tar --no-xattrs -C "$APP" --exclude='.venv' --exclude='.cache' --exclude='__pycache__' --exclude='node_modules' --exclude='api/.env' \
    -czf "$WORK/app.tgz" api web/dist db models pipelines deploy README.md 2>/dev/null || \
COPYFILE_DISABLE=1 tar --no-xattrs -C "$APP" --exclude='.venv' --exclude='.cache' --exclude='__pycache__' --exclude='node_modules' --exclude='api/.env' \
    -czf "$WORK/app.tgz" api web/dist db deploy

echo "== render VM env (only the keys the app uses; values never printed)"
python3 - "$ROOT/.env" "$WORK/lotwise.env" "$STAGE" <<'PY'
import sys, os
src, dst, stage = sys.argv[1:4]
env = {}
for line in open(src):
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1); env[k.strip()] = v.strip().strip('"').strip("'")
keep = {k: env.get(k, "") for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "SOCRATA_APP_TOKEN")}
keep.update({"LOTWISE_DATABASE_URL": "postgresql:///lotwise", "LOTWISE_COOKIE_SECURE": "1", "LOTWISE_BASE_PATH": "/lotwise",
             "LOTWISE_STAGE": stage})
fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    f.writelines(f"{k}={v}\n" for k, v in keep.items())
missing = [k for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "SOCRATA_APP_TOKEN") if not keep[k]]
print("env keys missing:", missing or "none")
PY

echo "== copy to VM"
cp "$APP/deploy/"{provision.sh,postgres-lotwise.conf,lotwise-api.service,nginx-lotwise.conf} "$WORK/"
gcloud compute ssh "$VM" --zone "$ZONE" --project "$PROJECT" --command 'rm -rf /tmp/lotwise-deploy && mkdir -p /tmp/lotwise-deploy' >/dev/null
gcloud compute scp --zone "$ZONE" --project "$PROJECT" "$WORK"/{app.tgz,lotwise.dump,lotwise.env,provision.sh,postgres-lotwise.conf,lotwise-api.service,nginx-lotwise.conf} "$VM":/tmp/lotwise-deploy/ >/dev/null

echo "== install on VM"
gcloud compute ssh "$VM" --zone "$ZONE" --project "$PROJECT" --command 'set -e
D=/tmp/lotwise-deploy
sudo bash $D/provision.sh
sudo rm -rf /opt/lotwise/app.new && sudo mkdir -p /opt/lotwise/app.new && sudo tar -xzf $D/app.tgz -C /opt/lotwise/app.new
sudo rm -rf /opt/lotwise/app.prev; [ -d /opt/lotwise/app ] && sudo mv /opt/lotwise/app /opt/lotwise/app.prev; sudo mv /opt/lotwise/app.new /opt/lotwise/app
sudo chown -R lotwise:lotwise /opt/lotwise/app && sudo chmod -R o+rX /opt/lotwise/app/web
sudo -u lotwise /opt/lotwise/venv/bin/pip install -q --upgrade pip
sudo -u lotwise /opt/lotwise/venv/bin/pip install -q -r /opt/lotwise/app/api/requirements.txt
sudo install -m 600 -o lotwise -g lotwise $D/lotwise.env /opt/lotwise/.env
sudo systemctl stop lotwise-api 2>/dev/null || true
if [ -s $D/lotwise.dump ]; then
  sudo -u lotwise psql -q -d lotwise -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;" 2>/dev/null
  sudo -u lotwise pg_restore --no-owner --no-privileges -d lotwise $D/lotwise.dump
fi
sudo install -m 644 $D/lotwise-api.service /etc/systemd/system/lotwise-api.service
sudo mkdir -p /etc/nginx/e2-locations && sudo install -m 644 $D/nginx-lotwise.conf /etc/nginx/e2-locations/lotwise.conf
sudo chmod o+x /opt/lotwise
sudo nginx -t 2>&1 | tail -1 && sudo systemctl reload nginx
sudo systemctl daemon-reload && sudo systemctl enable --now lotwise-api >/dev/null 2>&1 && sudo systemctl restart lotwise-api
for k in $(seq 20); do sleep 3; curl -sf -m 3 http://127.0.0.1:8810/api/health && break; done || true; echo
sudo rm -rf $D'
echo "== deployed $STAGE"
