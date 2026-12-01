#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/phase8_common.sh"

DRY_RUN=0
[[ "${1:-}" == "--dry-run" ]] && DRY_RUN=1

phase8_init

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "Would start the guarded topology and verify all four registers at h1, h2, and h3."
  exit 0
fi

phase8_require_root
phase8_ensure_json guarded

EVIDENCE="${PHASE8_OUTPUT}/evidence/register_reset"

rm -rf "$EVIDENCE"
mkdir -p "$EVIDENCE"

phase8_cleanup

TOPO_PID=""

cleanup() {
  set +e

  if [[ -n "$TOPO_PID" ]] && kill -0 "$TOPO_PID" 2>/dev/null; then
    kill -TERM "$TOPO_PID" 2>/dev/null || true

    for _ in $(seq 1 100); do
      kill -0 "$TOPO_PID" 2>/dev/null || break
      sleep 0.1
    done

    kill -KILL "$TOPO_PID" 2>/dev/null || true
  fi

  phase8_cleanup
  return 0
}

trap cleanup EXIT

python3 "${PROJECT_ROOT}/topology/topology.py" \
  --config "${PROJECT_ROOT}/config/experiment_config.yaml" \
  --json "${PROJECT_ROOT}/build/main_guarded.json" \
  --no-cli \
  > "${EVIDENCE}/topology.log" 2>&1 &

TOPO_PID=$!

if ! wait_for_switch_cli 45; then
  phase8_fail PH8-006 \
    "The BMv2 CLI did not become ready for the register-reset test." \
    "results/phase8/evidence/register_reset/topology.log"
  exit 1
fi

for host in h1 h2 h3; do
  if ! wait_for_host_namespace "$host" 45; then
    phase8_fail PH8-006 \
      "The Mininet namespace did not become ready for ${host}." \
      "results/phase8/evidence/register_reset/topology.log"
    exit 1
  fi
done

if ! kill -0 "$TOPO_PID" 2>/dev/null; then
  phase8_fail PH8-006 \
    "The background topology exited before register reset." \
    "results/phase8/evidence/register_reset/topology.log"
  exit 1
fi

if ! "${PROJECT_ROOT}/scripts/reset_switch_state.sh" \
  --variant guarded \
  --refill-rate 0 \
  --output "$EVIDENCE"
then
  phase8_fail PH8-006 \
    "BMv2 register or counter reset failed." \
    "results/phase8/evidence/register_reset/reset_cli_output.txt"
  exit 1
fi

if ! python3 - "$EVIDENCE/reset_verification.json" <<'PY'
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
data = json.loads(path.read_text(encoding="utf-8"))

assert data["status"] == "PASS", data

for host in ("h1", "h2", "h3"):
    values = data["registers"][host]["values"]

    assert values["budget"] == 100000, (host, values)
    assert values["last_admitted_timestamp"] == 0, (host, values)
    assert values["refill_rate"] == 0, (host, values)
    assert values["initialization_flag"] == 0, (host, values)
PY
then
  phase8_fail PH8-006 \
    "Register values did not match the required reset state." \
    "results/phase8/evidence/register_reset/reset_verification.json"
  exit 1
fi

phase8_pass PH8-006 \
  "All guarded registers reset and read back correctly at indices 257, 514, and 771." \
  "results/phase8/evidence/register_reset/reset_verification.json"
