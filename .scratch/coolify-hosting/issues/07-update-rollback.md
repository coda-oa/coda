# Decide update, pre-deploy backup, and rollback procedure

Type: grilling
Status: open
Blocked by: 04, 05, 06

## Question

What is the operator procedure for updating a Coolify-hosted CODA — branch configuration, deploy trigger, pre-deploy backup, migration failure, and rollback — and what downtime/risk is accepted?

## Decide

- Configurable branch (default `stable`); manual deploy vs webhook auto-deploy.
- Whether a restic backup must run before every deploy; if yes, how the operator triggers the scheduled task before deploying, and what "good" looks like.
- `/start` runs `migrate`, fixture loading, `add_test_journals`, `collectstatic`, then gunicorn; a failed release can leave a half-migrated database. Coolify rollback redeploys code but does not reverse migrations. What is the recovery path?
- Build/version metadata from ticket 06; what the version banner and update check show.
- Accepted downtime for Compose deploys (no rolling updates).
- Rollback trigger: redeploy previous commit vs restore database; order of operations.
- Scheduled-task container names include deploy timestamps. Evidence from ticket 02: a task with `container=backup` executed successfully after a redeploy that changed the timestamp; use the service name, not the exact container. Confirm this stays true in the update runbook.
