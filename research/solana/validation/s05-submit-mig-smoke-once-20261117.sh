#!/usr/bin/env bash
# Guarded one-shot submitter for the S-05 1g.18gb MIG visibility smoke.
# Run only from the authenticated login01 shell after transferring both files.
set -euo pipefail

ROOT=/datastore/dungtrt/solanamev-s05-mig-smoke-20261117
ACCOUNT=uit
PARTITION=small
QOS=mig1-18
BATCH="$ROOT/s05-mig-smoke-20261117.sbatch"
ATTEMPT="$ROOT/submission-attempted.txt"

if [[ -e "$ATTEMPT" ]]; then
  printf 'STOP: a MIG smoke submission was already attempted. Do not retry.\n'
  cat "$ATTEMPT"
  exit 2
fi
if [[ ! -f "$BATCH" ]]; then
  printf 'STOP: MIG batch script is missing: %s\n' "$BATCH" >&2
  exit 2
fi

if ! queue="$(squeue -h -A "$ACCOUNT" -o "%i|%T")"; then
  printf 'STOP: cannot read the account queue; no job submitted.\n' >&2
  exit 2
fi
total_count="$(printf '%s\n' "$queue" | awk -F'|' 'NF >= 2 {n++} END {print n+0}')"
active_count="$(printf '%s\n' "$queue" | awk -F'|' '$2 == "RUNNING" || $2 == "COMPLETING" {n++} END {print n+0}')"
printf 'account=%s submitted_or_pending=%s running_or_completing=%s\n' \
  "$ACCOUNT" "$total_count" "$active_count"

if (( total_count >= 50 )); then
  printf 'STOP: account is at the 50-job submitted/pending cap; no job submitted.\n' >&2
  exit 2
fi
if (( active_count >= 3 )); then
  printf 'STOP: account is at the 3-running-job cap; no job submitted.\n' >&2
  exit 2
fi

if ! partition_info="$(scontrol show partition "$PARTITION" -o)"; then
  printf 'STOP: cannot verify the current small partition configuration.\n' >&2
  exit 2
fi
allow_accounts="${partition_info#*AllowAccounts=}"
allow_accounts="${allow_accounts%% *}"
case ",$allow_accounts," in
  *,"$ACCOUNT",*|*,ALL,*) ;;
  *) printf 'STOP: account %s is not explicitly allowed by partition %s.\n' "$ACCOUNT" "$PARTITION" >&2; exit 2 ;;
esac
allow_qos="${partition_info#*AllowQos=}"
allow_qos="${allow_qos%% *}"
case ",$allow_qos," in
  *,"$QOS",*|*,ALL,*) ;;
  *) printf 'STOP: QOS %s is not explicitly allowed by partition %s.\n' "$QOS" "$PARTITION" >&2; exit 2 ;;
esac

if ! gres_info="$(sinfo -h -p "$PARTITION" -o "%G")"; then
  printf 'STOP: cannot recheck current GRES inventory for partition %s.\n' "$PARTITION" >&2
  exit 2
fi
if ! printf '%s\n' "$gres_info" | grep -Eqi 'gpu:1g[.]18gb'; then
  printf 'STOP: the smallest MIG profile was not visible in partition %s GRES.\n' "$PARTITION" >&2
  exit 2
fi
printf 'partition=%s account=%s qos=%s smallest_mig_gres=visible\n' \
  "$PARTITION" "$ACCOUNT" "$QOS"

mkdir -p "$ROOT/logs"
set -o noclobber
if ! printf 'attempted_at=%s\n' "$(date -Is)" > "$ATTEMPT"; then
  printf 'STOP: submission-attempt marker already exists; no job submitted.\n' >&2
  exit 2
fi
set +o noclobber

if job_id="$(sbatch --parsable "$BATCH")"; then
  printf 'job_id=%s\n' "$job_id" >> "$ATTEMPT"
  printf 'submitted_job_id=%s\n' "$job_id"
  printf 'stdout=%s/logs/mig-%s.out\n' "$ROOT" "$job_id"
  printf 'stderr=%s/logs/mig-%s.err\n' "$ROOT" "$job_id"
else
  rc=$?
  printf 'sbatch_exit_code=%s\n' "$rc" >> "$ATTEMPT"
  printf 'STOP: sbatch rejected or failed. Preserve the message and do not retry with alternate QOS or partition.\n' >&2
  exit "$rc"
fi
