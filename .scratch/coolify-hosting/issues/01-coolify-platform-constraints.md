# Coolify v4 platform constraints

Type: research
Status: resolved

## Question

What does Coolify v4 actually do for magic environment variables, Compose env injection, scheduled tasks, domain routing, updates, and backups, and which behaviors are version-dependent?

## Answer

Resolved by a fresh-context research agent on 2026-12-02. Full findings, citations, and open/uncertain items: [research note](../research/coolify-facts.md).

Key answers:

- Magic variables `SERVICE_<TYPE>_<ID>` work in Compose `environment` and `build.args`; `${VAR}` references become editable Coolify variables. Generated secrets persist across redeploys as resource `EnvironmentVariable` rows.
- `SERVICE_FQDN_<SERVICE>` is host-only (`host`, optional path); `SERVICE_URL_<SERVICE>` is scheme+host. `SERVICE_URL_*` has known stale/divergence bugs; verify on the live stack.
- Coolify appends its `.env` to every Compose service, so every stack variable is present in every container. This is broader than vanilla Compose.
- Scheduled tasks `docker exec` into an already-running container. The command must exist in the image. A stopped resource is silently `Skipped`. Timeout is 60–36000 s. Per-task overlap is dropped. Tasks auto-disable after 10 consecutive failures.
- A Compose Application (`build_pack=dockercompose`) can target any running compose container by exact name; the task's `container` field is required when more than one container exists.
- Compose Applications have no rolling updates; deploys are `docker compose up -d`, so a brief per-service gap is expected.
- Coolify's built-in database backup is DB-only and cannot cover media or Compose volumes. There is no official restic guidance.
- Target the latest stable Coolify v4 line and record the exact version on the prototype because these behaviors changed across v4 betas.

## Consequences for this map

- The backup sidecar is targetable; container names embed the project/uuid, so ticket 02 must record the real name.
- `DJANGO_ALLOWED_HOSTS` should use `SERVICE_FQDN_NGINX`; `DJANGO_CSRF_TRUSTED_ORIGINS` should use `SERVICE_URL_NGINX`, with an explicit override documented for stale-value bugs.
- The nginx layer must forward the incoming `X-Forwarded-Proto`; setting `$scheme` would report `http` behind Coolify TLS.
