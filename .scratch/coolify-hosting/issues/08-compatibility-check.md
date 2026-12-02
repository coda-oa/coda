# Verify existing manual workflows are untouched

Type: task
Status: open
Blocked by: 02

## Question

Do `compose.production.yml`, `.envs/.production/*`, and `commands/start-coda.sh`, `stop-coda.sh`, `update-coda.sh`, and `backups.sh` still behave exactly as before after adding the Coolify artifacts?

## Work

- Confirm the prototype adds files and does not edit existing compose/env/command behavior. Any shared-file change must be called out and justified.
- Run `docker compose -f compose.production.yml config` with the existing production env files.
- Run the relevant offline test suites and the commands' `--help` paths; exercise the local stack only if Docker is available.
- Check `docs/users/installation.md` and `updating.md` statements still match the manual path.
- Record the exact checks and results here. This unblocks ticket 09.
