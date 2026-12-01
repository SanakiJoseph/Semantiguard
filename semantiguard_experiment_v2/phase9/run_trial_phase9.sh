#!/usr/bin/env bash
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "${SCRIPT_DIR}/../scripts/common.sh"
load_runtime_config

TRIAL_ID=""
VARIANT="guarded"
TRAFFIC="salr"
COMPLEXITY=20
REFILL_RATE=0
LEGITIMATE_REFILL_RATE=""
COUNT=1
DURATION=20
INTERVAL=0
RATE_PPS=""
SALR_MODE="standard"
BURST_SIZE=50
GAP_SECONDS=0.5
UDP_BANDWIDTH="10M"
REPETITION=1
WARMUP_SECONDS=2
TAIL_SECONDS=3
ATTACK_DELAY=5
TELEMETRY_INTERVAL=""
TELEMETRY_DURATION=""
OUTPUT_DIR=""
OVERWRITE=0
SKIP_COMPILE=0
NO_PCAP=0
DRY_RUN=0
KEEP_TOPOLOGY=0

usage() {
  cat <<'EOF'
Usage: sudo scripts/run_trial.sh --trial-id ID [options]

Core options:
  --variant guarded|vanilla
  --traffic salr|icmp|udp|tcp_syn|ping|tcp_iperf|udp_iperf|mixed
  --complexity R
  --refill-rate N                  Attack-source (h1) refill rate
  --legitimate-refill-rate N       Legitimate-source (h3) refill rate
  --count N
  --duration SECONDS
  --repetition N
  --output DIR
  --overwrite
  --skip-compile
  --no-pcap
  --dry-run

SALR options:
  --salr-mode standard|burst|pulse|rate-controlled
  --interval SECONDS
  --rate-pps PPS
  --burst-size N
  --gap-seconds SECONDS

Mixed/performance options:
  --udp-bandwidth RATE
  --attack-delay SECONDS
  --warmup-seconds SECONDS
  --tail-seconds SECONDS
  --telemetry-interval SECONDS
  --telemetry-duration SECONDS

The runner creates a complete result bundle and always cleans the topology
unless --keep-topology is explicitly supplied for debugging.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --trial-id) TRIAL_ID="$2"; shift 2 ;;
    --variant) VARIANT="$2"; shift 2 ;;
    --traffic) TRAFFIC="$2"; shift 2 ;;
    --complexity|-R) COMPLEXITY="$2"; shift 2 ;;
    --refill-rate) REFILL_RATE="$2"; shift 2 ;;
    --legitimate-refill-rate) LEGITIMATE_REFILL_RATE="$2"; shift 2 ;;
    --count) COUNT="$2"; shift 2 ;;
    --duration) DURATION="$2"; shift 2 ;;
    --interval) INTERVAL="$2"; shift 2 ;;
    --rate-pps) RATE_PPS="$2"; shift 2 ;;
    --salr-mode) SALR_MODE="$2"; shift 2 ;;
    --burst-size) BURST_SIZE="$2"; shift 2 ;;
    --gap-seconds) GAP_SECONDS="$2"; shift 2 ;;
    --udp-bandwidth) UDP_BANDWIDTH="$2"; shift 2 ;;
    --repetition) REPETITION="$2"; shift 2 ;;
    --warmup-seconds) WARMUP_SECONDS="$2"; shift 2 ;;
    --tail-seconds) TAIL_SECONDS="$2"; shift 2 ;;
    --attack-delay) ATTACK_DELAY="$2"; shift 2 ;;
    --telemetry-interval) TELEMETRY_INTERVAL="$2"; shift 2 ;;
    --telemetry-duration) TELEMETRY_DURATION="$2"; shift 2 ;;
    --output) OUTPUT_DIR="$2"; shift 2 ;;
    --overwrite) OVERWRITE=1; shift ;;
    --skip-compile) SKIP_COMPILE=1; shift ;;
    --no-pcap) NO_PCAP=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    --keep-topology) KEEP_TOPOLOGY=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "Unknown argument: $1" ;;
  esac
done

[[ -n "$TRIAL_ID" ]] || die "--trial-id is required"
TRIAL_ID="$(sanitize_id "$TRIAL_ID")"
[[ "$VARIANT" = "guarded" || "$VARIANT" = "vanilla" ]] || die "--variant must be guarded or vanilla"
case "$TRAFFIC" in
  salr|icmp|udp|tcp_syn|ping|tcp_iperf|udp_iperf|mixed) ;;
  *) die "Unsupported --traffic: $TRAFFIC" ;;
esac
case "$SALR_MODE" in
  standard|burst|pulse|rate-controlled) ;;
  *) die "Unsupported --salr-mode: $SALR_MODE" ;;
esac
[[ "$COMPLEXITY" =~ ^[0-9]+$ ]] && (( COMPLEXITY <= 65535 )) || die "--complexity must be 0..65535"
[[ "$REFILL_RATE" =~ ^[0-9]+$ ]] || die "--refill-rate must be non-negative"
LEGITIMATE_REFILL_RATE="${LEGITIMATE_REFILL_RATE:-$REFILL_RATE}"
[[ "$LEGITIMATE_REFILL_RATE" =~ ^[0-9]+$ ]] || die "--legitimate-refill-rate must be non-negative"
[[ "$COUNT" =~ ^[1-9][0-9]*$ ]] || die "--count must be positive"
[[ "$REPETITION" =~ ^[1-9][0-9]*$ ]] || die "--repetition must be positive"

if [[ -z "$OUTPUT_DIR" ]]; then
  OUTPUT_DIR="${SG_TRIAL_RESULTS}/${TRIAL_ID}"
fi
TELEMETRY_INTERVAL="${TELEMETRY_INTERVAL:-$SG_TELEMETRY_INTERVAL}"

if [[ -z "$TELEMETRY_DURATION" ]]; then
  TELEMETRY_DURATION="$(python3 - "$TRAFFIC" "$DURATION" "$WARMUP_SECONDS" "$TAIL_SECONDS" "$ATTACK_DELAY" <<'PY'
import sys
traffic = sys.argv[1]
duration, warmup, tail, attack_delay = map(float, sys.argv[2:])
if traffic in {"tcp_iperf", "udp_iperf", "mixed", "ping"}:
    value = warmup + duration + tail + (attack_delay if traffic == "mixed" else 0)
else:
    value = max(10.0, warmup + tail + 5.0)
print(f"{value:.3f}")
PY
)"
fi

PLAN_JSON="$(python3 - "$TRIAL_ID" "$VARIANT" "$TRAFFIC" "$COMPLEXITY" "$REFILL_RATE" "$LEGITIMATE_REFILL_RATE" "$COUNT" "$DURATION" "$INTERVAL" "$RATE_PPS" "$SALR_MODE" "$BURST_SIZE" "$GAP_SECONDS" "$UDP_BANDWIDTH" "$REPETITION" "$WARMUP_SECONDS" "$TAIL_SECONDS" "$ATTACK_DELAY" "$TELEMETRY_INTERVAL" "$TELEMETRY_DURATION" "$OUTPUT_DIR" "$NO_PCAP" <<'PY'
import json, sys
keys = [
    "trial_id","variant","traffic","complexity","refill_rate","legitimate_refill_rate","count","duration_seconds",
    "interval_seconds","rate_pps","salr_mode","burst_size","gap_seconds","udp_bandwidth",
    "repetition","warmup_seconds","tail_seconds","attack_delay_seconds",
    "telemetry_interval_seconds","telemetry_duration_seconds","output_directory","pcap_disabled"
]
values = sys.argv[1:]
numeric_int = {"complexity","refill_rate","legitimate_refill_rate","count","burst_size","repetition","pcap_disabled"}
numeric_float = {
    "duration_seconds","interval_seconds","gap_seconds","warmup_seconds","tail_seconds",
    "attack_delay_seconds","telemetry_interval_seconds","telemetry_duration_seconds"
}
result = {}
for key, value in zip(keys, values):
    if key in numeric_int:
        result[key] = int(value)
    elif key in numeric_float:
        result[key] = float(value)
    elif key == "rate_pps":
        result[key] = None if value == "" else float(value)
    else:
        result[key] = value
print(json.dumps(result, indent=2, sort_keys=True))
PY
)"

if [[ "$DRY_RUN" -eq 1 ]]; then
  printf '%s\n' "$PLAN_JSON"
  printf '\nPlanned lifecycle:\n'
  printf '  1. Compile %s P4 variant%s\n' "$VARIANT" "$([[ "$SKIP_COMPILE" -eq 1 ]] && printf ' (skipped)' || true)"
  printf '  2. Start topology and load forwarding rules\n'
  printf '  3. Reset registers/counters and verify state\n'
  printf '  4. Start telemetry and packet captures\n'
  printf '  5. Run %s traffic\n' "$TRAFFIC"
  printf '  6. Export final switch state and validate telemetry\n'
  printf '  7. Clean all trial processes\n'
  exit 0
fi

require_root
for command in python3 mn mnexec "$SG_CLI"; do
  require_command "$command"
done
[[ "$NO_PCAP" -eq 1 ]] || require_command tcpdump
case "$TRAFFIC" in
  tcp_iperf|udp_iperf|mixed) require_command iperf3 ;;
  ping) require_command ping ;;
esac

if [[ -e "$OUTPUT_DIR" ]]; then
  [[ "$OVERWRITE" -eq 1 ]] || die "Trial directory exists; use --overwrite: $OUTPUT_DIR"
  rm -rf "$OUTPUT_DIR"
fi
mkdir -p "$OUTPUT_DIR"/{environment,state,pcap,logs,pids,traffic}
printf '%s\n' "$PLAN_JSON" > "${OUTPUT_DIR}/trial_plan.json"
touch "${OUTPUT_DIR}/RUNNING"

STATUS="FAILED"
FAILURE_REASON=""
TOPOLOGY_PID=""

finalize() {
  local exit_code=$?
  set +e
  if [[ "$KEEP_TOPOLOGY" -ne 1 ]]; then
    "${PROJECT_ROOT}/scripts/cleanup_trial.sh"       --pid-dir "${OUTPUT_DIR}/pids"       --force       </dev/null >/dev/null 2>&1 || true
  fi
  if [[ -f "$SG_SWITCH_LOG" ]]; then
    cp "$SG_SWITCH_LOG" "${OUTPUT_DIR}/logs/switch.log" 2>/dev/null || true
  fi
  rm -f "${OUTPUT_DIR}/RUNNING"
  if [[ "$exit_code" -eq 0 && "$STATUS" = "COMPLETE" ]]; then
    touch "${OUTPUT_DIR}/COMPLETE"
  else
    touch "${OUTPUT_DIR}/FAILED"
    [[ -n "$FAILURE_REASON" ]] && printf '%s\n' "$FAILURE_REASON" > "${OUTPUT_DIR}/failure_reason.txt"
  fi
}
trap finalize EXIT
trap 'FAILURE_REASON="Interrupted by signal"; exit 130' INT TERM

"${PROJECT_ROOT}/scripts/cleanup_trial.sh" --force >/dev/null 2>&1 || true
"${PROJECT_ROOT}/scripts/collect_environment.sh" --output "${OUTPUT_DIR}/environment" --overwrite

if [[ "$SKIP_COMPILE" -ne 1 ]]; then
  compile_variant "$VARIANT"
fi
JSON_PATH="$(variant_json "$VARIANT")"
[[ -f "$JSON_PATH" ]] || die "Compiled BMv2 JSON missing: $JSON_PATH"

log "Starting topology for trial ${TRIAL_ID}"
python3 "${PROJECT_ROOT}/topology/topology.py" \
  --config "$CONFIG_FILE" \
  --json "$JSON_PATH" \
  --no-cli \
  > "${OUTPUT_DIR}/logs/topology.log" 2>&1 &
TOPOLOGY_PID=$!
write_pid_file "${OUTPUT_DIR}/pids" topology "$TOPOLOGY_PID"

if ! wait_for_switch_cli "$SG_STARTUP_TIMEOUT"; then
  FAILURE_REASON="BMv2 CLI did not become ready"
  die "$FAILURE_REASON"
fi
for host in h1 h2 h3; do
  if ! wait_for_host_namespace "$host" "$SG_STARTUP_TIMEOUT"; then
    FAILURE_REASON="Mininet namespace did not become ready for ${host}"
    die "$FAILURE_REASON"
  fi
done

"${PROJECT_ROOT}/scripts/reset_switch_state.sh" \
  --variant "$VARIANT" \
  --refill-rate "$REFILL_RATE" \
  --output "${OUTPUT_DIR}/state"

if [[ "$VARIANT" = "guarded" && "$LEGITIMATE_REFILL_RATE" != "$REFILL_RATE" ]]; then
  "${PROJECT_ROOT}/phase9/set_source_refill_rate.sh" \
    --host h3 \
    --refill-rate "$LEGITIMATE_REFILL_RATE" \
    --output "${OUTPUT_DIR}/state/phase9_refill_override_h3.json"
fi

"${PROJECT_ROOT}/scripts/export_switch_state.sh" \
  --variant "$VARIANT" \
  --label initial \
  --output "${OUTPUT_DIR}/state"

if [[ "$NO_PCAP" -ne 1 ]]; then
  for port in 1 2 3; do
    tcpdump -U -n -s 0 -i "s1-eth${port}" \
      -w "${OUTPUT_DIR}/pcap/s1-eth${port}.pcap" \
      > "${OUTPUT_DIR}/logs/tcpdump_s1-eth${port}.log" 2>&1 &
    write_pid_file "${OUTPUT_DIR}/pids" "tcpdump_s1-eth${port}" "$!"
  done
fi

ANALYZER_ARGS=(
  python3 "${PROJECT_ROOT}/monitoring/analyzer.py"
  --config "$CONFIG_FILE"
  --trial-id "$TRIAL_ID"
  --variant "$VARIANT"
  --interval "$TELEMETRY_INTERVAL"
  --duration "$TELEMETRY_DURATION"
  --output "${OUTPUT_DIR}/telemetry.csv"
  --summary-output "${OUTPUT_DIR}/telemetry_summary.json"
  --error-log "${OUTPUT_DIR}/logs/telemetry_cli_errors.log"
  --overwrite
)
case "$TRAFFIC" in
  mixed) ANALYZER_ARGS+=(--source-host h1 --source-host h3) ;;
  salr) ANALYZER_ARGS+=(--source-host h1 --expected-refill-rate "$REFILL_RATE") ;;
  *) ANALYZER_ARGS+=(--source-host h3 --expected-refill-rate "$REFILL_RATE") ;;
esac
"${ANALYZER_ARGS[@]}" > "${OUTPUT_DIR}/logs/analyzer.log" 2>&1 &
ANALYZER_PID=$!
write_pid_file "${OUTPUT_DIR}/pids" analyzer "$ANALYZER_PID"

sleep "$WARMUP_SECONDS"

run_salr() {
  local log_name="${1:-salr}"
  local args=(
    python3 "${PROJECT_ROOT}/traffic/salr_attack.py"
    --config "$CONFIG_FILE"
    --trial-id "$TRIAL_ID"
    --complexity "$COMPLEXITY"
    --mode "$SALR_MODE"
    --count "$COUNT"
    --interval "$INTERVAL"
    --burst-size "$BURST_SIZE"
    --gap-seconds "$GAP_SECONDS"
    --output "${OUTPUT_DIR}/traffic/${log_name}_generator.json"
    --events-output "${OUTPUT_DIR}/traffic/${log_name}_events.jsonl"
    --overwrite
  )
  if [[ -n "$RATE_PPS" ]]; then
    args+=(--rate-pps "$RATE_PPS")
  fi
  host_exec h1 "${args[@]}" > "${OUTPUT_DIR}/logs/${log_name}.log" 2>&1
}

run_legitimate_generator() {
  local protocol="$1"
  host_exec h3 \
    python3 "${PROJECT_ROOT}/traffic/legitimate_traffic.py" \
    --config "$CONFIG_FILE" \
    --trial-id "$TRIAL_ID" \
    --protocol "$protocol" \
    --count "$COUNT" \
    --interval "$INTERVAL" \
    --output "${OUTPUT_DIR}/traffic/legitimate_generator.json" \
    --overwrite \
    > "${OUTPUT_DIR}/logs/legitimate_${protocol}.log" 2>&1
}

case "$TRAFFIC" in
  salr)
    run_salr salr
    ;;
  icmp)
    run_legitimate_generator icmp
    ;;
  udp)
    run_legitimate_generator udp
    ;;
  tcp_syn)
    run_legitimate_generator tcp
    ;;
  ping)
    host_exec h3 ping -n -D -c "$COUNT" -i "$INTERVAL" "$SG_H2_IP" \
      > "${OUTPUT_DIR}/traffic/ping.txt" 2>&1
    ;;
  tcp_iperf)
    host_exec h2 iperf3 -s -1 -J > "${OUTPUT_DIR}/traffic/iperf3_server.json" 2>&1 &
    SERVER_PID=$!
    write_pid_file "${OUTPUT_DIR}/pids" iperf_server "$SERVER_PID"
    sleep 1
    host_exec h3 iperf3 -c "$SG_H2_IP" -t "$DURATION" -J \
      > "${OUTPUT_DIR}/traffic/iperf3_client.json" 2> "${OUTPUT_DIR}/logs/iperf3_client.err"
    wait "$SERVER_PID"
    ;;
  udp_iperf)
    host_exec h2 iperf3 -s -1 -J > "${OUTPUT_DIR}/traffic/iperf3_server.json" 2>&1 &
    SERVER_PID=$!
    write_pid_file "${OUTPUT_DIR}/pids" iperf_server "$SERVER_PID"
    sleep 1
    host_exec h3 iperf3 -c "$SG_H2_IP" -u -b "$UDP_BANDWIDTH" -t "$DURATION" -J \
      > "${OUTPUT_DIR}/traffic/iperf3_client.json" 2> "${OUTPUT_DIR}/logs/iperf3_client.err"
    wait "$SERVER_PID"
    ;;
  mixed)
    host_exec h2 iperf3 -s -1 -J > "${OUTPUT_DIR}/traffic/iperf3_server.json" 2>&1 &
    SERVER_PID=$!
    write_pid_file "${OUTPUT_DIR}/pids" iperf_server "$SERVER_PID"
    sleep 1
    host_exec h3 iperf3 -c "$SG_H2_IP" -t "$DURATION" -J \
      > "${OUTPUT_DIR}/traffic/iperf3_client.json" 2> "${OUTPUT_DIR}/logs/iperf3_client.err" &
    CLIENT_PID=$!
    write_pid_file "${OUTPUT_DIR}/pids" iperf_client "$CLIENT_PID"
    sleep "$ATTACK_DELAY"
    run_salr mixed_salr
    wait "$CLIENT_PID"
    wait "$SERVER_PID"
    ;;
esac

sleep "$TAIL_SECONDS"

if kill -0 "$ANALYZER_PID" 2>/dev/null; then
  wait "$ANALYZER_PID"
fi

# Stop packet captures before hashing artifacts so PCAP files are flushed and stable.
for pcap_pid_file in "${OUTPUT_DIR}/pids"/tcpdump_*.pid; do
  [[ -e "$pcap_pid_file" ]] || continue
  stop_pid_file "$pcap_pid_file"
done

"${PROJECT_ROOT}/scripts/export_switch_state.sh" \
  --variant "$VARIANT" \
  --label final \
  --output "${OUTPUT_DIR}/state"

python3 "${PROJECT_ROOT}/monitoring/validate_telemetry.py" \
  "${OUTPUT_DIR}/telemetry.csv" \
  --summary "${OUTPUT_DIR}/telemetry_summary.json" \
  --report "${OUTPUT_DIR}/telemetry_validation.json" \
  > "${OUTPUT_DIR}/logs/telemetry_validation.log" 2>&1

python3 - "$OUTPUT_DIR" "$TRIAL_ID" "$VARIANT" "$TRAFFIC" "$REPETITION" "$PROJECT_ROOT" <<'PY'
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

out, trial_id, variant, traffic, repetition, root = sys.argv[1:]
out, root = Path(out), Path(root)

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

tracked = {}
for rel in [
    f"p4/main_{variant}.p4",
    "topology/topology.py",
    "traffic/salr_attack.py",
    "traffic/legitimate_traffic.py",
    "monitoring/analyzer.py",
    "phase9/run_trial_phase9.sh",
    "phase9/set_source_refill_rate.sh",
]:
    path = root / rel
    if path.is_file():
        tracked[rel] = digest(path)

files = {}
for path in sorted(out.rglob("*")):
    if path.is_file() and path.name not in {"RUNNING"}:
        files[str(path.relative_to(out))] = {
            "bytes": path.stat().st_size,
            "sha256": digest(path),
        }

metadata = {
    "schema_version": 1,
    "trial_id": trial_id,
    "variant": variant,
    "traffic": traffic,
    "repetition": int(repetition),
    "completed_utc": datetime.now(timezone.utc).isoformat(),
    "status": "COMPLETE",
    "tracked_source_sha256": tracked,
    "artifact_manifest": files,
    "scientific_interpretation": {
        "telemetry": "External observation; not packet-internal latency.",
        "generator": "Submitted-packet count; reconcile with counters and PCAPs.",
        "budget_refill": "Lazy refill is applied when a later packet arrives.",
    },
}
(out / "metadata.json").write_text(
    json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8"
)
PY

STATUS="COMPLETE"
log "Trial complete: ${OUTPUT_DIR}"
