# Decide restic schedule, retention, and restore runbook

Type: grilling
Status: open
Blocked by: 03, 10

## Question

What schedule, retention policy, timeout, dump format, tags, and restore procedure should the spec prescribe for DB-only restic backups via Coolify scheduled tasks?

## Decide

- Backup frequency, prune frequency, and check frequency; cron strings and server timezone.
- Restic retention (`--keep-daily`, `--keep-weekly`, `--keep-monthly`) and whether prune runs after forget in the same task or separately.
- `pg_dump` format (`-Fc` custom vs plain SQL), filename/tag convention, and compression.
- Task timeout for each task; overlap behavior; failure notification and auto-disable expectations.
- Restore runbook: exact commands, scratch database first, `migrate --check`, cutover, and who runs it.
- What the operator sees in Coolify execution history and how to verify a backup succeeded.
