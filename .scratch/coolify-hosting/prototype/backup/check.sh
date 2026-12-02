#!/bin/sh
set -eu

exec restic check --read-data-subset=5%
