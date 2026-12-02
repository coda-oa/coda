# Restore drill on the prototype

Type: task
Status: resolved
Blocked by: 02

## Question

Can a restic snapshot of the prototype database be restored into a fresh database, and what exact commands, timings, and failure modes does that expose?

## Work

- Run the sidecar's backup command against the prototype database; confirm the snapshot appears in the S3-compatible repository.
- Restore into a scratch database using `restic dump` + `pg_restore`/`psql`; verify row counts and a Django `migrate --check`.
- Record exact commands, elapsed time, repository credential variables, and any version mismatch between the sidecar client and the postgres server.
- This unblocks ticket 05. HITL unless Coolify/SSH/S3 credentials are provided.

## Answer

Resolved on 2026-12-02 against the live prototype (Coolify 4.7.10 / OrbStack).

Snapshot used: `546a9889`, path `/coda-20261202T170052Z.dump` (latest; `c156a730` also exists).

Restore path:

1. In the backup sidecar: `restic dump latest /coda-20261202T170052Z.dump > /tmp/coda-restore.dump`.
2. `docker cp <backup>:/tmp/coda-restore.dump /tmp/coda-restore.dump`, then into the postgres container.
3. In postgres: `createdb -U django -O django coda_restore_test`; `pg_restore -U django -d coda_restore_test --clean --if-exists /tmp/coda-restore.dump`.
4. `DATABASE_URL=postgresql://…/coda_restore_test /opt/venv/bin/python /app/manage.py migrate --check`.
5. Drop the scratch database and remove the dump.

Results:

- `pg_restore` completed in ~1 second.
- Row counts matched: `journals_journal` 26188 live / 26188 restored; `django_migrations` 195 / 195; `fundingrequests_fundingrequest`, `invoices_invoice`, `institutions_institution`, and `contracts_contract` were 0 / 0 on this empty prototype DB.
- `migrate --check` exited 0 with the venv interpreter; the system Python lacks Django.
- Cleanup succeeded; no scratch DB or dump files remain.

Failure mode exposed:

- The backup sidecar intermittently lost TCP to postgres: `pg_isready` returned no response, and `psql`/`createdb` failed with `EADDRNOTAVAIL` at `10.0.4.3:5432`.
- ICMP ping worked, `django` could connect, and `/proc/net/tcp` showed ~16k `TIME_WAIT` sockets to postgres.
- Restarting the backup container and waiting for TIME_WAIT drain restored `psql`.
- Because `backup.sh` runs `pg_dump` from the sidecar, this can make scheduled backups unreliable. [Harden backup-sidecar to postgres connectivity](10-backup-connectivity.md) now blocks ticket 05.

The restore itself is proven; the backup transport is not yet trustworthy under repeated probes/redeploys.
