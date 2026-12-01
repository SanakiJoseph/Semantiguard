#!/usr/bin/env bash
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "${SCRIPT_DIR}/common.sh"

OUTPUT_DIR=""
OVERWRITE=0
DRY_RUN=0

usage() {
  cat <<'EOF'
Usage: collect_environment.sh --output DIR [--overwrite] [--dry-run]

Collects host/guest hardware, operating-system, P4, BMv2, Mininet, Python,
Scapy, iperf3, tcpdump, and VMware-visible metadata.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --output) OUTPUT_DIR="$2"; shift 2 ;;
    --overwrite) OVERWRITE=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "Unknown argument: $1" ;;
  esac
done

[[ -n "$OUTPUT_DIR" ]] || die "--output is required"
if [[ "$DRY_RUN" -eq 1 ]]; then
  printf 'Would collect environment metadata into: %s\n' "$OUTPUT_DIR"
  exit 0
fi

if [[ -e "$OUTPUT_DIR" && "$OVERWRITE" -ne 1 ]]; then
  die "Output exists; use --overwrite: $OUTPUT_DIR"
fi
rm -rf "$OUTPUT_DIR"
mkdir -p "$OUTPUT_DIR"

capture() {
  local name="$1"
  shift
  {
    printf '$'
    printf ' %q' "$@"
    printf '\n'
    "$@"
  } > "${OUTPUT_DIR}/${name}" 2>&1 || true
}

capture lscpu.txt lscpu
capture memory.txt free -h
capture storage.txt lsblk -o NAME,TYPE,SIZE,FSTYPE,MOUNTPOINTS,MODEL
capture os-release.txt sh -c 'cat /etc/os-release'
capture kernel.txt uname -a
capture virtualization.txt systemd-detect-virt
capture cpuinfo-model.txt sh -c "grep -m1 'model name' /proc/cpuinfo"
capture dmi-system.txt sh -c 'for f in /sys/class/dmi/id/sys_vendor /sys/class/dmi/id/product_name /sys/class/dmi/id/product_version; do [[ -r "$f" ]] && printf "%s: %s\n" "$f" "$(cat "$f")"; done'
capture python-version.txt python3 --version
capture python-packages.txt python3 -m pip freeze
capture p4c-version.txt p4c-bm2-ss --version
capture bmv2-version.txt simple_switch --version
capture mininet-version.txt mn --version
capture iperf3-version.txt iperf3 --version
capture tcpdump-version.txt tcpdump --version
capture git-version.txt git --version

python3 - "$OUTPUT_DIR" "$PROJECT_ROOT" <<'PY'
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

out = Path(sys.argv[1])
root = Path(sys.argv[2])

def command_version(command):
    executable = shutil.which(command[0])
    if not executable:
        return {"available": False, "executable": None, "output": None}
    try:
        proc = subprocess.run(command, text=True, capture_output=True, timeout=10)
        output = (proc.stdout + proc.stderr).strip().splitlines()
        return {"available": True, "executable": executable, "output": output[:8]}
    except Exception as exc:
        return {"available": True, "executable": executable, "error": str(exc)}

def file_hash(path):
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

tracked = {}
for rel in [
    "p4/main_guarded.p4",
    "p4/main_vanilla.p4",
    "topology/topology.py",
    "traffic/salr_attack.py",
    "traffic/legitimate_traffic.py",
    "monitoring/analyzer.py",
    "scripts/run_trial.sh",
]:
    path = root / rel
    if path.is_file():
        tracked[rel] = file_hash(path)

summary = {
    "schema_version": 1,
    "collected_utc": datetime.now(timezone.utc).isoformat(),
    "hostname": platform.node(),
    "platform": platform.platform(),
    "python": platform.python_version(),
    "processor": platform.processor(),
    "commands": {
        "p4c_bm2_ss": command_version(["p4c-bm2-ss", "--version"]),
        "simple_switch": command_version(["simple_switch", "--version"]),
        "mininet": command_version(["mn", "--version"]),
        "iperf3": command_version(["iperf3", "--version"]),
        "tcpdump": command_version(["tcpdump", "--version"]),
    },
    "tracked_file_sha256": tracked,
}
(out / "environment_summary.json").write_text(
    json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
)
PY

printf 'Environment metadata written to %s\n' "$OUTPUT_DIR"
