# Research version metadata under Coolify builds

Type: research
Status: open
Blocked by: 02

## Question

How do the production Dockerfile's `GIT_COMMIT`, `GIT_BRANCH`, `GIT_TAG`, `GIT_REPO`, and `GIT_SHA` build args get populated in a Coolify Compose Application, and what does the version banner show if they are absent?

## Investigate

- `build.args` in a Coolify Compose Application; `SOURCE_COMMIT` availability at build time and the "Inject build args automatically" / "Source commit availability" settings.
- The existing Dockerfile writes `/app/VERSION`, `/app/BRANCH`, `/app/TAG`, `/app/REPO`, `/app/SHA`; `start-coda.sh` supplies them manually.
- What `coda.apps.version` displays when these are `unknown` or empty; whether the update-check banner breaks.
- Whether a branch name or commit SHA can be passed from Coolify without extra runtime env.
