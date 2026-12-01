#!/usr/bin/env bash
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/phase8_common.sh"
DRY_RUN=0
[[ "${1:-}" == "--dry-run" ]] && DRY_RUN=1
phase8_init

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "Would validate telemetry read success and nonempty switch PCAPs for accepted smoke trials."
  exit 0
fi

for trial in PHASE8_R099 PHASE8_R100 PHASE8_TIMESTAMP_ACCOUNTING; do
  dir="$(phase8_trial_dir "$trial")"
  python3 "${SCRIPT_DIR}/phase8_assert.py" telemetry --trial-dir "$dir"
  python3 "${SCRIPT_DIR}/phase8_assert.py" pcap --trial-dir "$dir"
done

phase8_pass PH8-011 \
  "Telemetry schemas passed and contained no failed runtime-read rows in the accepted smoke trials." \
  "results/trials/PHASE8_R099; results/trials/PHASE8_R100; results/trials/PHASE8_TIMESTAMP_ACCOUNTING"
phase8_pass PH8-012 \
  "All three required switch-interface PCAPs were nonempty in the accepted smoke trials." \
  "results/trials/PHASE8_R099/pcap; results/trials/PHASE8_R100/pcap; results/trials/PHASE8_TIMESTAMP_ACCOUNTING/pcap"
