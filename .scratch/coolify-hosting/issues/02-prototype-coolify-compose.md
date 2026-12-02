# Prototype the Coolify compose, nginx config, and backup sidecar

Type: prototype
Status: resolved
Blocked by: 01

## Question

What is the smallest concrete `compose.coolify.yml`, Coolify-specific nginx config, and `backup` sidecar image that deploys CODA on the existing non-production Coolify v4 stack, auto-fills the four required variables, and exposes a named container for scheduled tasks?

## Produce

- `compose.coolify.yml` (rough, not merged): `django`, `postgres`, `nginx`, `backup`; no `env_file`; no host `ports:`; named volumes; `build:` contexts reused from the existing Dockerfiles.
- A Coolify-only nginx config (separate file or build arg) adding `/media/`, `client_max_body_size`, and `proxy_set_header X-Forwarded-Proto $http_x_forwarded_proto`.
- `dockerfiles/production/backup/Dockerfile`: `postgres:${POSTGRES_VERSION}` + `restic`, idle command; no ports.
- Exact magic-variable expressions for `POSTGRES_PASSWORD`, `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`.
- The live `docker ps` container name for the backup sidecar and the scheduled-task `container` value.

## Verify on the live stack

Deploy, then `docker exec` the containers and record `printenv` for the magic variables. Change the domain and redeploy; record whether `SERVICE_FQDN_NGINX` and `SERVICE_URL_NGINX` stay correct. Confirm the app logs in over HTTPS and that `/media/` is served. Link the artifact and findings here; do not commit the prototype to a production branch.

## Artifact

Throwaway prototype branch: [`prototype/coolify-hosting`](https://github.com/coda-oa/coda/tree/prototype/coolify-hosting). The deployable prototype commit is `bb456c92`; tracker docs follow on the same branch. The backup service maps `s3.coda-coolify.orb.local` to `host-gateway` so restic reaches Traefik from inside the OrbStack Docker bridge.

**Artifact pointer:** the deployable prototype files (`compose.coolify.yml`, `nginx/`, `backup/`) are unchanged since `bb456c92`. Later commits on this branch only add `.scratch/coolify-hosting/` tracker docs. Cite `bb456c92` for deployment, not the tracker head.

**Environment-specific:** that `extra_hosts` mapping is only for the OrbStack prototype. Ticket 09 must not copy it into the production spec; a real deployment uses an external S3 endpoint.

Bridge-container evidence: direct DNS resolves to `fd07::`/`192.168.138.5`, but `http://s3.coda-coolify.orb.local` times out from the bridge; with `extra_hosts: host-gateway`, the same request reaches Traefik and returns Garage's 403. `host-gateway` is necessary for the backup leg on OrbStack.

- [`prototype/README.md`](https://github.com/coda-oa/coda/blob/prototype/coolify-hosting/.scratch/coolify-hosting/prototype/README.md)
- [`compose.coolify.yml`](https://github.com/coda-oa/coda/blob/prototype/coolify-hosting/.scratch/coolify-hosting/prototype/compose.coolify.yml) — django, postgres, nginx, backup; no `env_file`, no host ports.
- [`nginx/coolify.conf`](https://github.com/coda-oa/coda/blob/prototype/coolify-hosting/.scratch/coolify-hosting/prototype/nginx/coolify.conf) — `/media/`, static alias, forwards incoming `X-Forwarded-Proto`.
- [`backup/Dockerfile`](https://github.com/coda-oa/coda/blob/prototype/coolify-hosting/.scratch/coolify-hosting/prototype/backup/Dockerfile) — `postgres:${POSTGRES_VERSION}` + restic 0.18.0.
- [`backup/backup.sh`](https://github.com/coda-oa/coda/blob/prototype/coolify-hosting/.scratch/coolify-hosting/prototype/backup/backup.sh) — `pg_dump -Fc` through `restic backup --stdin-from-command`.

## Local checks already run

- `docker compose config` with dummy env: valid; django build context resolves to the repo root after fixing `../..` → `../../..`.
- Backup image builds from `postgres:17-alpine`; restic `0.18.0-r7` installs from Alpine community; `pg_dump` present.
- Nginx image builds; `nginx -t` passes.
- Disposable smoke test: postgres container, idle sidecar, `docker exec backup.sh`, snapshot `ad95fdb4` saved with tag `coda-db` and path `/coda-20261202T153439Z.dump`; `restic ls latest` lists the dump.
- Disposable pipeline check: `restic backup --stdin-from-command --stdin-filename … -- pg_dump -Fc` produced a dump whose first bytes are `50 47 44 4d 50` (`PGDMP`), confirming a valid PostgreSQL custom-format archive.
- Disposable resources are removed after each run; verified no `coda-proto-*` containers, networks, or volumes remain.

## Live deployment (OrbStack, Coolify v4.7.10)

- Deployed from `prototype/coolify-hosting` at `bb456c92`.
- Coolify Base Directory `/.scratch/coolify-hosting/prototype`, Compose Location `/compose.coolify.yml`; build contexts resolved correctly.
- Containers `django-*`, `postgres-*`, `nginx-*`, `backup-*` are up.
- Auto-fill verified:
  - `SERVICE_FQDN_NGINX=coda-coolify.orb.local`
  - `SERVICE_URL_NGINX=http://coda-coolify.orb.local`
  - `DJANGO_ALLOWED_HOSTS=coda-coolify.orb.local,localhost,127.0.0.1`
  - `DJANGO_CSRF_TRUSTED_ORIGINS=http://coda-coolify.orb.local`
  - `DJANGO_SECRET_KEY` length `88`
  - `POSTGRES_PASSWORD` length `64`
- Backup: live `backup.sh` created snapshot `c156a730` tagged `coda-db`; `extra_hosts` resolves the S3 domain to `10.0.0.1`.
- Static `/static/assets/coda-logo.svg` returns `200`; media probe returns `200`.
- HTTP root returns `301 → https://…` because `DJANGO_SECURE_SSL_REDIRECT=true`; HTTPS returns `503` because `.orb.local` has no TLS route. Set `DJANGO_SECURE_SSL_REDIRECT=false` for the HTTP prototype.
- Secure cookies still block browser login over HTTP.
- Live backup container: `backup-ma6ocl8q84wawbqqmvgg5f5u-20261202T164942` (dynamic; scheduled tasks must use the current name).
- **Redeploy risk:** container names include a deploy timestamp (`…-20261202T164942`). `ScheduledTaskJob` requires the task's `container` field; an exact timestamped name will break on the next deploy. Its prefix check is `str_starts_with($containerName, $task->container.'-'.$resource->uuid)`, so entering the service name `backup` may survive redeploys. Test both: create a task, **Execute now**, redeploy, then **Execute now** again; record whether it runs or is skipped/fails.
- Media probe removed after the check; `/media/probe.txt` now returns `404`.

## Live checklist (results; one deferral)

Live target version: **v4.7.10**.

Target environment: OrbStack VM `coda-coolify.orb.local`.

- Coolify dashboard: `http://coda-coolify.orb.local:8000` (host 8000 → container 8080).
- Traefik/coolify-proxy owns VM ports 80/443.
- OrbStack wildcard DNS resolves `*.coda-coolify.orb.local` to the VM; no `/etc/hosts` entry is needed.
- Garage is already routed: `http://s3.coda-coolify.orb.local` → 3900 (S3 API), `http://s3-web.coda-coolify.orb.local` → 3902, `http://s3-admin.coda-coolify.orb.local` → 3903. These are HTTP-only routers.
- **Blocker found:** the Garage domains are currently configured with `https://` in Coolify. The HTTP routers therefore redirect to HTTPS (`302`/`307`), and Let's Encrypt cannot issue for `.orb.local`, so `restic init` fails with `307 Temporary Redirect`. Set the Garage S3 domain to `http://` in Coolify (or install a local-CA certificate) before initializing restic.
- Attribution: direct `garage:3900` with `Host: s3.coda-coolify.orb.local` returns Garage's `403` XML; the same request via Traefik returns `302 Location: https://…`. The redirect is Traefik's `redirect-to-https` middleware on the HTTP router, **not** Garage's `root_domain`. Do not change Garage `root_domain`; fix the Coolify domain scheme.
- **Coolify base-directory constraint:** relative `build.context` paths resolve from the Application's Base Directory, not from the compose file directory. For this prototype set Base Directory to `/.scratch/coolify-hosting/prototype` and Docker Compose Location to `/compose.coolify.yml`. The final root-level compose uses Base Directory `/` with `context: .`.
- Local bucket `coda` and key `coda-restic` were created. Credentials are in `~/.config/coda-coolify/garage-restic.env` (mode 600, not committed). After the Garage S3 domain was changed to HTTP, `restic init` succeeded; repository `ecd722dd73` exists.
- `s3-web.coda-coolify.orb.local` returns `404` by design: it is Garage's static website endpoint, not a UI. Its config is `root_domain = ".web.garage.localhost"`, and no bucket has website access/index configured. Leave it out of the restic path; use `/garage` CLI or the admin API for management.
- `s3-admin.coda-coolify.orb.local` returns `400` without the admin token; it is an API, not a browser UI.
- `.orb.local` is not publicly resolvable, so Coolify/Let's Encrypt cannot issue certificates. Use `http://` for service domains.
- Production forces `SESSION_COOKIE_SECURE` and `CSRF_COOKIE_SECURE`, so browser login will fail over plain HTTP. Validate auto-fill/static/media/backup over HTTP. For login, either:
  - generate a local-CA certificate for `*.coda-coolify.orb.local`, upload it as a Coolify custom certificate, and trust the CA in the macOS keychain; or
  - descope browser login from this live round and verify it later on a real HTTPS domain.
- Restic can use `s3:http://s3.coda-coolify.orb.local/<bucket>` directly; TLS is not needed for the backup leg.

- Deploy the compose path on the existing non-production Coolify v4 Application; record the exact Coolify version.
- Record the exact `backup` container name and the scheduled-task `container` value.
- Record `secret_len`, `pg_password_len`, `DJANGO_ALLOWED_HOSTS`, and `DJANGO_CSRF_TRUSTED_ORIGINS`; do not print secret values.
- Verify `/static/` and `/media/` (done). HTTPS login deferred because secure cookies block HTTP on `.orb.local`.
- **Deferred:** changing the domain and confirming `SERVICE_FQDN_NGINX`/`SERVICE_URL_NGINX` regenerate rather than stay stale. Initial values were correct; the domain-change behavior was not measured.
- Create the backup/prune/check scheduled tasks and run Backup via **Execute now** (done). The repository was initialized before task creation, so no task-time `restic init` was needed.

## Answer

Resolved on 2026-12-02 on Coolify v4.7.10 / OrbStack.

The throwaway Compose Application deploys `django`, `postgres`, `nginx`, and `backup` from `prototype/coolify-hosting` at `bb456c92`, with Base Directory `/.scratch/coolify-hosting/prototype` and Compose Location `/compose.coolify.yml`.

Coolify auto-filled all four required values:

- `POSTGRES_PASSWORD` length `64`
- `DJANGO_SECRET_KEY` length `88`
- `DJANGO_ALLOWED_HOSTS=coda-coolify.orb.local,localhost,127.0.0.1`
- `DJANGO_CSRF_TRUSTED_ORIGINS=http://coda-coolify.orb.local`

Live verification:

- `/static/assets/coda-logo.svg` → `200`; `/media/probe.txt` → `200`, probe removed afterward.
- The `backup` sidecar's `extra_hosts` resolves `s3.coda-coolify.orb.local` to `host-gateway`; `backup.sh` wrote snapshot `c156a730` (manual) and `546a9889` (scheduled).
- The Check task completed with `no errors were found`.
- Scheduled tasks store `container=backup`. Backup/Check executions at `17:00:52` and `17:01:10` succeeded **after** the `16:53:39` redeploy, so the service-name prefix match survives a new timestamp. Use the service name, not the exact container name.
- The HTTP root serves the app (`302 → /login/`) after setting `DJANGO_SECURE_SSL_REDIRECT=false`.

Caveats carried forward:

- **Deferred measurement:** the initial `SERVICE_FQDN_NGINX`/`SERVICE_URL_NGINX` values were correct, but a domain change was not tested. Research note 01 records known `SERVICE_URL_*` stale-value bugs; ticket 04 must include an explicit domain-change verification or override.
- **Actual Backup schedule:** the stored task uses Coolify's named schedule `daily`, not the cron `0 2 * * *`. The spec should choose one intentionally; `daily` is the named equivalent.
- `.orb.local` is HTTP-only. Secure cookies still block browser login over HTTP; test login via a local-CA HTTPS certificate or a real HTTPS domain. This is an environment limitation, not a compose defect.
- The `extra_hosts` mapping for `s3.coda-coolify.orb.local` is OrbStack-only and must not enter the production spec.
- Garage `s3-web` is a static-website endpoint, not a UI; unrelated to backups.

