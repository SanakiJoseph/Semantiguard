#!/usr/bin/env bash
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=phase8_common.sh
source "${SCRIPT_DIR}/phase8_common.sh"

DRY_RUN=0
[[ "${1:-}" == "--dry-run" ]] && DRY_RUN=1

phase8_init
if [[ "$DRY_RUN" -eq 1 ]]; then
  cat <<EOF
Phase 8 preflight would:
- verify root privileges and required executables;
- collect VMware/guest/toolchain evidence;
- verify inherited checksums;
- validate topology, source indices, and R=99/R=100 constants;
- update PH8-001 and PH8-002 in the live execution record.
EOF
  exit 0
fi

phase8_require_root
for command in python3 p4c-bm2-ss simple_switch simple_switch_CLI mn mnexec \
               tcpdump iperf3 ping sha256sum; do
  require_command "$command"
done

ENV_DIR="${PROJECT_ROOT}/results/environment/phase8_host"
"${PROJECT_ROOT}/scripts/collect_environment.sh" \
  --output "$ENV_DIR" --overwrite
phase8_nonempty "${ENV_DIR}/environment_summary.json"
phase8_pass PH8-001 \
  "Environment and toolchain metadata captured." \
  "results/environment/phase8_host"

VALIDATION_LOG="${PHASE8_OUTPUT}/logs/configuration_validation.log"
python3 "${PROJECT_ROOT}/topology/topology.py" \
  --config "${PROJECT_ROOT}/config/experiment_config.yaml" \
  --validate-only > "$VALIDATION_LOG" 2>&1

grep -q "index 257" "$VALIDATION_LOG"
grep -q "index 514" "$VALIDATION_LOG"
grep -q "index 771" "$VALIDATION_LOG"
grep -q "R=99" "$VALIDATION_LOG"
grep -q "R=100" "$VALIDATION_LOG"

(
  cd "${PROJECT_ROOT}/scripts"
  sha256sum -c checksums_phase5.sha256
)
(
  cd "${PROJECT_ROOT}/analysis"
  sha256sum -c checksums_phase6.sha256
)
(
  cd "${PROJECT_ROOT}"
  sha256sum -c p4/checksums_phase7.sha256
)
(
  cd "${PROJECT_ROOT}/tests"
  sha256sum -c checksums_phase8.sha256
)

phase8_pass PH8-002 \
  "Configuration, host indices, threshold constants, and inherited checksums validated." \
  "results/phase8/logs/configuration_validation.log"
