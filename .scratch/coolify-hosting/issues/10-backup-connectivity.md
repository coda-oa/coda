# Harden backup-sidecar to postgres connectivity

Type: research
Status: open

## Question

Why does the backup sidecar intermittently fail to reach `postgres` over TCP with `EADDRNOTAVAIL` after repeated probes or redeploys, and what deployment change makes `backup.sh` (pg_dump from the sidecar) reliable under Coolify scheduled tasks?

## Evidence from ticket 03

- `pg_isready -h postgres` from the backup container returned `no response`.
- `psql`/`createdb` failed with `connection to server at "postgres" (10.0.4.3), port 5432 failed: Address not available`.
- ICMP ping between the containers succeeded; `django` could connect to `postgres` normally.
- `/proc/net/tcp` in the backup container showed ~16k sockets to `10.0.4.3:5432` in `TIME_WAIT`; the count later drained.
- Restarting the backup container restored connectivity briefly; waiting for TIME_WAIT drain also restored it.
- Restore was completed via `restic dump` + `docker cp` into the postgres container and `pg_restore` on the local socket, avoiding the broken path.

## Investigate

- Reproduce with repeated `pg_isready`/`psql`; capture `/proc/net/tcp`, ephemeral port range, Docker network endpoints, and container restart history.
- Determine whether this is OrbStack-specific, a Coolify network side effect, or the postgres base image in the backup sidecar.
- Compare options: run `pg_dump` inside the postgres container; keep the sidecar only for restic; add a DB healthcheck/restart policy; avoid the extra host-gateway mapping on the DB path; use a dedicated minimal client image.
- Acceptance: a backup path that survives a redeploy and repeated scheduled runs, with evidence from at least one forced failure.

## Blocking

This ticket blocks [Decide restic schedule, retention, and restore runbook](05-backup-policy.md) because the schedule is only meaningful if `backup.sh` reliably connects to postgres.
