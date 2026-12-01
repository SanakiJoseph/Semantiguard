#!/usr/bin/env bash
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/phase8_common.sh"
DRY_RUN=0
[[ "${1:-}" == "--dry-run" ]] && DRY_RUN=1
phase8_init

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "Would start guarded topology, verify h1→h2 and h3→h2, and dump ipv4_lpm."
  exit 0
fi

phase8_require_root
phase8_ensure_json guarded
EVIDENCE="${PHASE8_OUTPUT}/evidence/forwarding"
rm -rf "$EVIDENCE"
mkdir -p "$EVIDENCE"
phase8_cleanup

TOPO_PID=""
cleanup() {
  set +e
  [[ -n "$TOPO_PID" ]] && kill -TERM "$TOPO_PID" 2>/dev/null
  phase8_cleanup
}
trap cleanup EXIT

python3 "${PROJECT_ROOT}/topology/topology.py" \
  --config "${PROJECT_ROOT}/config/experiment_config.yaml" \
  --json "${PROJECT_ROOT}/build/main_guarded.json" \
  --no-cli > "${EVIDENCE}/topology.log" 2>&1 &
TOPO_PID=$!

wait_for_switch_cli 25 || {
  phase8_fail PH8-005 "Switch CLI did not become ready." \
    "results/phase8/evidence/forwarding/topology.log"
  exit 1
}
for host in h1 h2 h3; do
  if ! wait_for_host_namespace "$host" 45; then
    phase8_fail PH8-005 "Mininet namespace did not become ready for ${host}." "results/phase8/evidence/forwarding/topology.log"
    exit 1
  fi
done

if ! kill -0 "$TOPO_PID" 2>/dev/null; then
  phase8_fail PH8-005 "The background topology exited before forwarding probes began." "results/phase8/evidence/forwarding/topology.log"
  exit 1
fi

# Warm-up probes are excluded from the measured forwarding check.
# Running host_exec inside a subshell prevents its internal exit command from
# terminating the entire PH8-005 script before phase8_fail can update the record.
( host_exec h1 ping -n -c 1 -W 1 10.0.2.2 ) >/dev/null 2>&1 || true
( host_exec h3 ping -n -c 1 -W 1 10.0.2.2 ) >/dev/null 2>&1 || true
sleep 1

if ! kill -0 "$TOPO_PID" 2>/dev/null; then
  phase8_fail PH8-005 "The background topology exited during forwarding warm-up." "results/phase8/evidence/forwarding/topology.log"
  exit 1
fi

# Preserve output for the explicit assertions below.
( host_exec h1 ping -n -c 3 -W 1 10.0.2.2 ) > "${EVIDENCE}/h1_to_h2_ping.txt" 2>&1 || true
( host_exec h3 ping -n -c 3 -W 1 10.0.2.2 ) > "${EVIDENCE}/h3_to_h2_ping.txt" 2>&1 || true

if ! grep -Eq '(^|[[:space:]])0(\.0+)?% packet loss' "${EVIDENCE}/h1_to_h2_ping.txt"; then
  phase8_fail PH8-005 "h1 to h2 measured ping was not loss-free after warm-up." "results/phase8/evidence/forwarding/h1_to_h2_ping.txt"
  exit 1
fi

if ! grep -Eq '(^|[[:space:]])0(\.0+)?% packet loss' "${EVIDENCE}/h3_to_h2_ping.txt"; then
  phase8_fail PH8-005 "h3 to h2 measured ping was not loss-free after warm-up." "results/phase8/evidence/forwarding/h3_to_h2_ping.txt"
  exit 1
fi

# This BMv2 CLI exits when standard input reaches EOF and does not accept
# the interactive command "quit".
if ! printf 'table_dump MyIngress.ipv4_lpm\n' | \
  simple_switch_CLI --thrift-port 9090 \
  > "${EVIDENCE}/ipv4_lpm_dump.txt" 2>&1; then
  phase8_fail PH8-005 \
    "The BMv2 ipv4_lpm table could not be dumped." \
    "results/phase8/evidence/forwarding/ipv4_lpm_dump.txt"
  exit 1
fi

# Support both dotted-decimal and hexadecimal BMv2 CLI representations.
if ! grep -Eqi '10\.0\.1\.1|0a000101/32' \
  "${EVIDENCE}/ipv4_lpm_dump.txt"; then
  phase8_fail PH8-005 \
    "The forwarding table is missing the h1 destination entry." \
    "results/phase8/evidence/forwarding/ipv4_lpm_dump.txt"
  exit 1
fi

if ! grep -Eqi '10\.0\.2\.2|0a000202/32' \
  "${EVIDENCE}/ipv4_lpm_dump.txt"; then
  phase8_fail PH8-005 \
    "The forwarding table is missing the h2 destination entry." \
    "results/phase8/evidence/forwarding/ipv4_lpm_dump.txt"
  exit 1
fi

if ! grep -Eqi '10\.0\.3\.3|0a000303/32' \
  "${EVIDENCE}/ipv4_lpm_dump.txt"; then
  phase8_fail PH8-005 \
    "The forwarding table is missing the h3 destination entry." \
    "results/phase8/evidence/forwarding/ipv4_lpm_dump.txt"
  exit 1
fi

phase8_pass PH8-005 \
  "Guarded topology forwarded h1→h2 and h3→h2 with zero observed ping loss." \
  "results/phase8/evidence/forwarding"
