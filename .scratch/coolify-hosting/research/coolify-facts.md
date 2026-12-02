# Coolify v4 research note — hosting CODA on Coolify

**Scope:** self-hosted Coolify v4, Docker Compose workloads, as of 2026-12-02. Official docs now live under `https://coolify.io/docs` (the old `docs.coolify.io` host did not resolve during this research). Doc content describes roughly Coolify **4.7.x/4.8-era** behavior; source citations are from `coollabsio/coolify@main`. Where docs and source disagree, both are shown.

Legend: **[DOC]** official docs · **[SRC]** current source · **[ISSUE]** GitHub issue/discussion evidence · **[INF]** inference from code/docs, not directly stated.

---

## 1. Predefined / “magic” environment variables in Docker Compose

### 1.1 Exact names and generated shapes

Coolify recognises `SERVICE_<TYPE>_<ID>` names in a Compose definition. `<ID>` is a Compose service name for URL/FQDN variables, and an arbitrary single token for credentials/random values. [DOC: Docker Compose](https://coolify.io/docs/applications/builds/docker-compose#generated-stack-values) · [DOC: Service Compose](https://coolify.io/docs/services/configuration/docker-compose#all-magic-environment-variables)

| Pattern | Generated value | Size / note |
|---|---|---|
| `SERVICE_NAME_<SERVICE>` | The Compose service name | Created automatically for every Compose service; used to address the same deployment through a shared/predefined network |
| `SERVICE_URL_<SERVICE>` | URL **with scheme**, based on the configured wildcard/domain | No port in the base variable |
| `SERVICE_URL_<SERVICE>_<PORT>` | URL with scheme, routed to internal port | Port appended to the URL value |
| `SERVICE_FQDN_<SERVICE>` | Hostname **without scheme** | No port in the base variable |
| `SERVICE_FQDN_<SERVICE>_<PORT>` | Hostname without scheme, paired with the port-routed URL | Value is `host:port` |
| `SERVICE_USER_<ID>` | Random alphanumeric username | 16 chars |
| `SERVICE_LOWERCASEUSER_<ID>` | Random lowercase alphanumeric username | 16 chars |
| `SERVICE_PASSWORD_<ID>` | Random password, no symbols | 32 chars |
| `SERVICE_PASSWORD_64_<ID>` | Random password, no symbols | 64 chars |
| `SERVICE_PASSWORDWITHSYMBOLS_<ID>` | Random password with symbols | 32 chars |
| `SERVICE_PASSWORDWITHSYMBOLS_64_<ID>` | Random password with symbols | 64 chars |
| `SERVICE_BASE64_<ID>` / `SERVICE_BASE64_32_<ID>` | Random alphanumeric string — **not Base64** | 32 chars |
| `SERVICE_BASE64_64_<ID>` | Random alphanumeric string — **not Base64** | 64 chars |
| `SERVICE_BASE64_128_<ID>` | Random alphanumeric string — **not Base64** | 128 chars |
| `SERVICE_REALBASE64_<ID>` / `_32_` | Base64 encoding of random bytes | 32 random bytes before encoding |
| `SERVICE_REALBASE64_64_<ID>` | Base64 of random bytes | 64 random bytes |
| `SERVICE_REALBASE64_128_<ID>` | Base64 of random bytes | 128 random bytes |
| `SERVICE_HEX_32_<ID>` | Random hex | 32 chars |
| `SERVICE_HEX_64_<ID>` | Random hex | 64 chars |
| `SERVICE_HEX_128_<ID>` | Random hex | 128 chars |
| `SERVICE_SUPABASEANON_<ID>` | Supabase JWT, role `anon`, signed with `SERVICE_PASSWORD_JWT` | Only generated when `SERVICE_PASSWORD_JWT` exists |
| `SERVICE_SUPABASESERVICE_<ID>` | Supabase JWT, role `service_role` | Same condition |

Source: `generateEnvValue()` implements these exactly; `BASE64*` uses `Str::random()`, `REALBASE64*` uses `base64_encode(random_bytes())`, `HEX_*` uses `bin2hex(random_bytes())`. [SRC `bootstrap/helpers/shared.php`](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/shared.php#L2315-L2410)

**Naming rules (important):**
- Credential/random IDs must be **one token, no underscores**: `SERVICE_PASSWORD_DBPASSWORD`, not `SERVICE_PASSWORD_DB_PASSWORD`. [DOC](https://coolify.io/docs/applications/builds/docker-compose#naming-generated-variables)
- URL/FQDN names use the **normalized Compose service name**: `my-api` or `my.api` → `MY_API`; a final numeric segment is parsed as the internal port (`SERVICE_URL_API_3000`). [DOC](https://coolify.io/docs/services/configuration/docker-compose#underscores-in-variable-names)
- Example that works:
  ```yaml
  services:
    database:
      image: postgres:17
      environment:
        POSTGRES_USER: ${SERVICE_USER_POSTGRES}
        POSTGRES_PASSWORD: ${SERVICE_PASSWORD_64_POSTGRES}
    api:
      image: example/api:latest
      environment:
        DATABASE_USER: ${SERVICE_USER_POSTGRES}
        DATABASE_PASSWORD: ${SERVICE_PASSWORD_64_POSTGRES}
        DATABASE_URL: postgres://${SERVICE_USER_POSTGRES}:${SERVICE_PASSWORD_64_POSTGRES}@database:5432/app
        SESSION_SECRET: ${SERVICE_REALBASE64_64_API}
  ```
  The `DATABASE_URL` line works because substitution happens on the **Compose file value**, not inside a `.env` value.

### 1.2 What triggers auto-fill

There are three separate mechanisms:

1. **Ordinary `${VAR}` references** in Compose `environment:` / `build.args` values create editable Coolify variables. `${VAR:-default}`, `${VAR-default}`, `${VAR:?}`, `${VAR?}` are supported; `:?`/`?` block deployment while empty. Hard-coded values are passed to the container but do **not** become editable variables. [DOC](https://coolify.io/docs/applications/builds/docker-compose#environment-variables) [SRC `parser` detection](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/parsers.php#L2877-L2905)
2. **Magic references** `$SERVICE_*` / `${SERVICE_*}` in an `environment`/`build.args` value cause Coolify to generate the matching value. This includes references nested inside defaults, e.g. `${PUBLIC_API_URL:-${SERVICE_URL_API}/v1}`. [DOC](https://coolify.io/docs/applications/builds/docker-compose#generated-stack-values)
3. **Direct declarations** `SERVICE_FQDN_*` / `SERVICE_URL_*` as environment keys (with or without a value) create the domain pair and optionally set a path/port. A value beginning with `/` is treated as a **path**, e.g.:
   ```yaml
   services:
     api:
       environment:
         SERVICE_URL_API_3000: /v1
         PUBLIC_API_URL: ${SERVICE_URL_API_3000}
   ```
   [DOC](https://coolify.io/docs/applications/builds/docker-compose#generate-domains-for-services) [SRC](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/parsers.php#L2910-L3015)

**Does it only interpolate `${VAR}` inside the Compose file?** No. Two distinct scopes exist:

- **Compose interpolation:** Docker Compose itself interpolates `${VAR}` in the Compose file from the `.env` file Coolify writes. Coolify’s UI detection only scans `environment` and `build.args` values, so a variable used *only* in `command:` may not get a UI entry, even though Compose would interpolate it if present in `.env`. **[INF]** from the scanner code; verify per-Compose-field if you rely on it.
- **Runtime container environment:** current Coolify injects **all** resource variables into **every** Compose service by appending `env_file: - .env` to each service. This is broader than vanilla Compose semantics and is a known complaint. [SRC `composeEnvFilesWithCoolifyEnv()`](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/parsers.php#L207-L218) · [ISSUE #8219](https://github.com/coollabsio/coolify/issues/8219) · [ISSUE #7655](https://github.com/coollabsio/coolify/issues/7655)

The issue shows the actual deployable result:
```yaml
services:
  gitlab-runner:
    environment: {...}
    env_file:
      - .env
```
and notes that the UI variable `DOCKER_HOST` appears in both containers even though it was declared only in one. This is current intended behavior, not a transient bug. [ISSUE #8219](https://github.com/coollabsio/coolify/issues/8219)

### 1.3 Persistence of generated secrets

Generated values are stored as **`EnvironmentVariable` rows on the resource** (Service or Application), and are written into `.env` on every deployment. [SRC `serviceParser()`](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/parsers.php#L2726-L3120) · [SRC `Service::saveComposeConfigs()`](https://github.com/coollabsio/coolify/blob/main/app/Models/Service.php#L1695-L1755)

- Passwords/random values: created with `firstOrCreate(...)`, so a redeploy **does not rotate** them; the same stored value is reused. [SRC](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/parsers.php#L3021-L3120)
- URL/FQDN values: created with `updateOrCreate(...)` from domain configuration, so they can be rewritten by parsing/domain changes. [SRC](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/parsers.php#L2963-L3015)
- Deleting the resource deletes the variables; cloning a Service replicates its environment variables (including generated secrets). [SRC `clone_service()`](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/services.php#L820-L980)
- They survive redeploys, but **not** loss of the Coolify database/volume unless you back up the Coolify instance. Coolify’s own instance backup is separate from resource backups. [DOC: Back up Coolify](https://coolify.io/docs/core/backup-and-recovery/instance-backup)
- Rotating a secret requires changing/deleting the variable and redeploying/recreating the container; the parser will not rotate it on its own.

### 1.4 Actual value shape of `SERVICE_FQDN_*` and `SERVICE_URL_*`

From the helper implementations:

```php
// SERVICE_URL base: scheme + host + optional path, no port
function getFqdnWithoutPort(string $fqdn): string {
    return $parts['scheme'].'://'.$parts['host'].$parts['path'];
}
// SERVICE_FQDN base: host + optional path, no scheme, no port
function getHostWithoutPort(string $fqdn): string {
    return $parts['host'].$parts['path'];
}
```
[SRC `bootstrap/helpers/shared.php`](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/shared.php#L867-L901)

So:

- `SERVICE_FQDN_WEB` → `app.example.com` (no scheme, no port)
- `SERVICE_FQDN_WEB_8000` → `app.example.com:8000`
- `SERVICE_URL_WEB` → `https://app.example.com` (base has no port, even when the domain form has an internal port)
- `SERVICE_URL_WEB_8000` → `https://app.example.com:8000`
- If the direct declaration’s value starts with `/v1`, the path is appended to the host/URL value. [DOC](https://coolify.io/docs/applications/builds/docker-compose#generate-domains-for-services)

Concrete real-world shape from a Coolify issue:
```env
SERVICE_URL_HATCHETLITE=http://hatchetlite-<id>.wildcard.example.test
SERVICE_FQDN_HATCHETLITE=hatchetlite-<id>.wildcard.example.test
SERVICE_URL_HATCHETLITE_8888=http://hatchetlite-<id>.wildcard.example.test:8888
SERVICE_FQDN_HATCHETLITE_8888=hatchetlite-<id>.wildcard.example.test:8888
```
[ISSUE #8912](https://github.com/coollabsio/coolify/issues/8912)

Scheme comes from the server’s **Wildcard Domain**; if none is configured, Coolify generates an `sslip.io` URL, which is **http only** (HTTPS on `sslip.io` fails due to Let’s Encrypt rate limits on the shared zone). [DOC: Domains](https://coolify.io/docs/core/networking/domains#use-sslipio-testing-domains) [SRC `generateUrl()`/`generateFqdn()`](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/shared.php#L1626-L1660)

**Is `SERVICE_URL_*` reliable?** Treat it as best-effort, not as the canonical public URL:

- Base (`SERVICE_URL_X`) and port-specific (`SERVICE_URL_X_PORT`) variables have historically diverged after a domain change: port-specific updated, base stayed on the old `sslip.io`/wildcard value. [ISSUE #8912](https://github.com/coollabsio/coolify/issues/8912) (confirmed bug, fixed then regressed)
- A 2026 report shows a Service regenerating `SERVICE_FQDN_*`/`SERVICE_URL_*` from the original `sslip.io` value on every deploy, ignoring the UI domain. [ISSUE #11924](https://github.com/coollabsio/coolify/issues/11924)
- Docs state Coolify manages URL/FQDN from domain configuration, but the code has multiple generation paths (parser vs `updateCompose()` vs deployment-payload domain sync), which explains the divergence. [DOC](https://coolify.io/docs/applications/builds/docker-compose#generate-domains-for-services) [SRC `updateCompose()`](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/services.php#L400-L560) [SRC application domain sync](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/parsers.php#L2311-L2330)

**[INF]** For production, prefer `SERVICE_FQDN_*` for hostnames and derive the scheme from the actual configured domain, or set explicit host/origin env vars. Always verify inside the container with `docker exec <container> printenv SERVICE_FQDN_WEB SERVICE_URL_WEB` after changing a domain.

### 1.5 Can `SERVICE_FQDN_X` be shared by multiple services?

Yes, as a **value**, with limits:

- Coolify stores one variable per complete name on the resource, and `SERVICE_FQDN_*`/`SERVICE_URL_*` are `updateOrCreate`d by key only. Referencing the same complete name from several services returns the same stored value. Docs state: “Reusing the same complete variable name returns the same stored value to every service in the resource.” [DOC](https://coolify.io/docs/applications/builds/docker-compose#generated-stack-values) [SRC](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/parsers.php#L2963-L3015)
- The generated **domain/route** is associated with the Compose service whose name matches `<ID>`; sharing the variable does not create a second proxy route. [DOC](https://coolify.io/docs/applications/builds/docker-compose#generate-domains-for-services)
- If two services both **declare** the same `SERVICE_FQDN_X` as a key, one declaration can be treated as a copied declaration and skipped (`isCopiedServiceUrlDeclaration`). Reference it as `${SERVICE_FQDN_X}` from the second service instead. [SRC](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/parsers.php#L2905-L2912)

---

## 2. Scheduled tasks

### 2.1 Execution model and available environment

A scheduled task runs a command **inside an already-running container** via `docker exec`, not as a host cron job:

```php
$execCommand = "docker exec <container> " . $task->containerCommand();
```
[SRC `ScheduledTaskJob.php`](https://github.com/coollabsio/coolify/blob/main/app/Jobs/ScheduledTaskJob.php)

- With **Run in a shell** on (default), it is `sh -c '<command>'`. Off: the command is split into arguments and executed directly (for distroless/scratch images without a shell). [DOC](https://coolify.io/docs/core/automation/scheduled-tasks/overview) [SRC `ScheduledTask::containerCommand()`](https://github.com/coollabsio/coolify/blob/main/app/Models/ScheduledTask.php)
- **Environment variables available:** the container’s own environment — image `ENV`, Compose `environment`, Compose `env_file`, and (in current Coolify) the Coolify `.env` injected via `env_file: .env`. There are no task-specific variables, and host/SSH environment is not passed. `COOLIFY_*` and `SERVICE_NAME_*` are present if they were injected into that container. [SRC injection](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/parsers.php#L3847-L3860) [ISSUE #8219](https://github.com/coollabsio/coolify/issues/8219)
- **The command must exist in the image.** Coolify does not install it. A `restic`, `pg_dump`, or custom script must be in the container filesystem/PATH. [DOC](https://coolify.io/docs/core/automation/scheduled-tasks/create-a-task#before-you-create-a-task)
- For a Service with multiple components, select the Compose service/component name (e.g. `mysql`); with more than one container and no selection, the run fails. For an Application, a single-container app runs in the serving container; during a rolling update this is the old container until the new one is healthy. [DOC](https://coolify.io/docs/applications/operations/scheduled-tasks#application-specific-behavior) [SRC container discovery](https://github.com/coollabsio/coolify/blob/main/app/Jobs/ScheduledTaskJob.php)

### 2.2 Schedule, timezone, timeout, concurrency

| Concern | Behavior |
|---|---|
| Cron format | Five fields: `minute hour day-of-month month day-of-week`. Supports `* , - /`, month/weekday names, `?`, `L`, `W`, `#`, and named schedules (`every_minute`, `hourly`, `daily`, `weekly`, `monthly`, `yearly`). `@every_minute` is **not** supported. [DOC Cron](https://coolify.io/docs/core/automation/cron-syntax) |
| Dispatcher | Each schedule type (tasks, DB backups, volume backups, Docker cleanup) has its own process that checks due work **every minute**; a busy queue does not block other types. [DOC](https://coolify.io/docs/core/automation/scheduled-tasks/overview) |
| Timezone | The server timezone configured for the server that runs the resource. Fixed-time schedules run once when DST repeats an hour. [DOC](https://coolify.io/docs/core/automation/scheduled-tasks/overview) [SRC `getServerTimezone()`](https://github.com/coollabsio/coolify/blob/main/app/Jobs/ScheduledTaskJob.php) |
| Timeout | Dashboard accepts **60–36000 seconds**, default **300**. The job’s worker timeout is task timeout + 120 s; the remote command is given the task timeout. [DOC](https://coolify.io/docs/applications/operations/scheduled-tasks#application-specific-behavior) [SRC](https://github.com/coollabsio/coolify/blob/main/app/Jobs/ScheduledTaskJob.php) |
| Overlap / concurrency | Per-task lock, expiry = task timeout + 300 s. If the same task already holds its lock, the overlapping run is **dropped silently** — no retry, no history row — including **Execute now**. Different tasks can run concurrently; SSH multiplexing is disabled for task execs. [DOC](https://coolify.io/docs/core/automation/scheduled-tasks/execution-history) [SRC middleware](https://github.com/coollabsio/coolify/blob/main/app/Jobs/ScheduledTaskJob.php) |
| Attempts | `tries = 3`, `maxExceptions = 1`; a second attempt after a worker death fails with “not run again late” rather than re-running the command. [SRC](https://github.com/coollabsio/coolify/blob/main/app/Jobs/ScheduledTaskJob.php) |
| Stopped/restarting container | If the resource has **no running container**, the run is recorded as **Skipped**; no notification, not counted as failure. If a named container cannot be found or exits non-zero/times out, the run fails. [DOC](https://coolify.io/docs/core/automation/scheduled-tasks/overview) [DOC execution history](https://coolify.io/docs/core/automation/scheduled-tasks/execution-history) |
| Logs | **Recent executions** keeps the 20 most recent runs with status, start/end/duration, captured stdout/stderr. Output is capped at 5 MB and truncated with a marker. Logs are downloadable and subject to env redaction. [DOC](https://coolify.io/docs/core/automation/scheduled-tasks/execution-history) [SRC `MAX_OUTPUT_SIZE_BYTES`](https://github.com/coollabsio/coolify/blob/main/app/Jobs/ScheduledTaskJob.php) |
| Failure handling | First failure notifies, then at most once a day. After 10 consecutive failures where the first is >24 h old, the task is auto-disabled. [DOC](https://coolify.io/docs/core/automation/scheduled-tasks/overview) [SRC `AUTO_DISABLE_AFTER_FAILURES`](https://github.com/coollabsio/coolify/blob/main/app/Models/ScheduledTask.php) |

**Practical consequence for CODA:** a `docker compose` redeploy that briefly stops the `web` or `db` container can cause a scheduled backup run to be **Skipped** without alerting. Design the backup schedule and timeout for that, or run restic from a long-lived sidecar container that stays up.

---

## 3. Docker Compose deployment lifecycle

### 3.1 Two different Compose resources

| Path | Resource | Compose source | Git automation |
|---|---|---|---|
| Git repo + **Docker Compose** build pack | Application | Repository file | Branch deploys, webhooks, previews |
| **Docker Compose Empty** | User-defined Service | Pasted into Coolify | No Git source, no branch/PR events |

[DOC](https://coolify.io/docs/applications/builds/docker-compose#create-the-docker-compose-resource)

For CODA-as-a-Service (magic vars + no repo), the second path is the relevant one; for CODA-as-an-Application from Git, the first.

### 3.2 Environment variable scope and `.env`

- **Services:** variables are **stack-level** (on the Service resource), not per component. Coolify writes them to `/data/coolify/services/<uuid>/.env` and runs Compose with that project directory. All services receive them via `env_file: .env` in current versions. [DOC](https://coolify.io/docs/services/configuration/environment-variables) [SRC `Service::saveComposeConfigs()`](https://github.com/coollabsio/coolify/blob/main/app/Models/Service.php#L1695-L1755) [ISSUE #8219](https://github.com/coollabsio/coolify/issues/8219)
- **Docker Compose Applications:** variables are **application-level**; previews have a separate preview value set. Coolify writes `.env` in the deployment directory and Compose loads it (and/or Coolify passes `--env-file`). [DOC env vars](https://coolify.io/docs/applications/configuration/environment-variables) [SRC compose start command](https://github.com/coollabsio/coolify/blob/main/app/Jobs/ApplicationDeploymentJob.php#L1399-L1403)
- **Runtime override:** Coolify appends its `.env` **after** user `env_file` entries, so Coolify values override repository env files. [DOC](https://coolify.io/docs/applications/builds/docker-compose#env-files-from-the-repository) [SRC `composeEnvFilesWithCoolifyEnv()`](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/parsers.php#L207-L218)

There is **no per-service environment UI** for a Compose stack; per-service values must be declared in the Compose `environment:` block. [DOC](https://coolify.io/docs/services/configuration/environment-variables#understand-the-source-of-a-variable)

### 3.3 Build vs prebuilt image, build args

- Compose services with `image:` are pulled; services with `build:` are built. Coolify’s service deployment pulls images for the stack (`docker compose ... pull --ignore-buildable`) and then `up -d --no-deps <service>`; application Compose deployments run `docker compose ... up --build -d` (or `up --build -d` after image pull). [SRC `DeployServiceApplication`](https://github.com/coollabsio/coolify/blob/main/app/Actions/Service/DeployServiceApplication.php) [SRC `start_by_compose_file()`](https://github.com/coollabsio/coolify/blob/main/app/Jobs/ApplicationDeploymentJob.php#L6157-L6200)
- Docker Image applications pull a tag/digest and do not build. [DOC Build model](https://coolify.io/docs/core/build-deployment-model)
- **Build args:** for Git Compose Applications, Coolify can inject application build variables as Docker `build.args` for services with `build:`. Default is **Inject build args automatically**; `SOURCE_COMMIT` is runtime-only by default to preserve cache, configurable under **Advanced > Build > Source commit availability**. Build secrets can use BuildKit secrets. [DOC](https://coolify.io/docs/applications/builds/docker-compose#application-build-arguments) [DOC Advanced](https://coolify.io/docs/applications/configuration/advanced#build-arguments)
- For Services, `build.args` values are parsed like `environment`; `${VAR}` references become Coolify variables, and native Compose build args still apply. [SRC parser merges `build.args`](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/parsers.php#L2800-L2830)

### 3.4 Persistent storage / named volumes

- Compose-owned volumes and binds are the source of truth. The Coolify storage page is **read-only** for Compose resources. [DOC](https://coolify.io/docs/applications/builds/docker-compose#storage) [DOC storage overview](https://coolify.io/docs/core/persistent-storage/storage-mounts/overview#where-mounts-are-configured)
- Managed named volumes are renamed/prefixed by Coolify (services use `{resource_uuid}_{slug}`); `external: true` volumes keep their declared Docker name. Bind sources resolve from the resource directory; file binds must exist or use `content:`/`is_directory`. [DOC](https://coolify.io/docs/applications/builds/docker-compose#storage) [SRC volume naming](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/parsers.php#L3400-L3520)
- Mounted data survives redeploys; unmounted container filesystem data does not. [DOC Build model](https://coolify.io/docs/core/build-deployment-model#what-persists-between-deployments)

### 3.5 Health checks

- Compose Applications and Services use **Compose `healthcheck`**; there is no standalone Coolify Healthcheck page for them. `exclude_from_hc: true` excludes a one-time/optional service from overall health. [DOC](https://coolify.io/docs/applications/builds/docker-compose#health-checks) [DOC health checks](https://coolify.io/docs/applications/configuration/health-checks#docker-compose)
- Compose deployment does **not** wait for health on `docker compose up` in current source (`up -d`, no `--wait`), so a healthcheck is a Docker runtime signal, not a deployment gate. [SRC](https://github.com/coollabsio/coolify/blob/main/app/Jobs/ApplicationDeploymentJob.php#L6157-L6200) **[INF]**
- Traefik health-based routing is documented for applications with Coolify-managed healthchecks; whether Compose `healthcheck` removes an unhealthy container from Traefik routing is **not clearly documented**. [DOC](https://coolify.io/docs/applications/configuration/health-checks) **[UNCERTAIN]**

### 3.6 Rollback / image retention

- **Applications** have **Rollback**: deploy an older retained image by commit/PR tag. “Images to keep” controls retention; a server-level setting can disable retention and override the app value. Registry-backed apps can also roll back to the last 10 successful commit images. Rollback does **not** reverse migrations or restore volumes. [DOC Rollbacks](https://coolify.io/docs/applications/deployments/rollbacks)
- Docker Compose **build services** get a commit-based image tag injected by the parser for rollback support. Whether the Rollback UI/API is fully supported for Compose Applications/Services is **not documented**; treat Compose rollback as “redeploy the previous git commit / image tag” rather than relying on the UI. [SRC image tag injection](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/parsers.php#L2594-L2615) **[UNCERTAIN]**

### 3.7 Auto-deploy, webhooks, branches, tags

- **Git integration** (GitHub App/GitLab): enable **Advanced > Deployment > Auto deploy = Deploy on push (webhooks)**; pushes to the configured branch deploy. [DOC](https://coolify.io/docs/applications/deployments/automatic-deployments)
- Manual provider webhook URL + secret for public/deploy-key repos. [DOC](https://coolify.io/docs/applications/deployments/automatic-deployments)
- **Deploy webhook** for CI:
  ```sh
  curl --fail --request POST "$COOLIFY_DEPLOY_WEBHOOK" \
    --header "Authorization: Bearer $COOLIFY_TOKEN"
  ```
  URL form: `https://coolify.example.com/api/v1/deploy?uuid=<resource-uuid>&force=false`; options include `uuid`, `tag`, `force`, `pr`, `docker_tag`, `cancel_previous`. A deploy-only token is enough. `GET` returns 405. [DOC Deploy webhooks](https://coolify.io/docs/core/automation/deploy-webhooks)
- **Branch/commit tracking:** applications store `git_branch` and `git_commit_sha`; deployments check out the selected branch (and can pin a commit SHA). Push webhooks only deploy the configured branch. There is **no first-class git-tag field**; the “tag” webhooks in Coolify are resource tags, not git tags. [SRC `Application.php`](https://github.com/coollabsio/coolify/blob/main/app/Models/Application.php#L62-L63) [DOC automatic deployments](https://coolify.io/docs/applications/deployments/automatic-deployments) [DISCUSSION #8450 “deploy git tag using webhook” unanswered](https://github.com/coollabsio/coolify/discussions/8450) **[UNCERTAIN]**

### 3.8 Zero-downtime behavior

Authoritative statement:

> “**Rolling updates are not supported for Docker Compose applications.** Docker Compose uses its own service reconciliation process instead of Coolify’s application-level rolling update sequence.”

[DOC Rolling Updates](https://coolify.io/docs/applications/deployments/rolling-updates)

Consequences:

- Coolify runs `docker compose up -d` / `up --build -d`; Compose stops and recreates changed containers. There can be a brief gap per recreated service. [SRC](https://github.com/coollabsio/coolify/blob/main/app/Jobs/ApplicationDeploymentJob.php#L1399-L1403)
- Coolify adds `stop_grace_period: 30s` (source constant `DEFAULT_STOP_GRACE_PERIOD_SECONDS = 30`) to Compose services unless the service sets one, so shutdown waits up to 30 s but does not eliminate the start gap. [SRC parser](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/parsers.php#L3820-L3850) [SRC constants](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/constants.php#L62-L63)
- Healthchecks, `depends_on`, and a readiness endpoint improve correctness but do **not** make Compose replacement zero-downtime. If CODA needs near-zero downtime, it needs application-level readiness/shutdown handling and possibly multiple replicas behind the proxy; Compose replicas are not managed by Coolify’s rolling path. [DOC](https://coolify.io/docs/applications/deployments/rolling-updates#what-the-application-must-handle) **[INF]**

---

## 4. Domain / proxy / TLS and Django host settings

### 4.1 How a Compose service is routed by domain

- For a Compose Application, add a domain with **Protocol**, **Domain**, optional internal **Port**, optional **Path**, and the receiving **Service**. For a Service, the domain is attached to the component. [DOC](https://coolify.io/docs/applications/configuration/general#domains) [DOC Compose](https://coolify.io/docs/applications/builds/docker-compose#configure-public-services)
- The domain port is the **container’s internal port**, not a published host port. Example: `https://app.example.com:3000` serves visitors on 443 and forwards to container port 3000. [DOC](https://coolify.io/docs/core/networking/domains#route-to-a-port-or-path)
- Coolify generates proxy labels/routes; the proxy (`coolify-proxy`, Traefik by default) joins the resource’s Docker network and forwards to the container port. [DOC networking](https://coolify.io/docs/core/networking-in-coolify)
- Path routes are prefix routes; Coolify strips the prefix by default. `https://host/api/users` reaches the app as `/users` unless **Advanced > Proxy > Keep paths as-is** is set. [DOC](https://coolify.io/docs/core/networking/domains#control-prefix-stripping)
- Publishing `ports:` bypasses proxy routing and can expose an internal service; Compose docs advise against it for HTTP services. [DOC](https://coolify.io/docs/applications/builds/docker-compose#compose-networking)

### 4.2 Is an app-level nginx needed?

**No, not for Coolify routing.** The Coolify proxy is the ingress; it forwards directly to the Compose service’s container port. The application must listen on `0.0.0.0` (not only `127.0.0.1`) and on the port the domain targets. [DOC](https://coolify.io/docs/applications/builds/docker-compose#troubleshoot-an-unavailable-domain) [DOC networking](https://coolify.io/docs/core/networking-in-coolify)

If your Compose stack already contains nginx (e.g. to serve static files or terminate mTLS), route the domain to the **nginx service’s** internal port instead; that is an application choice, not a Coolify requirement. **[INF]**

### 4.3 TLS

- Use an `https://` domain to let the integrated proxy obtain/renew certificates (Traefik ACME HTTP challenge by default). Ports 80/443 must reach the proxy, DNS must point to the server, and the domain must be configured on the resource. [DOC](https://coolify.io/docs/core/networking/domains#configure-https-and-redirects)
- Wildcard certificates require a DNS challenge; `sslip.io` generated domains are **http only**. [DOC](https://coolify.io/docs/core/networking/domains#use-generated-domains) [DOC](https://coolify.io/docs/core/networking/domains#use-sslipio-testing-domains)
- Current proxy image is **Traefik v3.8** (Caddy is an experimental alternative). Older installs may be on Traefik v2.x; proxy command names and behavior can differ. [SRC proxy config](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/proxy.php#L780-L860) [DOC proxy overview](https://coolify.io/docs/core/networking/proxy/overview)

### 4.4 `X-Forwarded-*` headers

Traefik **automatically adds** these when proxying:

| Property | Header |
|---|---|
| Client IP | `X-Forwarded-For`, `X-Real-Ip` |
| Host | `X-Forwarded-Host` |
| Port | `X-Forwarded-Port` |
| Protocol | `X-Forwarded-Proto` |
| Proxy hostname | `X-Forwarded-Server` |

[Traefik Headers docs](https://doc.traefik.io/traefik/reference/routing-configuration/http/middlewares/headers/)

Coolify’s default Traefik command does **not** configure `forwardedHeaders.trustedIPs` or `insecure`; it only appends user-specified custom commands (e.g. Cloudflare trusted IPs). Therefore incoming `X-Forwarded-*` from clients are **not trusted by default**; Traefik sets them based on the connection it sees. [SRC proxy command list](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/proxy.php#L800-L860) [Traefik entrypoint options](https://doc.traefik.io/traefik/reference/install-configuration/entrypoints/)

Caveats:
- If another proxy/CDN is in front and terminates TLS, Traefik’s `X-Forwarded-Proto` reflects the scheme Traefik receives, not necessarily the browser’s. Cloudflare “Flexible” SSL can therefore produce `http` and redirect loops. **[INF]**
- `X-Forwarded-For` can show the Docker gateway IP for IPv6 visitors on older IPv4-only `coolify` networks; Coolify documents recreating the network with IPv6. [DOC](https://coolify.io/docs/troubleshoot/applications/wrong-client-ip)

Django configuration:

```python
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# Only if the proxy rewrites Host; Traefik normally preserves Host:
# USE_X_FORWARDED_HOST = True
```

### 4.5 Deriving `DJANGO_ALLOWED_HOSTS` / `CSRF_TRUSTED_ORIGINS` from SERVICE values

Django rules:
- `ALLOWED_HOSTS` entries are hostnames; matching is **not including port**. [Django settings](https://docs.djangoproject.com/en/5.2/ref/settings/#allowed-hosts)
- `CSRF_TRUSTED_ORIGINS` entries need a **scheme** and may include a port; they are origins, not paths; wildcard subdomains like `https://*.example.com` are supported. [Django settings](https://docs.djangoproject.com/en/5.2/ref/settings/#csrf-trusted-origins) [Django CSRF docs](https://docs.djangoproject.com/en/5.2/ref/csrf/)

Given the value shapes above, the practical mapping is:

```yaml
services:
  web:
    environment:
      # Base FQDN: host only, no scheme/port (safe for ALLOWED_HOSTS)
      DJANGO_ALLOWED_HOSTS: ${SERVICE_FQDN_WEB},localhost,127.0.0.1
      # Base URL: scheme + host (safe for CSRF if no path is configured)
      CSRF_TRUSTED_ORIGINS: ${SERVICE_URL_WEB}
      SECURE_PROXY_SSL_HEADER: "HTTP_X_FORWARDED_PROTO,https"
```

Constraints and safer alternatives:

- **Do not use a port-suffixed variable** (`SERVICE_FQDN_WEB_8000` → `host:8000`) directly in `ALLOWED_HOSTS`; Django ignores port in matching, but a literal colon entry is not a host. Use the base `SERVICE_FQDN_WEB`.
- **Do not use a path-valued variable** (`SERVICE_FQDN_WEB=/v1` → `host/v1`) in `ALLOWED_HOSTS` or `CSRF_TRUSTED_ORIGINS`; a path is invalid in both. Use an explicit domain without a path for Django host/origin variables.
- `SERVICE_URL_*` base strips the internal port but keeps a path; `CSRF_TRUSTED_ORIGINS` must not include a path. If you configure a path, derive the origin separately:
  ```sh
  # startup/entrypoint, not inside the Compose file
  HOST="${SERVICE_FQDN_WEB%%/*}"; HOST="${HOST%%:*}"
  export DJANGO_ALLOWED_HOSTS="$HOST,localhost,127.0.0.1"
  export CSRF_TRUSTED_ORIGINS="https://$HOST"
  ```
  For `sslip.io`/HTTP wildcard deployments, use `http://$HOST` instead; Django’s CSRF origin must match the browser’s scheme.
- `SERVICE_FQDN_*`/`SERVICE_URL_*` use only the **first** domain (`firstDomainFromList`); additional domains must be listed explicitly in `DJANGO_ALLOWED_HOSTS`/`CSRF_TRUSTED_ORIGINS`. [SRC](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/shared.php#L895-L901)
- **`COOLIFY_FQDN` / `COOLIFY_URL`** are predefined and, for a Compose service, contain that service’s domains as comma-separated values (hosts without port / URLs without port). They can be more complete than `SERVICE_*` for multiple domains, but you must split the comma list in Django settings. [DOC predefined vars](https://coolify.io/docs/applications/configuration/environment-variables#predefined-application-variables) [SRC](https://github.com/coollabsio/coolify/blob/main/bootstrap/helpers/parsers.php#L3660-L3668)
- Coolify’s official Django example only says to add `localhost` and your domain to `ALLOWED_HOSTS`; it does not document `CSRF_TRUSTED_ORIGINS` or `SECURE_PROXY_SSL_HEADER`. [DOC Django](https://coolify.io/docs/applications/framework-examples/python/django)

---

## 5. Backups

### 5.1 What Coolify’s built-in database backup covers

| Aspect | Coverage |
|---|---|
| Engines | PostgreSQL, MySQL, MariaDB, MongoDB, ClickHouse, SQLite. **Not** Redis/Dragonfly/KeyDB. [DOC](https://coolify.io/docs/databases/backups) |
| Scope | Standalone databases **and** supported database components inside a Service; all databases or selected databases. [DOC](https://coolify.io/docs/databases/backups#back-up-a-database-inside-a-service) |
| Mechanism | Engine-aware dumps: `pg_dump` custom format / `pg_dumpall` gzip; `mysqldump`; `mariadb-dump`; `mongodump`; ClickHouse backup command. |
| Scheduling | Five-field cron or named schedules; runs on the database’s server; skipped while the DB is stopped/starting/importing. |
| Destinations | Local `/data/coolify/backups`, plus one or more S3-compatible, SFTP, FTPS, or WebDAV storages. Multiple destinations per schedule. [DOC S3](https://coolify.io/docs/core/s3-storage/overview) |
| Retention | Local and per-destination limits: backups to keep, days to keep, maximum GB; independent; `0` = unlimited. |
| Restore | Dashboard import for PostgreSQL, MySQL/MariaDB, MongoDB, SQLite; ClickHouse restore not supported; Redis family no restore page. [DOC Restore](https://coolify.io/docs/databases/restore) |
| Timeout | DB backup job default 3600 s when unset; schedule timeout can be raised. |
| Failure behavior | Notifies first failure then at most daily; never auto-disables. |

**It is a logical database dump, not a volume/image backup.** It does not cover application uploads/media, Redis, Compose service volumes, env vars/secrets, or the Coolify instance itself. [DOC](https://coolify.io/docs/databases/backups) [DOC storage backup](https://coolify.io/docs/core/persistent-storage/storage-mounts/backups)

### 5.2 Built-in volume/storage backups

- Scheduled `.tar.gz` archives of eligible **application/service storage mounts**: Volume Mount (with or without Source Path) and Directory Mount. File Mount and Host File Mount are **not** supported. [DOC](https://coolify.io/docs/core/persistent-storage/storage-mounts/backups#check-whether-the-mount-is-supported)
- Optional **Stop containers during archive** for a consistent file-level backup; otherwise files may change during the archive. [DOC](https://coolify.io/docs/core/persistent-storage/storage-mounts/backups#reduce-interruptions-or-consistency-risk)
- Destinations: local server + S3/SFTP/FTPS/WebDAV; retention defaults to 7 kept archives (local and per destination), days/GB default 0. [DOC](https://coolify.io/docs/core/persistent-storage/storage-mounts/backups#set-retention-limits)
- **No dashboard restore** for storage archives: you download the tar.gz and restore manually. [DOC warning](https://coolify.io/docs/core/persistent-storage/storage-mounts/backups)

### 5.3 Why users choose restic instead

Reasons supported by the docs and community comparison:

- Built-in DB backup is **DB-only** and engine-limited; it misses Compose service volumes, Redis family, host bind files, and app data. [DOC](https://coolify.io/docs/databases/backups) [CBM comparison](https://github.com/Holo795/CBMCoolifyBackup#why-cbm-vs-coolifys-builtin-backups)
- Volume archives are file-level, can be inconsistent while writes occur, and **cannot be restored from the UI**. [DOC](https://coolify.io/docs/core/persistent-storage/storage-mounts/backups)
- Restic adds **encryption at rest, deduplication, incremental snapshots, multiple backends (S3/B2/SFTP/rclone), retention policies, integrity checks, and restore to any host**; one repository can hold a DB dump plus uploads. [Restic backup](https://restic.readthedocs.io/en/stable/040_backup.html) [Restic forget](https://restic.readthedocs.io/en/stable/060_forget.html)
- It can be run from a sidecar or external orchestrator, independent of Coolify’s DB records, and can restore to a fresh server/Coolify instance. [Community pattern](https://github.com/Housewatch-Digital/backup-sidecar/blob/main/docs/platforms/coolify.md)

### 5.4 Established restic-in-Coolify patterns

**There is no official Coolify restic documentation or official restic scheduled-task example in the docs reviewed.** The patterns below are established community patterns; treat them as designs to test, not vendor-supported behavior.

#### Pattern A — restic in the application/DB image, run by a Coolify scheduled task

Requirements:
- `restic` and `pg_dump` must both exist in the **task container**. A common approach is to install `postgresql-client` and `restic` in the web image, or build a dedicated backup image.
- DB reachable over the Compose network by service name (`postgres`), not `localhost`.
- Repository credentials and `RESTIC_PASSWORD` as Coolify env vars/secrets; do not put them in the command line (they can leak into logs).

Task command (shell on, one task; timeout must cover dump + upload):

```sh
set -eu
export RESTIC_REPOSITORY="$RESTIC_REPOSITORY"
export RESTIC_PASSWORD="$RESTIC_PASSWORD"
restic backup \
  --stdin-from-command \
  --stdin-filename "coda-$(date -u +%Y%m%dT%H%M%SZ).dump" \
  --tag coda-db \
  -- pg_dump -h postgres -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc
```

`--stdin-from-command` is preferred over a pipe because restic propagates the dump command’s exit status; with a pipe you must use `set -o pipefail` and ensure the shell supports it. [Restic backup docs](https://restic.readthedocs.io/en/stable/040_backup.html)

Retention as a **separate** scheduled task (avoid making the backup task exceed its timeout):

```sh
restic forget --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune
```

Optionally a monthly `restic check --read-data-subset=5%`.

#### Pattern B — dedicated restic sidecar in the Compose stack, targeted by Coolify scheduled tasks

This is the pattern documented by the community `backup-sidecar` project for Coolify:

```yaml
services:
  backup:
    image: ghcr.io/housewatch-digital/backup-sidecar:...   # or a custom restic+pg_dump image
    command: ["idle"]                                      # keep the container running
    depends_on:
      postgres:
        condition: service_healthy
    environment:
      BACKUP_NAME: coda-production
      RESTIC_REPOSITORY: ${RESTIC_REPOSITORY}
      RESTIC_PASSWORD: ${RESTIC_PASSWORD}
      PGHOST: postgres
      PGUSER: ${POSTGRES_USER}
      PGPASSWORD: ${POSTGRES_PASSWORD}
      POSTGRES_DATABASES: coda
    volumes:
      - uploads:/source/uploads:ro
      - backup-state:/state
      - backup-cache:/cache
      - backup-stage:/stage
    # no published ports
```

Then create Coolify scheduled tasks on the **backup service component**:

| Task | Command | Example schedule |
|---|---|---|
| Backup | `backup-sidecar run` (or your restic/pg_dump script) | `0 */6 * * *` |
| Prune | `backup-sidecar prune` / `restic forget ... --prune` | `30 6 * * 0` |
| Check | `backup-sidecar check` / `restic check` | `0 7 1 * *` |

Key constraints from that guide:
- The sidecar must run in **idle** mode; Coolify’s scheduled task execs into the already-running container. Do not also run a daemon scheduler, or you get two schedules.
- Select the `backup` service in the task’s **Container** field.
- Set the task timeout long enough for the largest dump + upload (max 36000 s).
- Do not mount live PostgreSQL data directories; use `pg_dump` against the live server.
- Keep `/state`, `/cache`, `/stage` writable; keep `/source` read-only.

[Housewatch backup-sidecar — Coolify](https://github.com/Housewatch-Digital/backup-sidecar/blob/main/docs/platforms/coolify.md)

This avoids the “container stopped at backup time → task Skipped” problem and keeps `restic` out of the application image.

#### Pattern C — external orchestrator using the Coolify API

A controller/agent outside Coolify (or a separate Coolify stack) calls the Coolify API to enumerate resources, runs `pg_dump`/volume snapshots on the host, and stores restic snapshots. CBM is an example: controller + one agent per Docker host, restic destinations, restore-to-new. [CBM](https://github.com/Holo795/CBMCoolifyBackup)

### 5.5 Restore and retention with restic

```sh
# list snapshots
restic snapshots

# restore a whole snapshot to a scratch directory
restic restore latest --target /restore

# extract one file from a snapshot
restic dump latest /source/uploads/example.jpg > /tmp/example.jpg

# restore a pg_dump custom-format file
restic dump latest /source/coda-20261202T000000Z.dump > /tmp/coda.dump
pg_restore -d coda --clean --if-exists /tmp/coda.dump
```

[Restic restore docs](https://restic.readthedocs.io/en/stable/050_restore.html)

Retention semantics: `forget` selects snapshots by policy; `--prune` removes unreferenced data. `--keep-daily 7 --keep-weekly 4 --keep-monthly 6` is a typical policy; run `check` separately, and consider `--dry-run` first. [Restic forget docs](https://restic.readthedocs.io/en/stable/060_forget.html)

Caveats:
- Restic locks a repository; do not run backup and prune concurrently unless you understand restic’s locking.
- A scheduled task’s per-task lock does not serialize **different** tasks (backup vs prune).
- A task killed at timeout can leave a remote restic process running; the task lock expires after timeout + 300 s.
- Test restore into a disposable database; a successful backup is not a restore test. [DOC](https://coolify.io/docs/databases/backups)

---

## Open / uncertain items

1. **`SERVICE_URL_*` reliability.** Docs say Coolify manages it from domain configuration, but issues #8912 and #11924 show base vs port-specific divergence and stale `sslip.io` regeneration. Behavior is version-dependent; verify on the exact Coolify version.
2. **Port + path ordering.** Source appends `:port` after a path (e.g. URL `https://host/v1` + `:3000` → `https://host/v1:3000`), which contradicts the domain syntax “port before path”. Docs do not show the combined result. Likely a source-level bug; test before using a path + port-suffixed magic URL.
3. **Sharing a `SERVICE_FQDN_*` declaration across multiple services.** The value is shared, but a second identical **declaration** can be skipped as a copied declaration, and only one proxy route is created. Exact conditions of `isCopiedServiceUrlDeclaration` were not fully traced.
4. **Compose healthcheck vs Traefik routing.** Docs describe Traefik removing unhealthy containers for application healthchecks; whether a Compose `healthcheck` has the same effect is not clearly documented, and `docker compose up` does not wait for health in current source.
5. **Rollback for Docker Compose Applications/Services.** Docs describe application rollback; source injects commit image tags for Compose build services, but the UI/API rollback path for Compose is not documented. Treat as uncertain.
6. **Git tag deployments.** No `git_tag` field; only branch + optional commit SHA. The “deploy git tag” discussion is unanswered. Pin a commit SHA or use a branch/tag-named image instead. [DISCUSSION #8450](https://github.com/coollabsio/coolify/discussions/8450)
7. **`.env` injection timeline.** Current source injects `env_file: .env` into every service; older betas may not. Issue #8219 is on `v4.0.0-beta.462`; verify on the target version.
8. **Scheduled task details across versions.** `use_shell`, timeout minimum, lock expiry, and auto-disable thresholds are current-doc/source behavior; older v4 betas may differ.
9. **`SERVICE_NAME_*` availability.** Current source generates it for every Compose service; older versions may not. Verify with `printenv`.
10. **Traefik forwarded-header trust.** Coolify does not set `forwardedHeaders.trustedIPs` by default; docs do not state the intended Cloudflare/CDN trust configuration. If Cloudflare or another proxy is in front, test `X-Forwarded-Proto` explicitly.
11. **Official restic guidance.** None found in Coolify docs. The sidecar/same-container patterns are community-established, not vendor-supported.
12. **Built-in storage backup of database volumes inside Services.** Docs describe service storage backups and database backups separately; exact interaction for a database volume inside a Compose Service (restore workflow, consistency) is not fully specified.
13. **Version baseline.** Docs currently describe features introduced through v4.7.x (e.g. v4.7.0 multiline handling, v4.7.4 backup cleanup, v4.7.7 domain fixes). If CODA is deployed on an older v4 beta, several statements above may not hold.

---

## Fast verification checklist (no implementation)

On a disposable Compose stack:

1. Declare `SERVICE_FQDN_WEB`, `SERVICE_URL_WEB`, `SERVICE_PASSWORD_64_DB`, `SERVICE_USER_DB`; deploy; run `docker exec web printenv SERVICE_FQDN_WEB SERVICE_URL_WEB SERVICE_PASSWORD_64_DB` and inspect `/data/coolify/{services|applications}/<uuid>/.env`.
2. Change the domain in the UI; redeploy; compare base vs port-suffixed `SERVICE_*` values (tests the stale-variable bugs).
3. Add `SERVICE_URL_WEB_8000: /v1`; inspect the resulting value for port/path ordering.
4. Stop the `web` container; click **Execute now** on a scheduled task; confirm status **Skipped** and no notification.
5. Set a 60 s timeout on a `sleep 120` task; confirm failure and execution history.
6. Send two overlapping runs; confirm the second is silently dropped (no history row).
7. `curl -sI https://<domain>` and inspect `X-Forwarded-*` at the app (temporary debug endpoint or Django `request.META`).
8. Point the domain at `https://` and verify `CSRF_TRUSTED_ORIGINS` matches the browser’s origin; repeat with a path-prefixed domain to confirm the path caveat.

No repository files were modified.