#!/usr/bin/env python3
"""Counter-aware telemetry collector for SemantiGuard Experiment v2.

The collector polls BMv2 through ``simple_switch_CLI`` and writes a long-format
CSV with one row per source index per sampling cycle. It measures the achieved
polling interval and CLI round-trip time instead of assuming the requested rate.

Scientific interpretation
-------------------------
* A drop-counter increment is an externally observed enforcement outcome.
* The time of that observation is not the packet's internal enforcement latency.
* A budget increase is labelled ``POST_GAP_REFILL_OBSERVED`` because the guarded
  P4 program applies lazy refill when a later packet arrives; the register does
  not autonomously increase during silence.
* The SALR field is a packet-declared cost class, not a direct ALU-cycle or
  pipeline-residency measurement.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import ipaddress
import json
import re
import signal
import statistics
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, MutableMapping, Optional, Sequence, Tuple

try:
    import yaml
except ImportError as exc:  # pragma: no cover - environment specific
    raise SystemExit("PyYAML is required: python3 -m pip install pyyaml") from exc


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "experiment_config.yaml"
DEFAULT_COUNTER_MAP = PROJECT_ROOT / "monitoring" / "counter_map.json"
DEFAULT_SCHEMA = PROJECT_ROOT / "monitoring" / "telemetry_schema.json"

COUNTER_LOGICAL_NAMES = (
    "ipv4_packets",
    "salr_packets",
    "tcp_packets",
    "udp_packets",
    "icmp_packets",
    "admitted_packets",
    "dropped_packets",
    "standard_admitted_packets",
    "salr_admitted_packets",
    "salr_dropped_packets",
    "route_miss_packets",
)
REGISTER_LOGICAL_NAMES = (
    "budget",
    "last_admitted_timestamp",
    "refill_rate",
    "initialization_flag",
)
ALLOWED_STATUSES = (
    "FULL",
    "BUDGET_DECREASED",
    "STABLE",
    "ZERO_BALANCE",
    "POST_GAP_REFILL_OBSERVED",
    "PACKET_REJECTION_OBSERVED",
    "READ_ERROR",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def atomic_json_write(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
    temporary.replace(path)


def load_yaml(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"Configuration file not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        value = yaml.safe_load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"Expected a YAML mapping in {path}")
    return value


def load_json(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"JSON file not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return value


def derive_register_index(ip_text: str, register_size: int) -> int:
    ip_value = int(ipaddress.IPv4Address(ip_text))
    if register_size <= 0 or register_size & (register_size - 1):
        raise ValueError("register_size must be a positive power of two")
    return ip_value & (register_size - 1)


@dataclass(frozen=True)
class WatchedSource:
    host: str
    role: str
    ip: str
    index: int


@dataclass(frozen=True)
class RuntimeField:
    logical_name: str
    runtime_name: str
    kind: str
    guarded_only: bool
    required: bool


@dataclass
class CliResult:
    stdout: str
    stderr: str
    returncode: int
    duration_seconds: float
    error: str = ""


class StopController:
    def __init__(self) -> None:
        self.stop_requested = False
        self.signal_name = ""

    def request(self, signum: int, _frame: Any) -> None:
        self.stop_requested = True
        try:
            self.signal_name = signal.Signals(signum).name
        except Exception:
            self.signal_name = str(signum)


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Poll SemantiGuard BMv2 registers and packet counters, recording the "
            "actual polling cadence and a long-format telemetry dataset."
        )
    )
    parser.add_argument("legacy", nargs="*", help=argparse.SUPPRESS)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--counter-map", type=Path, default=DEFAULT_COUNTER_MAP)
    parser.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    parser.add_argument("--trial-id")
    parser.add_argument("--variant", choices=("guarded", "vanilla"), default="guarded")
    parser.add_argument(
        "--source-host",
        action="append",
        dest="source_hosts",
        help="Configured host to monitor. Repeat for mixed-traffic trials.",
    )
    parser.add_argument(
        "--source-ip",
        action="append",
        dest="source_ips",
        help="Custom IPv4 source to monitor; its index is derived from the configured register size.",
    )
    parser.add_argument("--expected-refill-rate", type=int, default=None)
    parser.add_argument("--interval", type=float, default=None)
    parser.add_argument(
        "--duration",
        type=float,
        default=None,
        help="Seconds to collect. Use 0 for signal-controlled collection.",
    )
    parser.add_argument("--max-samples", type=int, default=None)
    parser.add_argument("--thrift-port", type=int, default=None)
    parser.add_argument("--cli-executable", default=None)
    parser.add_argument("--cli-timeout", type=float, default=None)
    parser.add_argument("--max-consecutive-failures", type=int, default=None)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--summary-output", type=Path, default=None)
    parser.add_argument("--error-log", type=Path, default=None)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    return apply_legacy_adapter(args, parser)


def apply_legacy_adapter(
    args: argparse.Namespace, parser: argparse.ArgumentParser
) -> argparse.Namespace:
    """Retain the original ``trial_id [attacker_ip] [r_rate]`` interface."""
    if not args.legacy:
        return args
    if len(args.legacy) > 3:
        parser.error("Legacy use accepts: trial_id [source_ip] [expected_r_rate].")
    if args.trial_id is not None or args.source_hosts or args.source_ips:
        parser.error("Do not combine legacy positional arguments with named source arguments.")
    args.trial_id = args.legacy[0]
    if len(args.legacy) >= 2:
        args.source_ips = [args.legacy[1]]
    if len(args.legacy) == 3:
        try:
            args.expected_refill_rate = int(args.legacy[2])
        except ValueError:
            parser.error("Legacy expected_r_rate must be an integer.")
    return args


def validate_counter_map(
    counter_map: Mapping[str, Any], config: Mapping[str, Any]
) -> Tuple[List[RuntimeField], List[RuntimeField]]:
    registers_raw = counter_map.get("registers")
    counters_raw = counter_map.get("counters")
    if not isinstance(registers_raw, list) or not isinstance(counters_raw, list):
        raise ValueError("counter_map.json must contain register and counter lists")

    def convert(items: Iterable[Mapping[str, Any]], kind: str) -> List[RuntimeField]:
        converted: List[RuntimeField] = []
        for item in items:
            logical = str(item["logical_name"])
            runtime = str(item["runtime_name"])
            converted.append(
                RuntimeField(
                    logical_name=logical,
                    runtime_name=runtime,
                    kind=kind,
                    guarded_only=bool(item.get("guarded_only", kind == "register")),
                    required=bool(item.get("required", True)),
                )
            )
        return converted

    registers = convert(registers_raw, "register")
    counters = convert(counters_raw, "counter")
    if tuple(item.logical_name for item in registers) != REGISTER_LOGICAL_NAMES:
        raise ValueError("Register logical names/order do not match the Phase 4 interface")
    if tuple(item.logical_name for item in counters) != COUNTER_LOGICAL_NAMES:
        raise ValueError("Counter logical names/order do not match the Phase 2 interface")

    p4 = config.get("p4_interface", {})
    guarded_cfg = p4.get("guarded_registers", {})
    configured_registers = {
        "budget": guarded_cfg.get("budget"),
        "last_admitted_timestamp": guarded_cfg.get("last_admitted_timestamp"),
        "refill_rate": guarded_cfg.get("refill_rate"),
        "initialization_flag": guarded_cfg.get("initialization_flag"),
    }
    for item in registers:
        if configured_registers.get(item.logical_name) != item.runtime_name:
            raise ValueError(
                f"Runtime register mismatch for {item.logical_name}: "
                f"{configured_registers.get(item.logical_name)!r} != {item.runtime_name!r}"
            )
    configured_counters = list(p4.get("per_source_counters", []))
    if configured_counters != [item.runtime_name for item in counters]:
        raise ValueError("Counter map does not match p4_interface.per_source_counters")
    return registers, counters


def resolve_sources(args: argparse.Namespace, config: Mapping[str, Any]) -> List[WatchedSource]:
    hosts_cfg = config.get("hosts", {})
    monitoring_cfg = config.get("monitoring", {})
    register_size = int(config["switch"]["register_size"])
    host_names = args.source_hosts or list(monitoring_cfg.get("default_source_hosts", ["h1"]))
    resolved: List[WatchedSource] = []

    for host_name in host_names:
        if host_name not in hosts_cfg:
            raise ValueError(f"Unknown configured host: {host_name}")
        item = hosts_cfg[host_name]
        ip_text = str(item["ip"])
        derived = derive_register_index(ip_text, register_size)
        configured = int(item["register_index"])
        if derived != configured:
            raise ValueError(
                f"Configured index mismatch for {host_name}: configured={configured}, derived={derived}"
            )
        resolved.append(
            WatchedSource(
                host=host_name,
                role=str(item.get("role", "unspecified")),
                ip=ip_text,
                index=configured,
            )
        )

    for position, ip_text in enumerate(args.source_ips or [], start=1):
        canonical = str(ipaddress.IPv4Address(ip_text))
        resolved.append(
            WatchedSource(
                host=f"custom_{position}",
                role="custom_source",
                ip=canonical,
                index=derive_register_index(canonical, register_size),
            )
        )

    unique: Dict[Tuple[str, int], WatchedSource] = {}
    for source in resolved:
        key = (source.ip, source.index)
        unique[key] = source
    sources = list(unique.values())
    if not sources:
        raise ValueError("At least one source must be monitored")
    indices: Dict[int, str] = {}
    for source in sources:
        if source.index in indices and indices[source.index] != source.ip:
            raise ValueError(
                f"Watched sources collide at index {source.index}: "
                f"{indices[source.index]} and {source.ip}"
            )
        indices[source.index] = source.ip
    return sources


def default_paths(
    trial_id: str, config: Mapping[str, Any]
) -> Tuple[Path, Path, Path]:
    paths = config.get("paths", {})
    root_text = paths.get("telemetry_directory", "results/telemetry")
    root = Path(root_text)
    if not root.is_absolute():
        root = PROJECT_ROOT / root
    trial_root = root / trial_id
    return (
        trial_root / "telemetry.csv",
        trial_root / "telemetry_summary.json",
        trial_root / "telemetry_cli_errors.log",
    )


def runtime_fields_for_variant(
    variant: str,
    registers: Sequence[RuntimeField],
    counters: Sequence[RuntimeField],
) -> List[RuntimeField]:
    fields: List[RuntimeField] = []
    if variant == "guarded":
        fields.extend(registers)
    fields.extend(counters)
    return fields


def build_cli_commands(
    sources: Sequence[WatchedSource], fields: Sequence[RuntimeField]
) -> Tuple[List[str], List[Tuple[RuntimeField, WatchedSource]]]:
    commands: List[str] = []
    expected: List[Tuple[RuntimeField, WatchedSource]] = []
    for source in sources:
        for field in fields:
            if field.kind == "register":
                commands.append(f"register_read {field.runtime_name} {source.index}")
            else:
                commands.append(f"counter_read {field.runtime_name} {source.index}")
            expected.append((field, source))
    # The deployed simple_switch_CLI terminates when standard input
    # reaches EOF. Do not append the unsupported interactive "quit" command.
    return commands, expected


def execute_cli(
    executable: str, thrift_port: int, commands: Sequence[str], timeout_seconds: float
) -> CliResult:
    started = time.monotonic()
    try:
        completed = subprocess.run(
            [executable, "--thrift-port", str(thrift_port)],
            input="\n".join(commands) + "\n",
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout_seconds,
            check=False,
        )
        return CliResult(
            stdout=completed.stdout,
            stderr=completed.stderr,
            returncode=completed.returncode,
            duration_seconds=time.monotonic() - started,
        )
    except subprocess.TimeoutExpired as exc:
        return CliResult(
            stdout=(exc.stdout or "") if isinstance(exc.stdout, str) else "",
            stderr=(exc.stderr or "") if isinstance(exc.stderr, str) else "",
            returncode=124,
            duration_seconds=time.monotonic() - started,
            error=f"CLI timeout after {timeout_seconds:.3f}s",
        )
    except FileNotFoundError:
        return CliResult(
            stdout="",
            stderr="",
            returncode=127,
            duration_seconds=time.monotonic() - started,
            error=f"CLI executable not found: {executable}",
        )
    except Exception as exc:  # pragma: no cover - environment specific
        return CliResult(
            stdout="",
            stderr="",
            returncode=1,
            duration_seconds=time.monotonic() - started,
            error=f"{type(exc).__name__}: {exc}",
        )


def find_runtime_line(output: str, runtime_name: str, index: int) -> Optional[str]:
    exact = re.compile(
        rf"{re.escape(runtime_name)}\s*\[\s*{index}\s*\]",
        flags=re.IGNORECASE,
    )
    for line in output.splitlines():
        if exact.search(line):
            return line.strip()
    return None


def parse_register_line(line: str) -> Optional[int]:
    if "=" not in line:
        return None
    tail = line.rsplit("=", 1)[-1].strip()
    match = re.search(r"-?\d+", tail)
    return int(match.group(0)) if match else None


def parse_counter_line(line: str) -> Optional[int]:
    """Extract the packet count from BMv2 counter-read output.

    Supported examples include:
      MyIngress.tcp_packets[771]= (1234 bytes, 7 packets)
      MyIngress.tcp_packets[771]= (7 packets, 1234 bytes)
      MyIngress.tcp_packets[771]= (7, 1234)
      MyIngress.tcp_packets[771]= 7
      packets=7
    """
    patterns = (
        # Labeled BMv2 output. Capture the value associated with packets,
        # not the byte count appearing earlier in the tuple.
        r"(\d+)\s+packets?\b",

        # Alternative labeled scalar format.
        r"packets\s*=\s*(\d+)",

        # Historical unlabeled tuple where the first value is packets.
        r"\(\s*(\d+)\s*,",

        # Historical scalar format.
        r"=\s*(\d+)\s*$",
    )

    for pattern in patterns:
        match = re.search(pattern, line, flags=re.IGNORECASE)
        if match:
            return int(match.group(1))

    return None


def parse_cli_values(
    output: str,
    expected: Sequence[Tuple[RuntimeField, WatchedSource]],
) -> Tuple[Dict[Tuple[str, int], Optional[int]], List[str]]:
    values: Dict[Tuple[str, int], Optional[int]] = {}
    missing: List[str] = []
    for field, source in expected:
        line = find_runtime_line(output, field.runtime_name, source.index)
        value: Optional[int] = None
        if line is not None:
            value = (
                parse_register_line(line)
                if field.kind == "register"
                else parse_counter_line(line)
            )
        values[(field.logical_name, source.index)] = value
        if value is None and field.required:
            missing.append(f"{field.logical_name}[{source.index}]")
    return values, missing


def percentile(values: Sequence[float], probability: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * probability
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower
    return ordered[lower] * (1.0 - fraction) + ordered[upper] * fraction


def numeric_stats(values: Sequence[float]) -> Dict[str, Optional[float]]:
    if not values:
        return {
            "count": 0,
            "minimum": None,
            "maximum": None,
            "mean": None,
            "median": None,
            "p95": None,
        }
    return {
        "count": len(values),
        "minimum": min(values),
        "maximum": max(values),
        "mean": statistics.fmean(values),
        "median": statistics.median(values),
        "p95": percentile(values, 0.95),
    }


def blank_if_none(value: Any) -> Any:
    return "" if value is None else value


def classify_row(
    variant: str,
    budget: Optional[int],
    budget_delta: Optional[int],
    counter_deltas: Mapping[str, Optional[int]],
    read_success: bool,
    budget_cap: int,
) -> Tuple[str, List[str]]:
    flags: List[str] = []
    if not read_success:
        flags.append("MISSING_RUNTIME_FIELDS")

    for protocol in ("ipv4", "salr", "tcp", "udp", "icmp"):
        delta = counter_deltas.get(f"{protocol}_packets")
        if delta is not None and delta > 0:
            flags.append(f"{protocol.upper()}_ACTIVITY")
    if (counter_deltas.get("admitted_packets") or 0) > 0:
        flags.append("ADMISSION_OBSERVED")
    if (counter_deltas.get("dropped_packets") or 0) > 0:
        flags.append("DROP_OBSERVED")
    if (counter_deltas.get("salr_dropped_packets") or 0) > 0:
        flags.append("SALR_DROP_OBSERVED")

    if budget is not None and not 0 <= budget <= budget_cap:
        flags.append("BUDGET_OUT_OF_RANGE")
    if budget_delta is not None:
        if budget_delta < 0:
            flags.append("BUDGET_DECREASED")
        elif budget_delta > 0:
            flags.append("POST_GAP_REFILL_OBSERVED")

    if not read_success:
        status = "READ_ERROR"
    elif (counter_deltas.get("dropped_packets") or 0) > 0:
        status = "PACKET_REJECTION_OBSERVED"
    elif variant == "guarded" and budget == 0:
        status = "ZERO_BALANCE"
    elif variant == "guarded" and budget_delta is not None and budget_delta > 0:
        status = "POST_GAP_REFILL_OBSERVED"
    elif variant == "guarded" and budget_delta is not None and budget_delta < 0:
        status = "BUDGET_DECREASED"
    elif variant == "guarded" and budget == budget_cap:
        status = "FULL"
    else:
        status = "STABLE"
    return status, flags


def csv_fieldnames() -> List[str]:
    base = [
        "schema_version",
        "trial_id",
        "sample_id",
        "wallclock_timestamp_utc",
        "monotonic_ns",
        "elapsed_seconds",
        "requested_poll_interval_seconds",
        "actual_poll_interval_seconds",
        "cli_roundtrip_seconds",
        "variant",
        "source_host",
        "source_role",
        "source_ip",
        "register_index",
        "expected_refill_rate",
        "budget",
        "previous_budget",
        "budget_delta",
        "last_admitted_timestamp",
        "previous_last_admitted_timestamp",
        "refill_rate",
        "initialization_flag",
    ]
    base.extend(COUNTER_LOGICAL_NAMES)
    base.extend(f"{name}_delta" for name in COUNTER_LOGICAL_NAMES)
    base.extend(
        [
            "counter_reset_detected",
            "sample_status",
            "event_flags",
            "read_success",
            "missing_fields",
            "error_message",
        ]
    )
    return base


def source_summary_template(source: WatchedSource) -> Dict[str, Any]:
    return {
        "source_host": source.host,
        "source_role": source.role,
        "source_ip": source.ip,
        "register_index": source.index,
        "rows": 0,
        "successful_rows": 0,
        "failed_rows": 0,
        "initial_budget": None,
        "minimum_budget": None,
        "maximum_budget": None,
        "final_budget": None,
        "first_budget_decrease_seconds": None,
        "first_post_gap_refill_seconds": None,
        "first_drop_observation_seconds": None,
        "counter_reset_detected": False,
        "initial_counters": {},
        "final_counters": {},
        "counter_deltas": {},
    }


def update_source_summary(
    summary: MutableMapping[str, Any],
    row: Mapping[str, Any],
    current_counters: Mapping[str, Optional[int]],
    counter_deltas: Mapping[str, Optional[int]],
) -> None:
    summary["rows"] += 1
    if row["read_success"]:
        summary["successful_rows"] += 1
    else:
        summary["failed_rows"] += 1

    budget = row["budget"]
    if budget is not None:
        if summary["initial_budget"] is None:
            summary["initial_budget"] = budget
        summary["final_budget"] = budget
        summary["minimum_budget"] = (
            budget
            if summary["minimum_budget"] is None
            else min(summary["minimum_budget"], budget)
        )
        summary["maximum_budget"] = (
            budget
            if summary["maximum_budget"] is None
            else max(summary["maximum_budget"], budget)
        )
    elapsed = row["elapsed_seconds"]
    if row["budget_delta"] is not None and row["budget_delta"] < 0:
        if summary["first_budget_decrease_seconds"] is None:
            summary["first_budget_decrease_seconds"] = elapsed
    if row["budget_delta"] is not None and row["budget_delta"] > 0:
        if summary["first_post_gap_refill_seconds"] is None:
            summary["first_post_gap_refill_seconds"] = elapsed
    if (counter_deltas.get("dropped_packets") or 0) > 0:
        if summary["first_drop_observation_seconds"] is None:
            summary["first_drop_observation_seconds"] = elapsed
    if row["counter_reset_detected"]:
        summary["counter_reset_detected"] = True

    for name, value in current_counters.items():
        if value is None:
            continue
        if name not in summary["initial_counters"]:
            summary["initial_counters"][name] = value
        summary["final_counters"][name] = value
    for name in COUNTER_LOGICAL_NAMES:
        initial = summary["initial_counters"].get(name)
        final = summary["final_counters"].get(name)
        summary["counter_deltas"][name] = (
            final - initial if initial is not None and final is not None else None
        )


def write_cli_error(
    path: Path,
    sample_id: int,
    timestamp: str,
    cli_result: CliResult,
    missing_fields: Sequence[str],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write("=" * 80 + "\n")
        handle.write(f"sample_id={sample_id} timestamp={timestamp}\n")
        handle.write(f"returncode={cli_result.returncode} error={cli_result.error!r}\n")
        handle.write(f"missing_fields={','.join(missing_fields)}\n")
        handle.write("--- stdout ---\n")
        handle.write(cli_result.stdout)
        if not cli_result.stdout.endswith("\n"):
            handle.write("\n")
        handle.write("--- stderr ---\n")
        handle.write(cli_result.stderr)
        if not cli_result.stderr.endswith("\n"):
            handle.write("\n")


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    config = load_yaml(args.config)
    counter_map = load_json(args.counter_map)
    schema = load_json(args.schema)
    if int(schema.get("schema_version", -1)) != 1:
        raise ValueError("Unsupported telemetry schema version")
    registers, counters = validate_counter_map(counter_map, config)

    monitoring_cfg = config.get("monitoring", {})
    trial_id = args.trial_id
    if not trial_id:
        raise ValueError("--trial-id is required")
    sources = resolve_sources(args, config)
    interval = (
        float(args.interval)
        if args.interval is not None
        else float(monitoring_cfg.get("requested_interval_seconds", 0.05))
    )
    duration = (
        float(args.duration)
        if args.duration is not None
        else float(monitoring_cfg.get("default_duration_seconds", 30.0))
    )
    cli_timeout = (
        float(args.cli_timeout)
        if args.cli_timeout is not None
        else float(monitoring_cfg.get("cli_timeout_seconds", 2.0))
    )
    max_failures = (
        int(args.max_consecutive_failures)
        if args.max_consecutive_failures is not None
        else int(monitoring_cfg.get("max_consecutive_failures", 20))
    )
    if interval <= 0:
        raise ValueError("--interval must be positive")
    if duration < 0:
        raise ValueError("--duration cannot be negative")
    if cli_timeout <= 0:
        raise ValueError("--cli-timeout must be positive")
    if max_failures <= 0:
        raise ValueError("--max-consecutive-failures must be positive")
    if args.max_samples is not None and args.max_samples <= 0:
        raise ValueError("--max-samples must be positive")

    default_output, default_summary, default_error_log = default_paths(trial_id, config)
    output = (args.output or default_output).expanduser()
    summary_output = (args.summary_output or default_summary).expanduser()
    error_log = (args.error_log or default_error_log).expanduser()
    for path in (output, summary_output, error_log):
        if path.exists() and not args.overwrite:
            raise FileExistsError(f"Output exists; use --overwrite: {path}")

    executable = args.cli_executable or str(config["switch"]["cli_executable"])
    thrift_port = int(args.thrift_port or config["switch"]["thrift_port"])
    runtime_fields = runtime_fields_for_variant(args.variant, registers, counters)
    commands, expected = build_cli_commands(sources, runtime_fields)

    plan = {
        "trial_id": trial_id,
        "variant": args.variant,
        "sources": [source.__dict__ for source in sources],
        "requested_interval_seconds": interval,
        "duration_seconds": duration,
        "max_samples": args.max_samples,
        "cli_executable": executable,
        "thrift_port": thrift_port,
        "cli_timeout_seconds": cli_timeout,
        "runtime_commands_per_cycle": len(commands),
        "output": str(output),
        "summary_output": str(summary_output),
        "error_log": str(error_log),
    }
    if args.dry_run:
        print(json.dumps(plan, indent=2, sort_keys=True))
        return 0

    output.parent.mkdir(parents=True, exist_ok=True)
    if error_log.exists() and args.overwrite:
        error_log.unlink()

    stop = StopController()
    signal.signal(signal.SIGINT, stop.request)
    signal.signal(signal.SIGTERM, stop.request)

    fieldnames = csv_fieldnames()
    schema_fields = [field["name"] for field in schema.get("fields", [])]
    if fieldnames != schema_fields:
        raise ValueError("telemetry_schema.json fields do not match analyzer CSV fields")

    budget_cap = int(config["semantiguard"]["budget_cap"])
    previous: Dict[int, Dict[str, Optional[int]]] = {
        source.index: {} for source in sources
    }
    source_summaries = {
        source.host: source_summary_template(source) for source in sources
    }
    intervals: List[float] = []
    cli_durations: List[float] = []
    sample_cycles = 0
    source_rows = 0
    successful_rows = 0
    failed_rows = 0
    consecutive_failures = 0
    maximum_consecutive_failures = 0
    stop_reason = "completed"
    started_wallclock = utc_now()
    started_monotonic = time.monotonic()
    previous_cycle_start: Optional[float] = None
    next_deadline = started_monotonic

    print(f"[SemantiGuard] trial={trial_id} variant={args.variant}")
    print(
        "[SemantiGuard] watching "
        + ", ".join(f"{s.host}:{s.ip}[{s.index}]" for s in sources)
    )
    print(
        f"[SemantiGuard] requested interval={interval:.4f}s "
        f"({1.0 / interval:.2f} Hz), duration={duration:.2f}s"
    )
    print(f"[SemantiGuard] telemetry={output}")

    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()

        while True:
            now = time.monotonic()
            if sample_cycles > 0 and now < next_deadline:
                time.sleep(next_deadline - now)
            cycle_start = time.monotonic()
            elapsed = cycle_start - started_monotonic
            if duration > 0 and sample_cycles > 0 and elapsed >= duration:
                stop_reason = "duration_reached"
                break
            if args.max_samples is not None and sample_cycles >= args.max_samples:
                stop_reason = "max_samples_reached"
                break
            if stop.stop_requested:
                stop_reason = f"signal:{stop.signal_name or 'unknown'}"
                break

            actual_interval = (
                None
                if previous_cycle_start is None
                else cycle_start - previous_cycle_start
            )
            if actual_interval is not None:
                intervals.append(actual_interval)
            previous_cycle_start = cycle_start
            timestamp = utc_now()

            cli_result = execute_cli(executable, thrift_port, commands, cli_timeout)
            cli_durations.append(cli_result.duration_seconds)
            combined_output = cli_result.stdout + "\n" + cli_result.stderr
            values, missing_all = parse_cli_values(combined_output, expected)
            cli_error_text = cli_result.error
            if cli_result.returncode != 0 and not cli_error_text:
                cli_error_text = f"simple_switch_CLI return code {cli_result.returncode}"
            if re.search(r"\b(error|invalid|unknown)\b", combined_output, re.IGNORECASE):
                cli_error_text = (
                    (cli_error_text + "; ") if cli_error_text else ""
                ) + "CLI output contains an error indicator"

            cycle_success = not missing_all and not cli_error_text
            if cycle_success:
                consecutive_failures = 0
            else:
                consecutive_failures += 1
                maximum_consecutive_failures = max(
                    maximum_consecutive_failures, consecutive_failures
                )
                write_cli_error(
                    error_log, sample_cycles, timestamp, cli_result, missing_all
                )

            for source in sources:
                current: Dict[str, Optional[int]] = {}
                missing_for_source: List[str] = []
                for field in runtime_fields:
                    value = values.get((field.logical_name, source.index))
                    current[field.logical_name] = value
                    if value is None and field.required:
                        missing_for_source.append(field.logical_name)
                previous_for_source = previous[source.index]

                budget = current.get("budget")
                previous_budget = previous_for_source.get("budget")
                budget_delta = (
                    budget - previous_budget
                    if budget is not None and previous_budget is not None
                    else None
                )
                last_ts = current.get("last_admitted_timestamp")
                previous_last_ts = previous_for_source.get("last_admitted_timestamp")

                current_counters = {
                    name: current.get(name) for name in COUNTER_LOGICAL_NAMES
                }
                counter_deltas: Dict[str, Optional[int]] = {}
                counter_reset = False
                for name, value in current_counters.items():
                    previous_value = previous_for_source.get(name)
                    delta = (
                        value - previous_value
                        if value is not None and previous_value is not None
                        else None
                    )
                    if delta is not None and delta < 0:
                        counter_reset = True
                    counter_deltas[name] = delta

                row_success = not missing_for_source and not cli_error_text
                status, flags = classify_row(
                    args.variant,
                    budget,
                    budget_delta,
                    counter_deltas,
                    row_success,
                    budget_cap,
                )
                if counter_reset:
                    flags.append("COUNTER_DECREASED")
                error_message = cli_error_text
                row: Dict[str, Any] = {
                    "schema_version": 1,
                    "trial_id": trial_id,
                    "sample_id": sample_cycles,
                    "wallclock_timestamp_utc": timestamp,
                    "monotonic_ns": time.monotonic_ns(),
                    "elapsed_seconds": round(elapsed, 9),
                    "requested_poll_interval_seconds": interval,
                    "actual_poll_interval_seconds": actual_interval,
                    "cli_roundtrip_seconds": cli_result.duration_seconds,
                    "variant": args.variant,
                    "source_host": source.host,
                    "source_role": source.role,
                    "source_ip": source.ip,
                    "register_index": source.index,
                    "expected_refill_rate": args.expected_refill_rate,
                    "budget": budget,
                    "previous_budget": previous_budget,
                    "budget_delta": budget_delta,
                    "last_admitted_timestamp": last_ts,
                    "previous_last_admitted_timestamp": previous_last_ts,
                    "refill_rate": current.get("refill_rate"),
                    "initialization_flag": current.get("initialization_flag"),
                    "counter_reset_detected": counter_reset,
                    "sample_status": status,
                    "event_flags": ";".join(sorted(set(flags))),
                    "read_success": row_success,
                    "missing_fields": ";".join(missing_for_source),
                    "error_message": error_message,
                }
                row.update(current_counters)
                row.update(
                    {f"{name}_delta": delta for name, delta in counter_deltas.items()}
                )
                writer.writerow({key: blank_if_none(row.get(key)) for key in fieldnames})
                source_rows += 1
                if row_success:
                    successful_rows += 1
                else:
                    failed_rows += 1
                update_source_summary(
                    source_summaries[source.host], row, current_counters, counter_deltas
                )

                for name, value in current.items():
                    if value is not None:
                        previous_for_source[name] = value

            handle.flush()
            sample_cycles += 1
            if consecutive_failures >= max_failures:
                stop_reason = "maximum_consecutive_failures"
                break
            next_deadline = cycle_start + interval
            if stop.stop_requested:
                stop_reason = f"signal:{stop.signal_name or 'unknown'}"
                break

    ended_wallclock = utc_now()
    ended_monotonic = time.monotonic()
    interval_stats = numeric_stats(intervals)
    interval_stats["effective_polling_rate_hz"] = (
        1.0 / interval_stats["median"]
        if interval_stats["median"] not in (None, 0)
        else None
    )
    summary: Dict[str, Any] = {
        "schema_version": 1,
        "trial_id": trial_id,
        "variant": args.variant,
        "scientific_scope": (
            "External BMv2 register/counter observation; timestamps are not "
            "packet-internal enforcement latency."
        ),
        "started_utc": started_wallclock,
        "ended_utc": ended_wallclock,
        "elapsed_seconds": ended_monotonic - started_monotonic,
        "stop_reason": stop_reason,
        "requested_poll_interval_seconds": interval,
        "requested_polling_rate_hz": 1.0 / interval,
        "poll_interval_statistics_seconds": interval_stats,
        "cli_roundtrip_statistics_seconds": numeric_stats(cli_durations),
        "sample_cycles_attempted": sample_cycles,
        "source_rows_written": source_rows,
        "successful_source_rows": successful_rows,
        "failed_source_rows": failed_rows,
        "source_row_success_rate": (
            successful_rows / source_rows if source_rows else None
        ),
        "maximum_consecutive_failures_observed": maximum_consecutive_failures,
        "runtime_commands_per_cycle": len(commands),
        "thrift_port": thrift_port,
        "sources": source_summaries,
        "files": {
            "telemetry_csv": str(output),
            "telemetry_csv_sha256": sha256_file(output),
            "analyzer": str(Path(__file__).resolve()),
            "analyzer_sha256": sha256_file(Path(__file__).resolve()),
            "configuration": str(args.config.resolve()),
            "configuration_sha256": sha256_file(args.config),
            "counter_map": str(args.counter_map.resolve()),
            "counter_map_sha256": sha256_file(args.counter_map),
            "telemetry_schema": str(args.schema.resolve()),
            "telemetry_schema_sha256": sha256_file(args.schema),
            "cli_error_log": str(error_log) if error_log.exists() else None,
        },
    }
    atomic_json_write(summary_output, summary)
    print(
        f"[SemantiGuard] complete: cycles={sample_cycles}, rows={source_rows}, "
        f"successful={successful_rows}, failed={failed_rows}"
    )
    print(f"[SemantiGuard] summary={summary_output}")
    return 0 if failed_rows == 0 else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
    except Exception as exc:
        print(f"[ERROR] {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1)
