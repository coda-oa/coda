# PROTOTYPE — Coolify compose for CODA

Throwaway artifact for [Prototype the Coolify compose, nginx config, and backup sidecar](../issues/02-prototype-coolify-compose.md). Do not merge as-is.

It answers: can a Coolify Compose Application from this Git repo auto-fill the four required variables, run restic backups from an idle sidecar via scheduled tasks, keep the existing nginx/static/media layout, and expose a targetable backup container?

## Files

- `compose.coolify.yml` — four services, no `env_file`, no host `ports:`.
- `nginx/Dockerfile` + `nginx/coolify.conf` — adds `/media/` and forwards `X-Forwarded-Proto`.
- `backup/Dockerfile` — `postgres:${POSTGRES_VERSION}` + `restic`, idle command.
- `backup/*.sh` — backup, prune, check commands for Coolify scheduled tasks.

Build contexts assume the compose file stays at this path. The final spec moves it to the repo root and changes `context` back to `.`.

## Environment contract under test

| Variable | Expression | Service |
|---|---|---|
| `POSTGRES_PASSWORD` | `${SERVICE_PASSWORD_64_POSTGRES}` | postgres, django, backup |
| `DJANGO_SECRET_KEY` | `${SERVICE_REALBASE64_64_DJANGO}` | django |
| `DJANGO_ALLOWED_HOSTS` | `${SERVICE_FQDN_NGINX},localhost,127.0.0.1` | django |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | `${SERVICE_URL_NGINX}` | django |
| `RESTIC_REPOSITORY` | operator-supplied | backup |
| `RESTIC_PASSWORD` | operator-supplied | backup |

`POSTGRES_USER`, `POSTGRES_DB`, `POSTGRES_PORT`, and `POSTGRES_VERSION` default to the current manual values. `DJANGO_SECURE_SSL_REDIRECT` defaults to `true`; use an HTTPS domain, because production forces secure session/CSRF cookies.

## Deploy on the existing non-production Coolify v4 stack

1. Create a Coolify **Application** from `coda-oa/coda` with the `dockercompose` build pack.
2. Set the compose path to `.scratch/coolify-hosting/prototype/compose.coolify.yml`; choose a disposable branch.
3. Add an `https://` domain to the **nginx** service, internal port `80`.
4. Set `RESTIC_REPOSITORY`, `RESTIC_PASSWORD`, and S3 `AWS_*` credentials. Keep the restic password outside git.
5. Deploy. Record the exact Coolify version.
6. Initialize the restic repository once, after the `backup` container is running:

   ```sh
   docker exec <backup-container> restic init
   ```

   `restic backup` does not initialize the repository; without this, the backup task fails. Save `RESTIC_PASSWORD`; it is required for every restore.

## Record on the ticket

Run these without printing secrets:

```sh
docker ps --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}'

docker exec <django-container> sh -lc '
  printf "secret_len=%s\n" "$(printf %s "$DJANGO_SECRET_KEY" | wc -c)"
  printf "hosts=%s\n" "$DJANGO_ALLOWED_HOSTS"
  printf "origins=%s\n" "$DJANGO_CSRF_TRUSTED_ORIGINS"
'

docker exec <postgres-container> sh -lc '
  printf "pg_password_len=%s\n" "$(printf %s "$POSTGRES_PASSWORD" | wc -c)"
'

docker exec <backup-container> sh -lc '
  printf "repo=%s\n" "$RESTIC_REPOSITORY"
  restic snapshots
'
```

Record:

- exact Coolify version;
- exact `backup` container name (`docker ps`), because scheduled-task matching is exact and names embed the project/uuid;
- `secret_len` (expect ~88 for `SERVICE_REALBASE64_64_*`) and `pg_password_len` (expect 64);
- `hosts` and `origins` values; they must be host-only and scheme+host respectively;
- whether `/static/` and `/media/` load over HTTPS;
- whether login works (secure cookies require HTTPS);
- after changing the domain and redeploying, whether `SERVICE_FQDN_NGINX` and `SERVICE_URL_NGINX` track the new domain or stay stale.

Media probe:

```sh
docker exec <django-container> sh -c 'mkdir -p /app/src/coda/apps/media && echo ok > /app/src/coda/apps/media/probe.txt'
curl -fsS https://<domain>/media/probe.txt
```

## Scheduled tasks

Create on the **backup** component, target the exact container name above:

| Task | Command | Schedule | Timeout |
|---|---|---|---|
| Backup | `backup.sh` | `0 2 * * *` | 3600 |
| Prune | `prune.sh` | `0 3 * * 0` | 3600 |
| Check | `check.sh` | `0 4 1 * *` | 3600 |

Use **Execute now** for the backup, then confirm a snapshot with `restic snapshots` and a `success` row in execution history. These schedule/retention values are provisional; ticket 05 decides them.

## Known caveats

- On OrbStack, use `RESTIC_REPOSITORY=s3:http://s3.coda-coolify.orb.local/<bucket>`, not HTTPS. The domain is HTTP-only and Docker bridge DNS resolves it to an unreachable IPv6 address, so the `backup` service maps it to `host-gateway`; Traefik then routes by Host.
- Coolify appends its `.env` to every service, so the postgres password and restic credentials are present in every container. This is platform behavior.
- A stopped backup container makes a scheduled run silently `Skipped`; keep the sidecar running.
- `SERVICE_URL_*` has known stale-value bugs; record the observed values after a domain change.
- Compose Applications have no rolling updates; expect a short gap per redeploy.
- The restic repository password is not recoverable from restic; store it alongside the repository credentials.
