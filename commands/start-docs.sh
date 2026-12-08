#!/bin/bash
# Start the Sphinx live preview on http://localhost:8001 (local stack only).
# Requires the local stack to be up: commands/start-coda.sh -l
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source-path=SCRIPTDIR
source "${script_dir}/common.sh"

CODA_ENV=local
init_environment

if $COMPOSE_BASE_CMD exec --no-tty django bash -lc 'exec 3<>/dev/tcp/127.0.0.1/8001' 2>/dev/null; then
	echo "Docs preview already running: http://localhost:8001"
	exit 0
fi

$COMPOSE_BASE_CMD exec --detach --no-tty -w /app django sh -lc \
	'exec uv run --no-sync sphinx-autobuild docs /tmp/docs-build \
	   --host 0.0.0.0 --port 8001 >/tmp/docs-preview.log 2>&1'

echo "Docs preview: http://localhost:8001 (log: /tmp/docs-preview.log)"
