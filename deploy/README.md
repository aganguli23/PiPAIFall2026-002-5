# Deploy notes
- `deploy.sh <app dir> <local db> <stage>` builds the web app, pg_dumps the LOCAL db and restores it on the VM (replacing
  the VM's data). Before redeploying, pull anything the team entered on the live admin:
  `gcloud compute ssh basic-test-web --zone us-east1-b --project rc-connect-page --command "sudo -u lotwise pg_dump -Fc lotwise" > /tmp/lotwise_live.dump`
  then restore into the local `lotwise` db (see models/README.md).
- Nightly VM backups: `/var/backups/lotwise` (cron from provision.sh).
- The VM env file holds only ANTHROPIC_API_KEY, OPENAI_API_KEY, SOCRATA_APP_TOKEN and LOTWISE_* settings (rendered from the
  master `WebAppDev/.env`, mode 600, values never printed).
