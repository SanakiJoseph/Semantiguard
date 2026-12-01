#!/usr/bin/env bash
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "${SCRIPT_DIR}/common.sh"
load_runtime_config

VARIANT=""
REFILL_RATE=""
OUTPUT_DIR=""
CLI_OVERRIDE=""
DRY_RUN=0

usage() {
  cat <<'EOF'
Usage: reset_switch_state.sh --variant guarded|vanilla --refill-rate N
                             --output DIR [--cli-executable PATH] [--dry-run]

Resets all eleven packet counters. For guarded mode, initializes b_curr,
t_last, r_rate, and initialized at all configured host indices, then reads
the guarded registers back for verification.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --variant) VARIANT="$2"; shift 2 ;;
    --refill-rate) REFILL_RATE="$2"; shift 2 ;;
    --output) OUTPUT_DIR="$2"; shift 2 ;;
    --cli-executable) CLI_OVERRIDE="$2"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "Unknown argument: $1" ;;
  esac
done

[[ "$VARIANT" = "guarded" || "$VARIANT" = "vanilla" ]] || die "--variant must be guarded or vanilla"
[[ "$REFILL_RATE" =~ ^[0-9]+$ ]] || die "--refill-rate must be a non-negative integer"
[[ -n "$OUTPUT_DIR" ]] || die "--output is required"

mkdir -p "$OUTPUT_DIR"
COMMANDS="${OUTPUT_DIR}/reset_commands.txt"
RAW="${OUTPUT_DIR}/reset_cli_output.txt"
VERIFY_JSON="${OUTPUT_DIR}/reset_verification.json"
: > "$COMMANDS"

for counter in $SG_COUNTERS; do
  printf 'counter_reset %s\n' "$counter" >> "$COMMANDS"
done

BUDGET_CAP="$SG_BUDGET_CAP"
if [[ "$VARIANT" = "guarded" ]]; then
  for host in h1 h2 h3; do
    case "$host" in
      h1) idx="$SG_H1_INDEX" ;;
      h2) idx="$SG_H2_INDEX" ;;
      h3) idx="$SG_H3_INDEX" ;;
    esac
    printf 'register_write %s %s %s\n' $SG_REG_BUDGET "$idx" "$BUDGET_CAP" >> "$COMMANDS"
    printf 'register_write %s %s 0\n' $SG_REG_LAST "$idx" >> "$COMMANDS"
    printf 'register_write %s %s %s\n' $SG_REG_RATE "$idx" "$REFILL_RATE" >> "$COMMANDS"
    printf 'register_write %s %s 0\n' $SG_REG_INIT "$idx" >> "$COMMANDS"
  done
  for host in h1 h2 h3; do
    case "$host" in
      h1) idx="$SG_H1_INDEX" ;;
      h2) idx="$SG_H2_INDEX" ;;
      h3) idx="$SG_H3_INDEX" ;;
    esac
    printf 'register_read %s %s\n' $SG_REG_BUDGET "$idx" >> "$COMMANDS"
    printf 'register_read %s %s\n' $SG_REG_LAST "$idx" >> "$COMMANDS"
    printf 'register_read %s %s\n' $SG_REG_RATE "$idx" >> "$COMMANDS"
    printf 'register_read %s %s\n' $SG_REG_INIT "$idx" >> "$COMMANDS"
  done
fi


if [[ "$DRY_RUN" -eq 1 ]]; then
  cat "$COMMANDS"
  exit 0
fi

CLI="${CLI_OVERRIDE:-$(cli_executable)}"
require_command "$CLI"
cli_batch "$COMMANDS" "$RAW" "$CLI" "$(thrift_port)"

if grep -Eqi 'invalid|error|unknown|exception|failed' "$RAW"; then
  die "BMv2 CLI reported an error; inspect $RAW"
fi

python3 - "$VARIANT" "$REFILL_RATE" "$BUDGET_CAP" "$RAW" "$VERIFY_JSON" "$CONFIG_FILE" <<'PY'
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
import yaml

variant, rate, cap, raw_path, out_path, config_path = sys.argv[1:]
rate, cap = int(rate), int(cap)
raw = Path(raw_path).read_text(encoding="utf-8", errors="replace")
config = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
result = {
    "schema_version": 1,
    "checked_utc": datetime.now(timezone.utc).isoformat(),
    "variant": variant,
    "refill_rate": rate,
    "budget_cap": cap,
    "status": "PASS",
    "registers": {},
    "notes": [],
}
if variant == "guarded":
    names = config["p4_interface"]["guarded_registers"]
    expected_by_logical = {
        "budget": cap,
        "last_admitted_timestamp": 0,
        "refill_rate": rate,
        "initialization_flag": 0,
    }
    failures = []
    for host, host_cfg in config["hosts"].items():
        idx = int(host_cfg["register_index"])
        host_values = {}
        for logical, runtime_name in names.items():
            pattern = re.compile(
                rf"{re.escape(runtime_name)}\s*\[\s*{idx}\s*\]\s*=\s*(\d+)",
                re.IGNORECASE,
            )
            match = pattern.search(raw)
            value = int(match.group(1)) if match else None
            host_values[logical] = value
            if value != expected_by_logical[logical]:
                failures.append(
                    f"{host}:{logical} expected {expected_by_logical[logical]}, observed {value}"
                )
        result["registers"][host] = {"index": idx, "values": host_values}
    if failures:
        result["status"] = "FAIL"
        result["notes"] = failures
else:
    result["notes"].append("Vanilla mode has no SemantiGuard registers; counters were reset.")

Path(out_path).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
if result["status"] != "PASS":
    raise SystemExit("Register reset verification failed: " + "; ".join(result["notes"]))
PY

printf 'Switch reset complete: %s\n' "$VERIFY_JSON"
