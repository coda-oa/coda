# Map: CODA on Coolify

## Destination

A decision-complete spec, plus a rough prototype, for running one CODA installation per customer as a Coolify v4 Compose Application from this repository: `compose.coolify.yml` with Coolify-generated secrets and host/origin values, DB-only restic backups via Coolify scheduled tasks, and branch-configurable updates. Existing manual workflows stay behaviorally untouched. Implementation is a separate effort.

## Notes

**Vocabulary**

- **Coolify Application** — Git-backed Coolify resource using the `dockercompose` build pack. Branches, webhooks, scheduled tasks, per-container task targeting.
- **Coolify Service** — a Docker Compose resource pasted into Coolify. No Git update automation. Not used here.
- **Stack** — the single Application containing `django`, `postgres`, `nginx`, and `backup`.
- **Backup sidecar** — the idle `backup` container that Coolify scheduled tasks `docker exec` into.

**Tracker** — local Markdown under `.scratch/coolify-hosting/`.

**Skills** — `grilling` + `domain-modeling` for decision tickets; `prototype` for ticket 02; `research` for tickets 01 and 06.

**Standing decisions (charting, 2026-12-02)**

- Spec first with a rough prototype; implementation is a separate effort (Q1). The prototype artifacts live on the throwaway `prototype/coolify-hosting` branch, not on `develop`.
- One Coolify stack per installation/customer (Q2).
- Add a separate `compose.coolify.yml`; leave `compose.production.yml`, `.envs`, and `commands/*` behaviorally untouched. A shared refactor is allowed only if a ticket proves it non-breaking (Q3).
- Deploy as a Coolify Compose Application from Git, not a Docker Compose Service (Q7).
- Keep nginx. Coolify domain points at `nginx:80`; a Coolify-specific nginx config adds `/media/` and forwards incoming `X-Forwarded-Proto`; no host `ports:` (Q8).
- Restic covers the database only; media uploads remain unbacked (Q9).
- Dedicated idle `backup` sidecar built from `postgres:${POSTGRES_VERSION}` + `restic`; scheduled tasks target it (Q10).
- S3-compatible restic repository is the default; the environment contract must make swapping to SFTP/local easy (Q11).
- Target the latest stable Coolify v4 line; the existing non-production target reports v4.7.10 (Q12, Q13).
- Updates track a configurable branch (default `stable`), operator-triggered deploy by default; webhook auto-deploy is optional (Q5).
- Scope is deployment configuration only. Billing, SLA, monitoring, customer provisioning, and media backup are out (Q6).

**Verified platform constraints**

Detail and citations: [Coolify v4 platform constraints](issues/01-coolify-platform-constraints.md) and the [research note](research/coolify-facts.md).

- Magic variables `SERVICE_<TYPE>_<ID>` work in Compose `environment` and `build.args`; `${VAR}` references become editable Coolify variables. Generated secrets persist across redeploys as resource `EnvironmentVariable` rows.
- `SERVICE_FQDN_<SERVICE>` is host-only; `SERVICE_URL_<SERVICE>` is scheme+host. `SERVICE_URL_*` has known stale-value bugs; verify on the live stack and keep an explicit override.
- Coolify appends its `.env` to every Compose service, so every stack variable is present in every container.
- Scheduled tasks `docker exec` into an already-running container. The command must exist in the image. A stopped resource is silently `Skipped`. Timeout is 60–36000 s; overlapping runs are dropped; tasks auto-disable after repeated failures.
- A Compose Application can target any running compose container by exact name, but the task's `container` field is required when more than one container exists. Container names embed the project/uuid.
- Compose Applications have no rolling updates; deploys are `docker compose up -d`, so a brief per-service gap is expected.
- Coolify's built-in database backup is DB-only and cannot cover media or Compose volumes. There is no official restic guidance.

**Risks to keep visible**

- `commands/backups.sh` remains the manual DB backup; the Coolify path does not replace it.
- The existing manual nginx config does not serve `/media/`; the Coolify config adds it. Do not change the manual workflow for this.
- Coolify-generated secrets exist only in Coolify's database; losing that database loses the secrets. Instance backup is operator responsibility.
- A failed `/start` can leave a half-migrated database; Coolify rollback redeploys code but does not reverse migrations.
- The prototype's `extra_hosts` mapping for `s3.coda-coolify.orb.local` is OrbStack-only. The production spec must not carry it; external S3 uses its own endpoint.
- Scheduled tasks: task stored `container=backup` survived a redeploy and executed successfully. Use the service name, not the timestamped container; exact names remain fragile.
- Backup transport risk: the backup sidecar intermittently lost TCP to postgres with `EADDRNOTAVAIL`/TIME_WAIT buildup. Restart or drain restored it, but `pg_dump` from the sidecar is not yet trustworthy under repeated probes/redeploys; [Harden backup-sidecar to postgres connectivity](issues/10-backup-connectivity.md) blocks the backup policy.

## Decisions so far

- [Coolify v4 platform constraints](issues/01-coolify-platform-constraints.md): verified magic variables, env injection, scheduled-task semantics, proxy/routing, and backup limits; detail in the [research note](research/coolify-facts.md).
- [Prototype the Coolify compose, nginx config, and backup sidecar](issues/02-prototype-coolify-compose.md): a Compose Application deploys with all four variables auto-filled; the `backup` sidecar backs up to Garage through `host-gateway`; scheduled tasks survive redeploys when the task targets the service name `backup`. HTTP login remains blocked by secure cookies on `.orb.local`; domain-change staleness is deferred to ticket 04.
- [Restore drill on the prototype](issues/03-restore-drill.md): snapshot `546a9889` restored into a scratch DB in ~1s; key row counts matched and `migrate --check` passed. Restore is proven via `restic dump` + `pg_restore`; the backup sidecar's intermittent postgres TCP failure is now [a blocking research ticket](issues/10-backup-connectivity.md).

## Not yet specified

- Whether the final spec ships a customer-facing deployment guide or an internal operator runbook; the runbook ticket sharpens this.
- Per-customer S3 bucket/prefix and credential naming convention; provisioning itself is out of scope.
- Recovery from a failed `/start` migration beyond restoring the database.
- Whether a Coolify healthcheck should gate deploys; Compose `up` does not wait for health in current source, and Traefik behavior for Compose healthchecks is undocumented.
- Whether the `/media/` alias should eventually be shared with the manual production nginx config or stay Coolify-only.

## Out of scope

- Media/uploads backup: Q9 chose DB-only; `media_volume` stays unbacked.
- Billing, SLA, monitoring, customer provisioning, and a multi-tenant control plane (Q6).
- Changing or retiring `compose.production.yml`, `.envs`, or `commands/*` (Q3).
- Coolify instance backup/restore and Coolify upgrades (operator responsibility).
- Media-serving changes to the manual production stack; the `/media/` alias is Coolify-only (Q8).
