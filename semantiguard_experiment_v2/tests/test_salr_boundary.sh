#!/usr/bin/env bash
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/phase8_common.sh"
DRY_RUN=0
[[ "${1:-}" == "--dry-run" ]] && DRY_RUN=1
phase8_init

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "Would run R=99 and R=100 single-packet guarded trials and assert exact counters/budgets."
  exit 0
fi

phase8_require_root
phase8_ensure_json guarded

phase8_run_trial --trial-id PHASE8_R099 --variant guarded \
  --traffic salr --complexity 99 --refill-rate 0 --count 1
python3 "${SCRIPT_DIR}/phase8_assert.py" boundary \
  --trial-dir "$(phase8_trial_dir PHASE8_R099)" --r 99
phase8_pass PH8-008 \
  "R=99 was admitted from a full bucket and left budget 0." \
  "results/trials/PHASE8_R099"

phase8_run_trial --trial-id PHASE8_R100 --variant guarded \
  --traffic salr --complexity 100 --refill-rate 0 --count 1
python3 "${SCRIPT_DIR}/phase8_assert.py" boundary \
  --trial-dir "$(phase8_trial_dir PHASE8_R100)" --r 100
phase8_pass PH8-009 \
  "R=100 was rejected and preserved the full 100000-unit budget." \
  "results/trials/PHASE8_R100"
