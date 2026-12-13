#!/usr/bin/env bash
# PREPARED — NOT EXECUTED. Read-only Phase B checks only; no job, GPU, or data work.

run_check() {
  local label="$1"
  shift
  printf '\n=== %s ===\n' "$label"
  "$@" 2>&1
  local rc=$?
  printf 'exit_code=%s\n' "$rc"
}

set +e
user="$(id -un 2>/dev/null)"
printf 'timestamp='
date -Is 2>&1
printf 'host='
hostname -s 2>&1
printf 'user='
printf '%s\n' "$user"

run_check "CURRENT USER SLURM QUEUE" squeue -u "$user" -o "%i|%P|%T|%M|%j"
run_check "SMALL PARTITION DETAILS" scontrol show partition small
run_check "NORMAL PARTITION DETAILS" scontrol show partition normal

printf '\n=== MODULE COMMAND HELP ===\n'
if type module >/dev/null 2>&1; then
  module --help 2>&1
  rc=$?
  printf 'exit_code=%s\n' "$rc"
else
  printf 'module command unavailable\n'
fi
