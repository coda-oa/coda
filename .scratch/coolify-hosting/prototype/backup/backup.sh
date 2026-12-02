#!/bin/sh
set -eu

export PGHOST="${POSTGRES_HOST:-postgres}"
export PGPORT="${POSTGRES_PORT:-5432}"
export PGUSER="${POSTGRES_USER:-django}"
export PGPASSWORD="${POSTGRES_PASSWORD:?POSTGRES_PASSWORD is required}"
export PGDATABASE="${POSTGRES_DB:-coda}"

timestamp="$(date -u +%Y%m%dT%H%M%SZ)"

exec restic backup \
  --stdin-from-command \
  --stdin-filename "coda-${timestamp}.dump" \
  --tag coda-db \
  -- pg_dump -Fc
