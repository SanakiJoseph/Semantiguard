#!/usr/bin/env bash
set -Eeuo pipefail

PHASE8_TEST_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${PHASE8_TEST_DIR}/.." && pwd)"
# shellcheck source=../scripts/common.sh
source "${PROJECT_ROOT}/scripts/common.sh"

PHASE8_CONFIG="${PHASE8_CONFIG:-${PHASE8_TEST_DIR}/phase8_config.yaml}"
PHASE8_OUTPUT="${PROJECT_ROOT}/$(python3 - "$PHASE8_CONFIG" <<'PY'
import sys, yaml
cfg = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
print(cfg["output_directory"])
PY
)"
PHASE8_RECORD="${PROJECT_ROOT}/$(python3 - "$PHASE8_CONFIG" <<'PY'
import sys, yaml
cfg = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
print(cfg["record_output"])
PY
)"
PHASE8_TEMPLATE="${PROJECT_ROOT}/$(python3 - "$PHASE8_CONFIG" <<'PY'
import sys, yaml
cfg = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
print(cfg["record_template"])
PY
)"

phase8_cfg() {
  local expression="$1"
  python3 - "$PHASE8_CONFIG" "$expression" <<'PY'
import sys, yaml
cfg = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
value = cfg
for token in sys.argv[2].split("."):
    value = value[token]
if isinstance(value, bool):
    print("true" if value else "false")
else:
    print(value)
PY
}

phase8_init() {
  mkdir -p "${PHASE8_OUTPUT}/logs" "${PHASE8_OUTPUT}/evidence"
  if [[ ! -f "$PHASE8_RECORD" ]]; then
    cp "$PHASE8_TEMPLATE" "$PHASE8_RECORD"
  fi
}

phase8_record() {
  local test_id="$1"
  local status="$2"
  local observed="$3"
  local evidence="$4"
  local corrective="${5:-}"
  phase8_init
  python3 "${PHASE8_TEST_DIR}/update_phase8_record.py" \
    --record "$PHASE8_RECORD" \
    --test-id "$test_id" \
    --status "$status" \
    --observed-result "$observed" \
    --evidence "$evidence" \
    --corrective-action "$corrective"
}

phase8_pass() {
  phase8_record "$1" PASS "$2" "$3" ""
}

phase8_fail() {
  phase8_record "$1" FAIL "$2" "$3" "${4:-Inspect the recorded evidence and rerun the affected test.}"
}

phase8_trial_dir() {
  printf '%s/results/trials/%s\n' "$PROJECT_ROOT" "$1"
}

phase8_require_root() {
  [[ "$EUID" -eq 0 ]] || die "Phase 8 live integration tests must run as root."
}

phase8_ensure_json() {
  local variant="$1"
  local path
  path="$(variant_json "$variant")"
  [[ -s "$path" ]] || die "Compiled ${variant} JSON is missing: $path"
}

phase8_run_trial() {
  local trial_rc=0

  if "${PROJECT_ROOT}/scripts/run_trial.sh"       "$@"       --overwrite       --skip-compile
  then
    trial_rc=0
  else
    trial_rc=$?
  fi

  # Establish a complete process and namespace barrier before another
  # Mininet/BMv2 trial is allowed to start.
  phase8_cleanup

  local clean=0

  for _ in $(seq 1 150); do
    if ! pgrep -f "${PROJECT_ROOT}/topology/topology.py.*--no-cli"           >/dev/null 2>&1        && ! pgrep -x simple_switch >/dev/null 2>&1        && ! pgrep -f 'mininet:h[123]' >/dev/null 2>&1        && ! ss -ltn 2>/dev/null |
          grep -qE ':9090([[:space:]]|$)'
    then
      clean=1
      break
    fi

    sleep 0.1
  done

  if [[ "$clean" -ne 1 ]]; then
    phase8_cleanup
    mn -c </dev/null >/dev/null 2>&1 || true
    fuser -k 9090/tcp 2>/dev/null || true
    sleep 1
  fi

  # A short settling interval prevents a previous Mininet teardown from
  # overlapping creation of the next host interfaces.
  sleep 1

  return "$trial_rc"
}

phase8_cleanup() {
  "${PROJECT_ROOT}/scripts/cleanup_trial.sh" --force >/dev/null 2>&1 || true
}

phase8_nonempty() {
  [[ -s "$1" ]] || die "Required nonempty file missing: $1"
}
