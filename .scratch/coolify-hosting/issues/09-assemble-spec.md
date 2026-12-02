# Assemble the Coolify deployment spec and runbook

Type: task
Status: open
Blocked by: 04, 05, 06, 07, 08

## Question

What is the final decision-complete spec for deploying one CODA installation per customer as a Coolify v4 Compose Application, with Coolify-generated env vars, DB-only restic backups, and branch-configurable updates?

## Produce

- `compose.coolify.yml` reference and the exact env-var contract from ticket 04. The final compose lives at the repo root, uses Coolify Base Directory `/`, and uses `context: .`; no `../../..` paths.
- Coolify UI runbook: create Application, Git repo/branch, compose path, domain on `nginx:80`, volumes, scheduled tasks with exact commands/container/timeouts, first superuser.
- Backup/restore runbook from ticket 05 and update/rollback runbook from ticket 07.
- Explicit compatibility statement and checks from ticket 08.
- Known limitations: no rolling updates; media unbacked; `SERVICE_URL_*` caveat; secrets live in Coolify's database; `.env` injected into every service.
- Do **not** carry the prototype-only OrbStack `extra_hosts` mapping for `s3.coda-coolify.orb.local` into the production spec; a real deployment uses an external S3 endpoint.
- No implementation: this ticket writes the spec, not the production commit.
