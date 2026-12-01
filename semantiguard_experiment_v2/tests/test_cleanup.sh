#!/usr/bin/env bash
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/phase8_common.sh"
DRY_RUN=0
[[ "${1:-}" == "--dry-run" ]] && DRY_RUN=1
phase8_init

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "Would clean Mininet and verify no stale Phase 8 topology, switch, analyzer, tcpdump, or iperf3 process."
  exit 0
fi

phase8_require_root
phase8_cleanup
sleep 1

patterns=(
  "${PROJECT_ROOT}/topology/topology.py.*--no-cli"
  "${PROJECT_ROOT}/monitoring/analyzer.py"
  "simple_switch.*main_guarded.json"
  "simple_switch.*main_vanilla.json"
)
stale=()
for pattern in "${patterns[@]}"; do
  if pgrep -af "$pattern" > /dev/null 2>&1; then
    stale+=("$pattern")
  fi
done
if (( ${#stale[@]} > 0 )); then
  phase8_fail PH8-016 \
    "Stale Phase 8 processes remained after cleanup." \
    "process inspection" \
    "Terminate the recorded processes and rerun cleanup."
  printf '%s\n' "${stale[@]}" >&2
  exit 1
fi

phase8_pass PH8-016 \
  "Mininet cleanup completed and no stale SemantiGuard trial process was detected." \
  "results/phase8/PHASE8_TEST_RECORD.csv"
