#!/usr/bin/env bash
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "${SCRIPT_DIR}/common.sh"
load_runtime_config

VARIANT=""
LABEL=""
OUTPUT_DIR=""
CLI_OVERRIDE=""
DRY_RUN=0

usage() {
  cat <<'EOF'
Usage: export_switch_state.sh --variant guarded|vanilla --label initial|final
                              --output DIR [--cli-executable PATH] [--dry-run]

Exports forwarding entries, guarded registers (when present), and the eleven
per-source counters at h1, h2, and h3 indices. Raw CLI output is authoritative;
a best-effort parsed JSON is also generated.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --variant) VARIANT="$2"; shift 2 ;;
    --label) LABEL="$2"; shift 2 ;;
    --output) OUTPUT_DIR="$2"; shift 2 ;;
    --cli-executable) CLI_OVERRIDE="$2"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "Unknown argument: $1" ;;
  esac
done

[[ "$VARIANT" = "guarded" || "$VARIANT" = "vanilla" ]] || die "--variant must be guarded or vanilla"
[[ -n "$LABEL" ]] || die "--label is required"
[[ -n "$OUTPUT_DIR" ]] || die "--output is required"
mkdir -p "$OUTPUT_DIR"

COMMANDS="${OUTPUT_DIR}/${LABEL}_state_commands.txt"
RAW="${OUTPUT_DIR}/${LABEL}_state_raw.txt"
JSON_OUT="${OUTPUT_DIR}/${LABEL}_state.json"
: > "$COMMANDS"

printf 'table_dump %s\n' "$SG_TABLE" >> "$COMMANDS"

for host in h1 h2 h3; do
  case "$host" in
    h1) idx="$SG_H1_INDEX" ;;
    h2) idx="$SG_H2_INDEX" ;;
    h3) idx="$SG_H3_INDEX" ;;
  esac
  if [[ "$VARIANT" = "guarded" ]]; then
    for register_name in "$SG_REG_BUDGET" "$SG_REG_LAST" "$SG_REG_RATE" "$SG_REG_INIT"; do
      printf 'register_read %s %s\n' "$register_name" "$idx" >> "$COMMANDS"
    done
  fi
  for counter in $SG_COUNTERS; do
    printf 'counter_read %s %s\n' "$counter" "$idx" >> "$COMMANDS"
  done
done

if [[ "$DRY_RUN" -eq 1 ]]; then
  cat "$COMMANDS"
  exit 0
fi

CLI="${CLI_OVERRIDE:-$(cli_executable)}"
require_command "$CLI"
cli_batch "$COMMANDS" "$RAW" "$CLI" "$(thrift_port)"

if grep -Eqi 'invalid|error|unknown|exception|failed' "$RAW"; then
  warn "CLI output contains an error indicator; retaining raw evidence in $RAW"
fi

python3 - "$VARIANT" "$LABEL" "$RAW" "$JSON_OUT" "$CONFIG_FILE" <<'PY'
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
import yaml

variant, label, raw_path, out_path, config_path = sys.argv[1:]
raw = Path(raw_path).read_text(encoding="utf-8", errors="replace")
cfg = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))

def register_value(name, index):
    m = re.search(
        rf"{re.escape(name)}\s*\[\s*{index}\s*\]\s*=\s*(\d+)",
        raw, flags=re.IGNORECASE,
    )
    return int(m.group(1)) if m else None

def counter_value(name, index):
    patterns = [
        rf"{re.escape(name)}\s*\[\s*{index}\s*\]\s*=\s*.*?packets\s*=\s*(\d+)",
        rf"{re.escape(name)}\s*\[\s*{index}\s*\]\s*=\s*(\d+)",
        rf"{re.escape(name)}.*?{index}.*?(\d+)\s*packets",
    ]
    for pattern in patterns:
        m = re.search(pattern, raw, flags=re.IGNORECASE)
        if m:
            return int(m.group(1))
    return None

result = {
    "schema_version": 1,
    "captured_utc": datetime.now(timezone.utc).isoformat(),
    "variant": variant,
    "label": label,
    "raw_cli_output": str(Path(raw_path)),
    "hosts": {},
}
registers = cfg["p4_interface"]["guarded_registers"]
counters = cfg["p4_interface"]["per_source_counters"]
for host, host_cfg in cfg["hosts"].items():
    idx = int(host_cfg["register_index"])
    item = {"ip": host_cfg["ip"], "index": idx, "registers": {}, "counters": {}}
    if variant == "guarded":
        for logical, runtime in registers.items():
            item["registers"][logical] = register_value(runtime, idx)
    for runtime in counters:
        item["counters"][runtime.split(".")[-1]] = counter_value(runtime, idx)
    result["hosts"][host] = item

Path(out_path).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
PY

printf 'Switch state exported: %s\n' "$JSON_OUT"
