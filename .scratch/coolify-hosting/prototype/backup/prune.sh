#!/bin/sh
set -eu

exec restic forget \
  --tag coda-db \
  --keep-daily 7 \
  --keep-weekly 4 \
  --keep-monthly 6 \
  --prune
