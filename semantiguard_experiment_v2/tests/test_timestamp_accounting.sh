#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(
  cd "$(dirname "${BASH_SOURCE[0]}")" && pwd
)"

source "${SCRIPT_DIR}/phase8_common.sh"

DRY_RUN=0
[[ "${1:-}" == "--dry-run" ]] && DRY_RUN=1

phase8_init

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "Would run the timestamp-accounting diagnostic using explicit PCAP-to-ingress timing tolerance."
  exit 0
fi

phase8_require_root
phase8_ensure_json guarded
require_command tcpdump

R="$(
  phase8_cfg timestamp_accounting.complexity
)"
RATE="$(
  phase8_cfg timestamp_accounting.refill_rate
)"
COUNT="$(
  phase8_cfg timestamp_accounting.packet_count
)"
INTERVAL="$(
  phase8_cfg timestamp_accounting.interval_seconds
)"
TELEMETRY_INTERVAL="$(
  phase8_cfg timestamp_accounting.telemetry_interval_seconds
)"
MIN_DISTINCT="$(
  phase8_cfg timestamp_accounting.minimum_distinct_timestamp_values
)"
BUDGET_TOLERANCE_US="$(
  phase8_cfg timestamp_accounting.budget_tolerance_microseconds
)"

TRIAL="PHASE8_TIMESTAMP_ACCOUNTING"
TRIAL_DIR="$(phase8_trial_dir "$TRIAL")"

REPORT="${PHASE8_OUTPUT}/evidence/timestamp_accounting.json"

phase8_run_trial \
  --trial-id "$TRIAL" \
  --variant guarded \
  --traffic salr \
  --complexity "$R" \
  --refill-rate "$RATE" \
  --salr-mode standard \
  --count "$COUNT" \
  --interval "$INTERVAL" \
  --telemetry-interval "$TELEMETRY_INTERVAL" \
  --warmup-seconds 0.5 \
  --tail-seconds 0.5 \
  --telemetry-duration 3

python3 "${SCRIPT_DIR}/phase8_assert.py" timestamp \
  --trial-dir "$TRIAL_DIR" \
  --minimum-distinct "$MIN_DISTINCT"

set +e

python3 "${SCRIPT_DIR}/validate_timestamp_accounting.py" \
  --trial-dir "$TRIAL_DIR" \
  --report "$REPORT" \
  --budget-tolerance-microseconds "$BUDGET_TOLERANCE_US"

rc=$?

set -e

if [[ "$rc" -eq 3 ]]; then
  phase8_fail PH8-010 \
    "Timestamp updates were observed, but canonical and historical models were not separated." \
    "results/phase8/evidence/timestamp_accounting.json" \
    "Recalibrate the offered interval and refill-rate combination."

  exit 1
elif [[ "$rc" -ne 0 ]]; then
  phase8_fail PH8-010 \
    "Observed accounting did not match the canonical model within the configured clock-domain tolerance." \
    "results/phase8/evidence/timestamp_accounting.json" \
    "Inspect PCAP timing, switch state, and the reported budget error."

  exit 1
fi

phase8_pass PH8-010 \
  "Repeated-rejection accounting matched the canonical every-packet timestamp model within the explicit PCAP-to-ingress tolerance and differed from historical behavior." \
  "results/trials/PHASE8_TIMESTAMP_ACCOUNTING; results/phase8/evidence/timestamp_accounting.json"
