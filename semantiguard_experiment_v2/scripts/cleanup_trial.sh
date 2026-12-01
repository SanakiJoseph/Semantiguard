#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(
  cd "$(dirname "${BASH_SOURCE[0]}")" && pwd
)"
PROJECT_ROOT="$(
  cd "${SCRIPT_DIR}/.." && pwd
)"

PID_DIR=""
FORCE=0

usage() {
    cat <<EOF
Usage: $0 [--pid-dir DIRECTORY] [--force]

Stops SemantiGuard topology, BMv2, analyzer, capture, and traffic processes,
then performs Mininet and Thrift-port cleanup.
EOF
}

while [[ "$#" -gt 0 ]]; do
    case "$1" in
        --pid-dir)
            [[ "$#" -ge 2 ]] || {
                echo "ERROR: --pid-dir requires a directory" >&2
                exit 2
            }
            PID_DIR="$2"
            shift 2
            ;;
        --force)
            FORCE=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "ERROR: Unknown argument: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

if [[ "${EUID}" -ne 0 ]]; then
    exec sudo -E env PATH="${PATH}" \
      "$0" \
      ${PID_DIR:+--pid-dir "$PID_DIR"} \
      $([[ "$FORCE" -eq 1 ]] && printf '%s' '--force')
fi

list_semantiguard_pids() {
    python3 - "$PROJECT_ROOT" <<'PY'
import os
import sys
from pathlib import Path

root = Path(sys.argv[1]).resolve()
topology = root / "topology" / "topology.py"
analyzer = root / "monitoring" / "analyzer.py"

own_pid = os.getpid()
parent_pid = os.getppid()

matches = set()

for entry in Path("/proc").iterdir():
    if not entry.name.isdigit():
        continue

    pid = int(entry.name)

    if pid in {own_pid, parent_pid}:
        continue

    try:
        args = [
            value.decode("utf-8", errors="replace")
            for value in (
                entry / "cmdline"
            ).read_bytes().split(b"\0")
            if value
        ]
    except (
        FileNotFoundError,
        PermissionError,
        ProcessLookupError,
    ):
        continue

    if not args:
        continue

    executable = Path(args[0]).name

    exact_topology = any(
        Path(arg).resolve() == topology
        for arg in args
        if arg.endswith("topology.py")
    )

    exact_analyzer = any(
        Path(arg).resolve() == analyzer
        for arg in args
        if arg.endswith("analyzer.py")
    )

    project_capture_or_traffic = (
        executable in {"tcpdump", "iperf3"}
        and any(str(root) in arg for arg in args)
    )

    bmv2_switch = executable == "simple_switch"

    if (
        exact_topology
        or exact_analyzer
        or project_capture_or_traffic
        or bmv2_switch
    ):
        matches.add(pid)

for pid in sorted(matches):
    print(pid)
PY
}

declare -a PID_FILE_PIDS=()

if [[ -n "$PID_DIR" && -d "$PID_DIR" ]]; then
    while IFS= read -r pid_file; do
        while IFS= read -r value; do
            value="${value//[!0-9]/}"

            if [[ -n "$value" && "$value" -gt 1 ]]; then
                PID_FILE_PIDS+=("$value")
            fi
        done < "$pid_file"
    done < <(
        find "$PID_DIR" \
          -maxdepth 2 \
          -type f \
          -name '*.pid' \
          -print 2>/dev/null
    )
fi

mapfile -t DISCOVERED_PIDS < <(
    list_semantiguard_pids
)

declare -A UNIQUE_PIDS=()

for pid in \
  "${PID_FILE_PIDS[@]:-}" \
  "${DISCOVERED_PIDS[@]:-}"
do
    [[ "$pid" =~ ^[0-9]+$ ]] || continue
    [[ "$pid" -gt 1 ]] || continue
    UNIQUE_PIDS["$pid"]=1
done

PIDS=("${!UNIQUE_PIDS[@]}")

if [[ "${#PIDS[@]}" -gt 0 ]]; then
    echo "Stopping SemantiGuard processes: ${PIDS[*]}"

    kill -TERM "${PIDS[@]}" 2>/dev/null || true

    for _ in $(seq 1 50); do
        remaining=0

        for pid in "${PIDS[@]}"; do
            if kill -0 "$pid" 2>/dev/null; then
                remaining=1
                break
            fi
        done

        [[ "$remaining" -eq 0 ]] && break
        sleep 0.1
    done

    for pid in "${PIDS[@]}"; do
        if kill -0 "$pid" 2>/dev/null; then
            echo "Force-stopping PID $pid"
            kill -KILL "$pid" 2>/dev/null || true
        fi
    done
fi

if command -v mn >/dev/null 2>&1; then
    mn -c </dev/null >/dev/null 2>&1 || true
fi

if command -v fuser >/dev/null 2>&1; then
    fuser -k 9090/tcp 2>/dev/null || true
fi

sleep 1

mapfile -t REMAINING_PIDS < <(
    list_semantiguard_pids
)

if [[ "${#REMAINING_PIDS[@]}" -gt 0 ]]; then
    echo "ERROR: SemantiGuard processes remain:" >&2

    for pid in "${REMAINING_PIDS[@]}"; do
        if [[ -r "/proc/$pid/cmdline" ]]; then
            command="$(
              tr '\0' ' ' < "/proc/$pid/cmdline"
            )"
            echo "PID=$pid CMD=$command" >&2
        else
            echo "PID=$pid" >&2
        fi
    done

    exit 1
fi

if ss -ltn 2>/dev/null |
   grep -qE ':9090([[:space:]]|$)'
then
    echo "ERROR: Thrift port 9090 remains occupied" >&2
    exit 1
fi

echo "SemantiGuard cleanup complete"
