#!/usr/bin/env bash
# Shared functions for SemantiGuard Phase 5 automation.
set -Eeuo pipefail

COMMON_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${COMMON_DIR}/.." && pwd)"
CONFIG_FILE="${SEMANTIGUARD_CONFIG:-${PROJECT_ROOT}/config/experiment_config.yaml}"

timestamp_utc() {
  date -u +"%Y-%m-%dT%H:%M:%SZ"
}

log() {
  printf '[%s] %s\n' "$(timestamp_utc)" "$*" >&2
}

warn() {
  printf '[%s] WARNING: %s\n' "$(timestamp_utc)" "$*" >&2
}

die() {
  printf '[%s] ERROR: %s\n' "$(timestamp_utc)" "$*" >&2
  exit 1
}

require_root() {
  [[ "${EUID}" -eq 0 ]] || die "This operation must run as root (use sudo)."
}

require_command() {
  command -v "$1" >/dev/null 2>&1 || die "Required command not found: $1"
}

sanitize_id() {
  local value="$1"
  [[ "$value" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] \
    || die "Invalid identifier '$value'. Use letters, numbers, dot, underscore, or hyphen."
  printf '%s\n' "$value"
}


load_runtime_config() {
  # Reuse exported values when a parent runner already loaded this configuration.
  if [[ -n "${SG_GUARDED_P4:-}" && -n "${SG_CLI:-}" && -n "${SG_H1_INDEX:-}" ]]; then
    return 0
  fi
  # Load frequently used configuration values in one Python process.
  eval "$(
    python3 - "$CONFIG_FILE" "$PROJECT_ROOT" <<'PY'
import shlex
import sys
from pathlib import Path
try:
    import yaml
except ImportError as exc:
    raise SystemExit("PyYAML is required: python3 -m pip install pyyaml") from exc

config_path = Path(sys.argv[1])
root = Path(sys.argv[2])
cfg = yaml.safe_load(config_path.read_text(encoding="utf-8"))

def absolute(value):
    path = Path(str(value))
    return str(path if path.is_absolute() else root / path)

values = {
    "SG_GUARDED_P4": absolute(cfg["paths"]["guarded_p4_source"]),
    "SG_VANILLA_P4": absolute(cfg["paths"]["vanilla_p4_source"]),
    "SG_GUARDED_JSON": absolute(cfg["paths"]["guarded_bmv2_json"]),
    "SG_VANILLA_JSON": absolute(cfg["paths"]["vanilla_bmv2_json"]),
    "SG_SWITCH_LOG": absolute(cfg["paths"]["switch_log"]),
    "SG_TRIAL_RESULTS": absolute(cfg["paths"].get("trial_results_directory", "results/trials")),
    "SG_SUITE_LOGS": absolute(cfg["paths"].get("suite_log_directory", "results/suite_logs")),
    "SG_CLI": str(cfg["switch"]["cli_executable"]),
    "SG_THRIFT_PORT": str(cfg["switch"]["thrift_port"]),
    "SG_BUDGET_CAP": str(cfg["semantiguard"]["budget_cap"]),
    "SG_TABLE": str(cfg["p4_interface"]["table"]),
    "SG_REG_BUDGET": str(cfg["p4_interface"]["guarded_registers"]["budget"]),
    "SG_REG_LAST": str(cfg["p4_interface"]["guarded_registers"]["last_admitted_timestamp"]),
    "SG_REG_RATE": str(cfg["p4_interface"]["guarded_registers"]["refill_rate"]),
    "SG_REG_INIT": str(cfg["p4_interface"]["guarded_registers"]["initialization_flag"]),
    "SG_COUNTERS": " ".join(str(x) for x in cfg["p4_interface"]["per_source_counters"]),
    "SG_H1_INDEX": str(cfg["hosts"]["h1"]["register_index"]),
    "SG_H2_INDEX": str(cfg["hosts"]["h2"]["register_index"]),
    "SG_H3_INDEX": str(cfg["hosts"]["h3"]["register_index"]),
    "SG_H1_IP": str(cfg["hosts"]["h1"]["ip"]),
    "SG_H2_IP": str(cfg["hosts"]["h2"]["ip"]),
    "SG_H3_IP": str(cfg["hosts"]["h3"]["ip"]),
    "SG_STARTUP_TIMEOUT": str(cfg.get("automation", {}).get("startup_timeout_seconds", 25)),
    "SG_TELEMETRY_INTERVAL": str(cfg.get("automation", {}).get("telemetry_interval_seconds", 0.05)),
}
for key, value in values.items():
    print(f"export {key}={shlex.quote(value)}")
PY
  )"
}

yaml_get() {
  local expression="$1"
  python3 - "$CONFIG_FILE" "$expression" <<'PY'
import sys
from pathlib import Path
try:
    import yaml
except ImportError as exc:
    raise SystemExit("PyYAML is required: python3 -m pip install pyyaml") from exc

path = Path(sys.argv[1])
expression = sys.argv[2]
data = yaml.safe_load(path.read_text(encoding="utf-8"))
value = data
for token in expression.split("."):
    if isinstance(value, dict) and token in value:
        value = value[token]
    else:
        raise SystemExit(f"Configuration key not found: {expression}")
if isinstance(value, bool):
    print("true" if value else "false")
elif isinstance(value, (dict, list)):
    import json
    print(json.dumps(value))
else:
    print(value)
PY
}

yaml_list() {
  local expression="$1"
  python3 - "$CONFIG_FILE" "$expression" <<'PY'
import sys
from pathlib import Path
try:
    import yaml
except ImportError as exc:
    raise SystemExit("PyYAML is required: python3 -m pip install pyyaml") from exc

data = yaml.safe_load(Path(sys.argv[1]).read_text(encoding="utf-8"))
value = data
for token in sys.argv[2].split("."):
    value = value[token]
if not isinstance(value, list):
    raise SystemExit(f"Configuration value is not a list: {sys.argv[2]}")
for item in value:
    print(item)
PY
}

resolve_project_path() {
  local configured="$1"
  if [[ "$configured" = /* ]]; then
    printf '%s\n' "$configured"
  else
    printf '%s\n' "${PROJECT_ROOT}/${configured}"
  fi
}

variant_source() {
  [[ -n "${SG_GUARDED_P4:-}" ]] || load_runtime_config
  case "$1" in
    guarded) printf '%s
' "$SG_GUARDED_P4" ;;
    vanilla) printf '%s
' "$SG_VANILLA_P4" ;;
    *) die "Unknown P4 variant: $1" ;;
  esac
}

variant_json() {
  [[ -n "${SG_GUARDED_JSON:-}" ]] || load_runtime_config
  case "$1" in
    guarded) printf '%s
' "$SG_GUARDED_JSON" ;;
    vanilla) printf '%s
' "$SG_VANILLA_JSON" ;;
    *) die "Unknown P4 variant: $1" ;;
  esac
}

compile_variant() {
  local variant="$1"
  local source json_out
  source="$(variant_source "$variant")"
  json_out="$(variant_json "$variant")"
  require_command p4c-bm2-ss
  mkdir -p "$(dirname "$json_out")"
  log "Compiling ${variant}: ${source} -> ${json_out}"
  p4c-bm2-ss --p4v 16 -o "$json_out" "$source"
}

cli_executable() {
  [[ -n "${SG_CLI:-}" ]] || load_runtime_config
  printf '%s
' "$SG_CLI"
}

thrift_port() {
  [[ -n "${SG_THRIFT_PORT:-}" ]] || load_runtime_config
  printf '%s
' "$SG_THRIFT_PORT"
}

cli_batch() {
  local command_file="$1"
  local output_file="$2"
  local executable="${3:-$(cli_executable)}"
  local port="${4:-$(thrift_port)}"
  "$executable" --thrift-port "$port" < "$command_file" > "$output_file" 2>&1
}

wait_for_switch_cli() {
  local timeout_seconds="${1:-20}"
  local executable="${2:-$(cli_executable)}"
  local port="${3:-$(thrift_port)}"
  local started now
  started="$(date +%s)"
  while true; do
    if printf 'show_tables\n' | "$executable" --thrift-port "$port" >/dev/null 2>&1; then
      return 0
    fi
    now="$(date +%s)"
    if (( now - started >= timeout_seconds )); then
      return 1
    fi
    sleep 0.25
  done
}

mininet_host_pid() {
  local host="$1"
  local pid
  pid="$(pgrep -f "mininet:${host}" | head -n 1 || true)"
  [[ -n "$pid" ]] || return 1
  printf '%s\n' "$pid"
}

wait_for_host_namespace() {
  local host="$1"
  local timeout_seconds="${2:-20}"
  local started now
  started="$(date +%s)"
  while true; do
    if mininet_host_pid "$host" >/dev/null 2>&1; then
      return 0
    fi
    now="$(date +%s)"
    if (( now - started >= timeout_seconds )); then
      return 1
    fi
    sleep 0.25
  done
}

host_exec() {
  local host="$1"
  shift
  local pid
  pid="$(mininet_host_pid "$host")" || die "Mininet namespace not found for ${host}"
  mnexec -a "$pid" "$@"
}

write_pid_file() {
  local pid_dir="$1"
  local name="$2"
  local pid="$3"
  mkdir -p "$pid_dir"
  printf '%s\n' "$pid" > "${pid_dir}/${name}.pid"
}

stop_pid_file() {
  local pid_file="$1"
  [[ -f "$pid_file" ]] || return 0
  local pid
  pid="$(cat "$pid_file" 2>/dev/null || true)"
  if [[ "$pid" =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null; then
    kill -TERM "$pid" 2>/dev/null || true
    for _ in $(seq 1 30); do
      kill -0 "$pid" 2>/dev/null || break
      sleep 0.1
    done
    kill -KILL "$pid" 2>/dev/null || true
  fi
}

file_sha256() {
  sha256sum "$1" | awk '{print $1}'
}

json_escape() {
  python3 -c 'import json,sys; print(json.dumps(sys.stdin.read()))'
}
