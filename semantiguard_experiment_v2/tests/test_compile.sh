#!/usr/bin/env bash
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/phase8_common.sh"
DRY_RUN=0
[[ "${1:-}" == "--dry-run" ]] && DRY_RUN=1
phase8_init

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "Would compile guarded and vanilla P4 and validate both JSON outputs."
  exit 0
fi

require_command p4c-bm2-ss
mkdir -p "${PROJECT_ROOT}/build" "${PHASE8_OUTPUT}/logs"

set +e
p4c-bm2-ss --p4v 16 \
  -o "${PROJECT_ROOT}/build/main_guarded.json" \
  "${PROJECT_ROOT}/p4/main_guarded.p4" \
  > "${PHASE8_OUTPUT}/logs/guarded_compile.log" 2>&1
guarded_rc=$?
set -e
if [[ "$guarded_rc" -ne 0 || ! -s "${PROJECT_ROOT}/build/main_guarded.json" ]]; then
  phase8_fail PH8-003 "Guarded compilation failed." \
    "results/phase8/logs/guarded_compile.log" \
    "Resolve compiler errors and rerun PH8-003."
  exit 1
fi
python3 -m json.tool "${PROJECT_ROOT}/build/main_guarded.json" >/dev/null
phase8_pass PH8-003 "Guarded P4 compiled to valid BMv2 JSON." \
  "build/main_guarded.json; results/phase8/logs/guarded_compile.log"

set +e
p4c-bm2-ss --p4v 16 \
  -o "${PROJECT_ROOT}/build/main_vanilla.json" \
  "${PROJECT_ROOT}/p4/main_vanilla.p4" \
  > "${PHASE8_OUTPUT}/logs/vanilla_compile.log" 2>&1
vanilla_rc=$?
set -e
if [[ "$vanilla_rc" -ne 0 || ! -s "${PROJECT_ROOT}/build/main_vanilla.json" ]]; then
  phase8_fail PH8-004 "Vanilla compilation failed." \
    "results/phase8/logs/vanilla_compile.log" \
    "Resolve compiler errors and rerun PH8-004."
  exit 1
fi
python3 -m json.tool "${PROJECT_ROOT}/build/main_vanilla.json" >/dev/null
phase8_pass PH8-004 "Vanilla P4 compiled to valid BMv2 JSON." \
  "build/main_vanilla.json; results/phase8/logs/vanilla_compile.log"
