# Serve Sphinx docs locally in the dev and prod docker environments

Status: dev and prod tracks implemented 2026-11-30. Docs are still published publicly via
GitHub Pages (`.github/workflows/docs.yml`); the production compose stack now also serves a
build-time copy under `/docs/`.

## Problem

`docs/` is a Sphinx project (myst-parser, pydata-sphinx-theme, sphinx-copybutton,
sphinx-autobuild) declared as the `docs` extra in `pyproject.toml:28-35`. To preview docs one
must install the extra somewhere — the repo convention is to run everything in the
`coda_local_django` container. That container now carries the docs extra and a preview helper;
the production stack still cannot serve docs at all.

## Facts established by the investigation

- **The `docs` extra is already locked.** `uv.lock` resolves it (myst-parser line 1349,
  pydata-sphinx-theme line 1699, sphinx line 2086, sphinx-autobuild line 2114,
  sphinx-copybutton line 2131), so `uv sync --frozen --extra docs` is reproducible with no
  separate lockfile step. CI already runs exactly that (`.github/workflows/docs.yml:31,35`).
- **Dev image carries the toolchain.** `compose.local.yml` bind-mounts the whole repo at
  `/app`, so `docs/` source is present, and the image build installs the extra via
  `uv sync --frozen --extra docs --no-install-project` and `uv sync --frozen --extra docs`
  (`dockerfiles/local/Dockerfile.devcontainer:38,44`). The venv is set via
  `ENV UV_PROJECT_ENVIRONMENT=/opt/venv` (line 29), outside the bind mount, so container
  installs never touch the host `.venv`.
- **Runtime installs in the dev container are ephemeral.** `/opt/venv` lives in the image, not
  in a volume; `uv sync --extra docs` run through `docker exec` writes the container's writable
  layer and is destroyed whenever the container is recreated or the image is rebuilt — adding
  the `8001:8001` port mapping forces a recreation, as does any image change. (Plain
  `commands/start-coda.sh` runs with an unchanged image survive: full build cache hit, `up -d`
  does not recreate. The GIT_* build args don't bust dev layers.) Docs tooling therefore
  belongs in the image's dependency layer, not in a runtime install.
- **The dev container runs as root.** `USER dev-user` is commented out in
  `dockerfiles/local/Dockerfile.devcontainer:26` and the entrypoint does no privilege drop
  (`id` → `uid=0`). Anything it writes into the bind mount — notably the docs build output —
  lands root-owned on the host. The dev build therefore uses a container-only outdir
  (`/tmp/docs-build`) instead of `docs/_build`; this is a trade-off, not a blocker (output
  isn't host-inspectable, which is fine for a preview server).
- **Dev compose publishes the preview port.** `compose.local.yml:24-25` maps both
  `8000:8000` and `8001:8001`. `docs/Makefile`'s `preview` target
  (`cd _build/html; python -m http.server 8200`) remains unused: it binds in-container only and
  builds into the bind mount, not `/tmp/docs-build`.
- **A preview flag in `start-coda.sh` would need flag plumbing.** That script sources
  `commands/common.sh` and calls `parse_environment_args` (`commands/start-coda.sh:7`), which
  errors on any unrecognized `-*` option (`commands/common.sh:57-60`) and then defaults to
  production (`commands/common.sh:70`). `start_coda` builds and runs `up -d`
  (`commands/start-coda.sh:42`) and returns, so the autobuild would also have to be launched
  detached. A standalone helper that reuses `common.sh`'s `init_environment` avoids all of
  this and leaves the shared startup path alone.
- **Prod runtime image never sees `docs/`.** `dockerfiles/production/django/Dockerfile:51-58`
  COPYs only `src/`, `tests/`, `config/`, `manage.py`, `pyproject.toml`, `uv.lock`, `README.md`
  and runs `uv sync --frozen --no-dev` (line 69) — no docs source, no sphinx.
- **nginx serves docs from a baked-in copy.** `dockerfiles/production/nginx/default.conf`
  proxies `/` to django, serves `/static/` from `static_volume`, and `/docs/` from
  `/usr/share/nginx/docs/`, which the docs stage bakes into the nginx image.
- **Build invocation is source-dir-anchored, not cwd-sensitive.** `docs/conf.py` uses
  `templates_path = ["_templates"]` (line 22), `html_static_path = ["_static"]` (line 30),
  `html_additional_pages = {"index": "index.html"}` (line 32), and `docs/_templates/index.html`
  exists. All of these resolve relative to the source dir, so both `make -C docs html` and CI's
  `sphinx-build -b html docs/ build/` from the repo root work. The rule is only: always pass
  `docs` as the source dir; do not restructure SOURCEDIR. `docs/_build` is gitignored and does
  not exist yet — first build is cold.
- Rejected alternative: serving prod docs through django staticfiles — mixes a separate docs
  build artifact into app assets and routes doc traffic through gunicorn. nginx alias is static
  and costs nothing at runtime.

## Plan

`uv.lock` already covers the docs extra, so there is no lockfile change. The dev and prod
tracks are otherwise independent.

### Dev (`compose.local.yml`) — implemented

1. Make the toolchain durable: extend the dev Dockerfile's existing dependency layer
   (`dockerfiles/local/Dockerfile.devcontainer`, keyed on `pyproject.toml`/`uv.lock` only) and
   the project layer:
   ```dockerfile
     uv sync --frozen --extra docs --no-install-project && \
   ```
   ```dockerfile
     uv sync --frozen --extra docs
   ```
   Both syncs need the flag: `uv sync` is exact, so the second one, run after `COPY . /app/`,
   would otherwise prune the docs packages installed by the cached dependency layer.
   One image rebuild (`commands/start-coda.sh` or
   `docker compose -f compose.local.yml build django`), survives every container recreation
   thereafter. A runtime `docker exec … uv sync --extra docs` is only a stopgap for a single
   session — recreation wipes it.
2. Add a port mapping to the `django` service in `compose.local.yml`:
   ```yaml
       ports:
         - 8000:8000
         - 8001:8001
   ```
   Steps 1 and 2 land in the same rebuild+recreate cycle.
3. Add a tiny helper `commands/start-docs.sh` rather than changing `start-coda.sh`. It reuses
   `common.sh` for the compose invocation by forcing the local environment (no flag parsing,
   no production default), expects the stack to be up (`commands/start-coda.sh -l`), and starts
   the autobuild detached:
   ```bash
   #!/bin/bash
   set -euo pipefail

   script_dir="$(cd "$(dirname "$0")" && pwd)"
   source "${script_dir}/common.sh"

   CODA_ENV=local
   init_environment

   if $COMPOSE_BASE_CMD exec --no-tty django bash -lc \
       'exec 3<>/dev/tcp/127.0.0.1/8001' 2>/dev/null; then
       echo "Docs preview already running: http://localhost:8001"
       exit 0
   fi

   $COMPOSE_BASE_CMD exec --detach --no-tty -w /app django sh -lc \
       'exec uv run --no-sync sphinx-autobuild docs /tmp/docs-build \
          --host 0.0.0.0 --port 8001 >/tmp/docs-preview.log 2>&1'

   echo "Docs preview: http://localhost:8001 (log: /tmp/docs-preview.log)"
   ```
   - Setting `CODA_ENV=local` before `init_environment` mirrors `start-coda.sh -l` without
     touching `common.sh`.
   - Without `--detach` the helper blocks forever; `uv run --no-sync` uses the toolchain baked
     into the image.
   - The port probe runs inside the container, not on the host: Docker's userland proxy
     accepts connections on the published host port even when nothing listens in the
     container, so a host-side `/dev/tcp` probe always succeeds and wrongly reports a running
     preview. The container-side probe keeps reruns harmless — another `start-coda.sh -l`
     does not recreate an unchanged container and therefore leaves the first autobuild
     running, so without the probe a second helper run would start a process that cannot bind
     8001.
   - Detached exec output is not captured by `docker compose logs`; read it with
     `$COMPOSE_BASE_CMD exec django tail -f /tmp/docs-preview.log`.
   - Mark the file executable. The preview dies on `stop-coda.sh -l`; rerunning the helper
     restarts it.
   The outdir is inside the container on purpose: the container is root and would otherwise
   create root-owned `docs/_build/` on the host.

### Prod (`compose.production.yml` stack) — implemented

Sphinx stays out of the runtime image; docs become a build-time static artifact served by nginx.

`.dockerignore` does not exclude `docs/` — its `build/`/`dist/` entries filter the build context
only and never touch the builder stage's in-image `/build` output (dockerignore cannot affect
in-image paths), so the `COPY docs/ docs/` below is fine even though it looks like a trap.

1. Rework `dockerfiles/production/nginx/Dockerfile` into a multi-stage build:
   ```dockerfile
   FROM ghcr.io/astral-sh/uv:0.13-python3.13-trixie-slim AS docs
   WORKDIR /app
   COPY pyproject.toml uv.lock ./
   RUN uv sync --frozen --no-install-project --no-dev --extra docs
   COPY docs/ docs/
   RUN uv run --no-sync sphinx-build -b html docs/ /build

   FROM nginx:mainline-alpine
   COPY ./dockerfiles/production/nginx/default.conf /etc/nginx/conf.d/default.conf
   COPY --from=docs /build /usr/share/nginx/docs/
   ```
   - `--no-install-project` because `src/` is not copied into the docs stage; `--no-dev` keeps
     pytest/mypy/playwright out. `uv sync` still installs the project's runtime dependencies,
     which is harmless: only `/build` is copied into the final image.
   - `uv run --no-sync`: a bare `uv run` would sync and try to install the project, which fails
     without `src/`.
   - Python 3.13 matches the CI build (`.github/workflows/docs.yml:24`); keep them in step.
   - The docs stage layers cache on `pyproject.toml`/`uv.lock` and then on `docs/` hashes, so
     rebuilds only rerun sphinx when docs change. Runtime image grows only by the built HTML.
2. Add to `dockerfiles/production/nginx/default.conf`:
   ```nginx
       location = /docs {
           return 301 /docs/;
       }
       location /docs/ {
           alias /usr/share/nginx/docs/;
       }
   ```
   Without the redirect, a manually typed `/docs` (no slash) falls through to django and 404s;
   sphinx-generated links always carry the slash.
3. No changes to `compose.production.yml` or the django Dockerfile
   (`uv sync --frozen --no-dev`). Existing `commands/start-coda.sh` build flow works unchanged;
   `.github/workflows/docs.yml` (GitHub Pages) is unaffected and stays the public publishing
   path.

## Cost note

The prod docs stage adds roughly 100–200 MB of uv downloads to image build time, fully cached
unless dependencies or `docs/` change. The dev track costs one image rebuild once (the
Dockerfile dep layer change in step 1 — which also re-runs the shared layer's
`playwright install --with-deps chromium` download); the docs toolchain then lives in the
image venv and is reinstalled by the cached layer on every rebuild, never at runtime.

The first prod docs build on these sources emits ~18 sphinx warnings but succeeds and produces
complete output (observed during the original investigation); CI builds the same sources without
`-W`, so the warnings are expected, not a snippet defect.
