#!/usr/bin/env bash
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "${SCRIPT_DIR}/common.sh"
load_runtime_config

SUITE="smoke"
REPETITIONS=1
DRY_RUN=0
OVERWRITE=0
STOP_ON_FAILURE=0
SKIP_COMPILE_AFTER_FIRST=1
REFILL_LOW=50
REFILL_NEAR=100
REFILL_HIGH=250

usage() {
  cat <<'EOF'
Usage: sudo scripts/run_suite.sh [options]

Options:
  --suite smoke|cost-sweep|threshold|baselines|burst|mixed|all
  --repetitions N
  --refill-low N
  --refill-near N
  --refill-high N
  --overwrite
  --stop-on-failure
  --compile-every-trial
  --dry-run

The burst refill values are target-specific placeholders. Recalibrate them
from observed packet timing before final Phase 9 execution.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --suite) SUITE="$2"; shift 2 ;;
    --repetitions) REPETITIONS="$2"; shift 2 ;;
    --refill-low) REFILL_LOW="$2"; shift 2 ;;
    --refill-near) REFILL_NEAR="$2"; shift 2 ;;
    --refill-high) REFILL_HIGH="$2"; shift 2 ;;
    --overwrite) OVERWRITE=1; shift ;;
    --stop-on-failure) STOP_ON_FAILURE=1; shift ;;
    --compile-every-trial) SKIP_COMPILE_AFTER_FIRST=0; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "Unknown argument: $1" ;;
  esac
done

case "$SUITE" in
  smoke|cost-sweep|threshold|baselines|burst|mixed|all) ;;
  *) die "Unsupported suite: $SUITE" ;;
esac
[[ "$REPETITIONS" =~ ^[1-9][0-9]*$ ]] || die "--repetitions must be positive"

RUN_LOG_DIR="$SG_SUITE_LOGS"
mkdir -p "$RUN_LOG_DIR"
SUITE_LOG="${RUN_LOG_DIR}/${SUITE}_$(date -u +%Y%m%dT%H%M%SZ).csv"
printf 'trial_id,status,exit_code\n' > "$SUITE_LOG"

declare -A COMPILED_VARIANTS=()
run_one() {
  local trial_id="$1"
  shift
  local args=(--trial-id "$trial_id" "$@")
  local variant="guarded"
  local previous=""
  for item in "$@"; do
    if [[ "$previous" = "--variant" ]]; then
      variant="$item"
      break
    fi
    previous="$item"
  done
  [[ "$DRY_RUN" -eq 1 ]] && args+=(--dry-run)
  [[ "$OVERWRITE" -eq 1 ]] && args+=(--overwrite)
  if [[ "$SKIP_COMPILE_AFTER_FIRST" -eq 1 && "${COMPILED_VARIANTS[$variant]:-0}" -eq 1 ]]; then
    args+=(--skip-compile)
  fi

  set +e
  "${SCRIPT_DIR}/run_trial.sh" "${args[@]}"
  local rc=$?
  set -e
  local status="PASS"
  [[ "$rc" -eq 0 ]] || status="FAIL"
  printf '%s,%s,%s\n' "$trial_id" "$status" "$rc" >> "$SUITE_LOG"
  if [[ "$rc" -eq 0 ]]; then
    COMPILED_VARIANTS["$variant"]=1
  fi
  if [[ "$rc" -ne 0 && "$STOP_ON_FAILURE" -eq 1 ]]; then
    exit "$rc"
  fi
}

run_smoke() {
  for rep in $(seq 1 "$REPETITIONS"); do
    run_one "SMOKE_R099_REP${rep}" --variant guarded --traffic salr --complexity 99 --refill-rate 0 --count 1 --repetition "$rep"
    run_one "SMOKE_R100_REP${rep}" --variant guarded --traffic salr --complexity 100 --refill-rate 0 --count 1 --repetition "$rep"
    run_one "SMOKE_ICMP_REP${rep}" --variant guarded --traffic ping --count 10 --interval 0.05 --repetition "$rep"
  done
}

run_cost_sweep() {
  local values=(0 10 20 30 40 50 60 70 80 90 95 98 99 100 101 120 150 200 255)
  for rep in $(seq 1 "$REPETITIONS"); do
    for r in "${values[@]}"; do
      run_one "COST_R$(printf '%03d' "$r")_REP${rep}" --variant guarded --traffic salr --complexity "$r" --refill-rate 0 --count 1 --repetition "$rep"
    done
  done
}

run_threshold() {
  for rep in $(seq 1 "$REPETITIONS"); do
    for r in 95 96 97 98 99 100 101 102; do
      run_one "THRESHOLD_R$(printf '%03d' "$r")_REP${rep}" --variant guarded --traffic salr --complexity "$r" --refill-rate 0 --count 1 --repetition "$rep"
    done
  done
}

run_baselines() {
  for rep in $(seq 1 "$REPETITIONS"); do
    run_one "PING_GUARDED_REP${rep}" --variant guarded --traffic ping --count 100 --interval 0.01 --refill-rate "$REFILL_HIGH" --repetition "$rep"
    run_one "TCP_GUARDED_REP${rep}" --variant guarded --traffic tcp_iperf --duration 20 --refill-rate "$REFILL_HIGH" --repetition "$rep"
    run_one "TCP_VANILLA_REP${rep}" --variant vanilla --traffic tcp_iperf --duration 20 --refill-rate 0 --repetition "$rep"
    run_one "UDP_GUARDED_REP${rep}" --variant guarded --traffic udp_iperf --duration 20 --udp-bandwidth 10M --refill-rate "$REFILL_HIGH" --repetition "$rep"
  done
}

run_burst() {
  for rep in $(seq 1 "$REPETITIONS"); do
    run_one "BURST_R020_LOW_REP${rep}" --variant guarded --traffic salr --complexity 20 --refill-rate "$REFILL_LOW" --salr-mode burst --count 500 --repetition "$rep"
    run_one "BURST_R020_NEAR_REP${rep}" --variant guarded --traffic salr --complexity 20 --refill-rate "$REFILL_NEAR" --salr-mode burst --count 500 --repetition "$rep"
    run_one "BURST_R020_HIGH_REP${rep}" --variant guarded --traffic salr --complexity 20 --refill-rate "$REFILL_HIGH" --salr-mode burst --count 500 --repetition "$rep"
  done
}

run_mixed() {
  for rep in $(seq 1 "$REPETITIONS"); do
    run_one "MIX_TCP_SALR_VANILLA_REP${rep}" --variant vanilla --traffic mixed --complexity 50 --refill-rate 0 --salr-mode burst --count 500 --duration 20 --attack-delay 5 --repetition "$rep"
    run_one "MIX_TCP_SALR_GUARDED_REP${rep}" --variant guarded --traffic mixed --complexity 50 --refill-rate "$REFILL_LOW" --salr-mode burst --count 500 --duration 20 --attack-delay 5 --repetition "$rep"
  done
}

case "$SUITE" in
  smoke) run_smoke ;;
  cost-sweep) run_cost_sweep ;;
  threshold) run_threshold ;;
  baselines) run_baselines ;;
  burst) run_burst ;;
  mixed) run_mixed ;;
  all)
    run_smoke
    run_cost_sweep
    run_threshold
    run_baselines
    run_burst
    run_mixed
    ;;
esac

printf 'Suite log: %s\n' "$SUITE_LOG"
