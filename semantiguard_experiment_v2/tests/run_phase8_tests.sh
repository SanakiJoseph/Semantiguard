#!/usr/bin/env bash
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/phase8_common.sh"

DRY_RUN=0
ONLY="all"
RESET_RECORD=0

usage() {
  cat <<'EOF'
Usage: sudo -E tests/run_phase8_tests.sh [options]

Options:
  --dry-run                 Print every test plan without touching Mininet.
  --only NAME               all, preflight, compile, forwarding, reset,
                            counters, boundary, timestamp, telemetry,
                            comparator, analysis, cleanup
  --reset-record            Replace the live record with the NOT_RUN template.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    --only) ONLY="$2"; shift 2 ;;
    --reset-record) RESET_RECORD=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "Unknown option: $1" ;;
  esac
done

phase8_init
if [[ "$RESET_RECORD" -eq 1 ]]; then
  cp "$PHASE8_TEMPLATE" "$PHASE8_RECORD"
fi

arg=()
[[ "$DRY_RUN" -eq 1 ]] && arg=(--dry-run)

run_named() {
  case "$1" in
    preflight) "${SCRIPT_DIR}/phase8_preflight.sh" "${arg[@]}" ;;
    compile) "${SCRIPT_DIR}/test_compile.sh" "${arg[@]}" ;;
    forwarding) "${SCRIPT_DIR}/test_forwarding.sh" "${arg[@]}" ;;
    reset) "${SCRIPT_DIR}/test_register_reset.sh" "${arg[@]}" ;;
    counters) "${SCRIPT_DIR}/test_protocol_counters.sh" "${arg[@]}" ;;
    boundary) "${SCRIPT_DIR}/test_salr_boundary.sh" "${arg[@]}" ;;
    timestamp) "${SCRIPT_DIR}/test_timestamp_accounting.sh" "${arg[@]}" ;;
    telemetry) "${SCRIPT_DIR}/test_telemetry_pcap.sh" "${arg[@]}" ;;
    comparator) "${SCRIPT_DIR}/test_vanilla_mixed.sh" "${arg[@]}" ;;
    analysis) "${SCRIPT_DIR}/test_result_validation.sh" "${arg[@]}" ;;
    cleanup) "${SCRIPT_DIR}/test_cleanup.sh" "${arg[@]}" ;;
    *) die "Unknown Phase 8 test group: $1" ;;
  esac
}

if [[ "$ONLY" != "all" ]]; then
  run_named "$ONLY"
else
  for name in preflight compile forwarding reset counters boundary timestamp \
              telemetry comparator analysis cleanup; do
    log "Phase 8 group: $name"
    run_named "$name"
  done
fi

if [[ "$DRY_RUN" -eq 0 ]]; then
  python3 "${SCRIPT_DIR}/summarize_phase8.py" \
    --record "$PHASE8_RECORD" \
    --output "${PHASE8_OUTPUT}/phase8_summary.json"
fi
