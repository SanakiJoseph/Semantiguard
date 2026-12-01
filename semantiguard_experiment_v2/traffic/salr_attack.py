#!/usr/bin/env python3
"""Reproducible SALR traffic generator for SemantiGuard Experiment v2.

Scientific scope
----------------
The 16-bit ``recirc_count`` field is a packet-declared processing-cost class.
This generator does not claim that the value causes real recirculation or that
it measures ALU cycles.  Packet ingress/egress counts and timing must be
verified independently with switch counters and packet captures.

The script supports named Phase 3 arguments and a compatibility adapter for the
original positional forms:

    salr_attack.py R COUNT INTERVAL
    salr_attack.py R COUNT burst
    salr_attack.py R COUNT pulse BURST_SIZE GAP_SECONDS

Named arguments are authoritative and are used by later automation phases.
"""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import platform
import socket
import sys
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Sequence, Tuple

try:
    import yaml
except ImportError as exc:  # pragma: no cover - environment specific
    raise SystemExit(
        "PyYAML is required. Install it with: python3 -m pip install pyyaml"
    ) from exc

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "experiment_config.yaml"
DEFAULT_OUTPUT_ROOT = PROJECT_ROOT / "results" / "traffic_logs"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_config(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"Configuration file not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise ValueError("Experiment configuration must be a YAML mapping.")
    return data


def resolve_host(config: Dict[str, Any], host_name: str) -> Dict[str, Any]:
    hosts = config.get("hosts", {})
    if host_name not in hosts:
        raise ValueError(f"Host {host_name!r} is not defined in the experiment configuration.")
    host = hosts[host_name]
    if not isinstance(host, dict):
        raise ValueError(f"Configuration for host {host_name!r} is invalid.")
    return host


def default_log_path(trial_id: str) -> Path:
    return DEFAULT_OUTPUT_ROOT / trial_id / "salr_generator.json"


def default_events_path(trial_id: str) -> Path:
    return DEFAULT_OUTPUT_ROOT / trial_id / "salr_events.jsonl"


def atomic_json_write(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
    temporary.replace(path)


def append_jsonl(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, sort_keys=True) + "\n")


def validate_mac(value: str, label: str) -> str:
    parts = value.lower().split(":")
    if len(parts) != 6 or any(len(part) != 2 for part in parts):
        raise ValueError(f"{label} is not a six-octet MAC address: {value}")
    try:
        [int(part, 16) for part in parts]
    except ValueError as exc:
        raise ValueError(f"{label} contains a non-hexadecimal octet: {value}") from exc
    return ":".join(parts)


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Generate protocol-253 packets carrying the SemantiGuard declared "
            "complexity field and write a machine-readable execution log."
        )
    )
    parser.add_argument("legacy", nargs="*", help=argparse.SUPPRESS)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--trial-id", default=None)
    parser.add_argument("--source-host", default="h1")
    parser.add_argument("--destination-host", default="h2")
    parser.add_argument("--interface", default=None)
    parser.add_argument("--src-ip", default=None)
    parser.add_argument("--dst-ip", default=None)
    parser.add_argument("--src-mac", default=None)
    parser.add_argument("--dst-mac", default=None)
    parser.add_argument("--complexity", "-R", type=int, default=None)
    parser.add_argument(
        "--mode",
        choices=("standard", "burst", "pulse", "rate-controlled"),
        default=None,
    )
    parser.add_argument("--count", type=int, default=None)
    parser.add_argument("--interval", type=float, default=None)
    parser.add_argument("--rate-pps", type=float, default=None)
    parser.add_argument("--burst-size", type=int, default=None)
    parser.add_argument("--gap-seconds", type=float, default=None)
    parser.add_argument("--payload-bytes", type=int, default=0)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--events-output", type=Path, default=None)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and log the planned transmission without importing Scapy or sending packets.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Permit replacement of an existing generator log.",
    )
    args = parser.parse_args(argv)
    return apply_legacy_adapter(args, parser)


def apply_legacy_adapter(args: argparse.Namespace, parser: argparse.ArgumentParser) -> argparse.Namespace:
    if not args.legacy:
        return args
    if any(
        value is not None
        for value in (args.complexity, args.mode, args.count, args.interval, args.rate_pps)
    ):
        parser.error("Do not combine legacy positional arguments with named traffic arguments.")
    if len(args.legacy) < 3:
        parser.error("Legacy use requires: R COUNT INTERVAL|burst|pulse [BURST_SIZE GAP].")
    try:
        args.complexity = int(args.legacy[0])
        args.count = int(args.legacy[1])
    except ValueError:
        parser.error("Legacy R and COUNT values must be integers.")
    mode_or_interval = args.legacy[2].lower()
    if mode_or_interval == "burst":
        args.mode = "burst"
    elif mode_or_interval == "pulse":
        if len(args.legacy) != 5:
            parser.error("Legacy pulse use requires R COUNT pulse BURST_SIZE GAP_SECONDS.")
        try:
            args.burst_size = int(args.legacy[3])
            args.gap_seconds = float(args.legacy[4])
        except ValueError:
            parser.error("Legacy BURST_SIZE and GAP_SECONDS are invalid.")
        args.mode = "pulse"
    else:
        try:
            args.interval = float(mode_or_interval)
        except ValueError:
            parser.error("Legacy third argument must be burst, pulse, or an interval in seconds.")
        args.mode = "standard"
    return args


def validate_and_resolve(args: argparse.Namespace, config: Dict[str, Any]) -> Dict[str, Any]:
    source = resolve_host(config, args.source_host)
    destination = resolve_host(config, args.destination_host)
    sem = config["semantiguard"]

    complexity = args.complexity
    if complexity is None:
        raise ValueError("--complexity is required.")
    if not 0 <= complexity <= 0xFFFF:
        raise ValueError("--complexity must fit the unsigned 16-bit SALR field (0..65535).")

    count = args.count
    if count is None or count <= 0:
        raise ValueError("--count must be a positive integer.")

    mode = args.mode or "standard"
    interval = args.interval
    rate_pps = args.rate_pps
    burst_size = args.burst_size
    gap_seconds = args.gap_seconds

    if mode == "standard":
        interval = 0.1 if interval is None else interval
        if interval < 0:
            raise ValueError("--interval cannot be negative.")
    elif mode == "burst":
        interval = 0.0
    elif mode == "rate-controlled":
        if rate_pps is None or rate_pps <= 0:
            raise ValueError("--rate-pps must be positive in rate-controlled mode.")
        interval = 1.0 / rate_pps
    elif mode == "pulse":
        if burst_size is None or burst_size <= 0:
            raise ValueError("--burst-size must be positive in pulse mode.")
        if gap_seconds is None or gap_seconds < 0:
            raise ValueError("--gap-seconds must be non-negative in pulse mode.")
        if burst_size > count:
            raise ValueError("--burst-size cannot exceed --count.")
        interval = 0.0

    if args.payload_bytes < 0:
        raise ValueError("--payload-bytes cannot be negative.")
    if args.payload_bytes > 1400:
        raise ValueError("--payload-bytes is limited to 1400 to avoid unintended fragmentation.")

    src_ip = str(ipaddress.IPv4Address(args.src_ip or source["ip"]))
    dst_ip = str(ipaddress.IPv4Address(args.dst_ip or destination["ip"]))
    src_mac = validate_mac(args.src_mac or source["mac"], "source MAC")
    dst_mac = validate_mac(args.dst_mac or destination["mac"], "destination MAC")
    interface = args.interface or source["interface"]
    trial_id = args.trial_id or f"SALR_R{complexity:03d}_{mode.upper()}"
    output = (args.output or default_log_path(trial_id)).expanduser()
    events_output = (args.events_output or default_events_path(trial_id)).expanduser()

    if output.exists() and not args.overwrite:
        raise FileExistsError(f"Output exists; use --overwrite to replace it: {output}")
    if events_output.exists() and not args.overwrite:
        raise FileExistsError(
            f"Events output exists; use --overwrite to replace it: {events_output}"
        )

    salr_base_cost = int(sem["salr_base_cost"])
    budget_cap = int(sem["budget_cap"])
    cost = salr_base_cost * (complexity + 1)

    return {
        "trial_id": trial_id,
        "source_host": args.source_host,
        "destination_host": args.destination_host,
        "interface": interface,
        "src_ip": src_ip,
        "dst_ip": dst_ip,
        "src_mac": src_mac,
        "dst_mac": dst_mac,
        "complexity": complexity,
        "mode": mode,
        "count": count,
        "interval_seconds": interval,
        "requested_rate_pps": rate_pps,
        "burst_size": burst_size,
        "gap_seconds": gap_seconds,
        "payload_bytes": args.payload_bytes,
        "salr_protocol": int(sem["salr_ip_protocol"]),
        "salr_base_cost": salr_base_cost,
        "budget_cap": budget_cap,
        "declared_cost_per_packet": cost,
        "maximum_potentially_admissible_r": int(sem["maximum_potentially_admissible_r"]),
        "minimum_always_rejected_r": int(sem["minimum_always_rejected_r"]),
        "output": output,
        "events_output": events_output,
        "dry_run": bool(args.dry_run),
        "overwrite": bool(args.overwrite),
    }


def load_scapy() -> Tuple[Any, Any, Any, Any, Any, Any, str]:
    try:
        import scapy
        from scapy.all import Ether, IP, Packet, Raw, ShortField, sendp
    except ImportError as exc:  # pragma: no cover - environment specific
        raise RuntimeError(
            "Scapy is required for transmission. Install it with: "
            "python3 -m pip install scapy"
        ) from exc
    return Ether, IP, Packet, Raw, ShortField, sendp, getattr(scapy, "__version__", "unknown")


def build_packet(spec: Dict[str, Any]) -> Tuple[Any, str]:
    Ether, IP, Packet, Raw, ShortField, _sendp, scapy_version = load_scapy()

    class SALR(Packet):
        name = "SALR"
        fields_desc = [ShortField("recirc_count", 0)]

    packet = (
        Ether(src=spec["src_mac"], dst=spec["dst_mac"])
        / IP(src=spec["src_ip"], dst=spec["dst_ip"], proto=spec["salr_protocol"], ttl=64)
        / SALR(recirc_count=spec["complexity"])
    )
    if spec["payload_bytes"]:
        packet = packet / Raw(load=b"S" * spec["payload_bytes"])
    return packet, scapy_version


def check_runtime_prerequisites(spec: Dict[str, Any]) -> None:
    if os.geteuid() != 0:
        raise PermissionError("Packet transmission requires root privileges inside the Mininet namespace.")
    try:
        socket.if_nametoindex(spec["interface"])
    except OSError as exc:
        raise ValueError(f"Network interface is unavailable: {spec['interface']}") from exc


def base_log(spec: Dict[str, Any], config_path: Path) -> Dict[str, Any]:
    script_path = Path(__file__).resolve()
    return {
        "schema_version": 1,
        "generator": "SemantiGuard SALR generator",
        "generator_version": "2.0.0-phase3",
        "scientific_scope": (
            "Protocol-253 packets carry a packet-declared processing-cost class; "
            "the generator does not establish real recirculation or ALU work."
        ),
        "trial_id": spec["trial_id"],
        "status": "PLANNED",
        "dry_run": spec["dry_run"],
        "configuration": {
            key: (str(value) if isinstance(value, Path) else value)
            for key, value in spec.items()
            if key not in {"output", "events_output", "overwrite"}
        },
        "provenance": {
            "script": str(script_path),
            "script_sha256": sha256_file(script_path),
            "experiment_config": str(config_path.resolve()),
            "experiment_config_sha256": sha256_file(config_path.resolve()),
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "hostname": socket.gethostname(),
        },
        "timing": {},
        "results": {
            "packets_requested": spec["count"],
            "packets_submitted": 0,
            "bursts_completed": 0,
            "generator_elapsed_seconds": None,
            "generator_submission_rate_pps": None,
            "estimated_mean_submission_interval_us": None,
        },
        "interpretation_note": (
            "Generator duration measures the userspace send operation, not switch ingress "
            "timestamps, packet residence time, or enforcement latency."
        ),
        "error": None,
    }


def transmit(spec: Dict[str, Any], log: Dict[str, Any]) -> None:
    check_runtime_prerequisites(spec)
    packet, scapy_version = build_packet(spec)
    log["provenance"]["scapy"] = scapy_version
    # Import sendp through the same lazy loader, avoiding global Scapy dependency.
    _Ether, _IP, _Packet, _Raw, _ShortField, sendp, _version = load_scapy()

    events_path: Path = spec["events_output"]
    if events_path.exists() and spec["overwrite"]:
        events_path.unlink()

    start_wall = utc_now()
    start_mono = time.monotonic_ns()
    log["timing"]["start_utc"] = start_wall
    log["timing"]["start_monotonic_ns"] = start_mono
    submitted = 0
    bursts = 0

    try:
        if spec["mode"] == "pulse":
            while submitted < spec["count"]:
                current = min(spec["burst_size"], spec["count"] - submitted)
                burst_start_wall = utc_now()
                burst_start_mono = time.monotonic_ns()
                sendp(
                    packet,
                    iface=spec["interface"],
                    count=current,
                    inter=0,
                    verbose=False,
                    realtime=False,
                )
                burst_end_mono = time.monotonic_ns()
                submitted += current
                bursts += 1
                append_jsonl(
                    events_path,
                    {
                        "schema_version": 1,
                        "event": "burst_complete",
                        "trial_id": spec["trial_id"],
                        "burst_number": bursts,
                        "packets_submitted": current,
                        "cumulative_packets_submitted": submitted,
                        "start_utc": burst_start_wall,
                        "duration_seconds": (burst_end_mono - burst_start_mono) / 1e9,
                    },
                )
                if submitted < spec["count"]:
                    append_jsonl(
                        events_path,
                        {
                            "schema_version": 1,
                            "event": "configured_gap_start",
                            "trial_id": spec["trial_id"],
                            "after_burst": bursts,
                            "gap_seconds": spec["gap_seconds"],
                            "timestamp_utc": utc_now(),
                        },
                    )
                    time.sleep(spec["gap_seconds"])
        else:
            sendp(
                packet,
                iface=spec["interface"],
                count=spec["count"],
                inter=spec["interval_seconds"],
                verbose=False,
                realtime=False,
            )
            submitted = spec["count"]
            bursts = 1
            append_jsonl(
                events_path,
                {
                    "schema_version": 1,
                    "event": "transmission_complete",
                    "trial_id": spec["trial_id"],
                    "mode": spec["mode"],
                    "packets_submitted": submitted,
                    "timestamp_utc": utc_now(),
                },
            )
    except KeyboardInterrupt:
        log["status"] = "INTERRUPTED"
        raise
    finally:
        end_mono = time.monotonic_ns()
        elapsed = max((end_mono - start_mono) / 1e9, 0.0)
        log["timing"]["end_utc"] = utc_now()
        log["timing"]["end_monotonic_ns"] = end_mono
        log["results"]["packets_submitted"] = submitted
        log["results"]["bursts_completed"] = bursts
        log["results"]["generator_elapsed_seconds"] = elapsed
        if elapsed > 0 and submitted > 0:
            log["results"]["generator_submission_rate_pps"] = submitted / elapsed
            log["results"]["estimated_mean_submission_interval_us"] = elapsed / submitted * 1e6


def print_plan(spec: Dict[str, Any]) -> None:
    print("SemantiGuard v2 SALR traffic plan")
    print(f"  trial          : {spec['trial_id']}")
    print(f"  path           : {spec['source_host']} -> {spec['destination_host']}")
    print(f"  interface      : {spec['interface']}")
    print(f"  L2             : {spec['src_mac']} -> {spec['dst_mac']}")
    print(f"  L3             : {spec['src_ip']} -> {spec['dst_ip']} proto {spec['salr_protocol']}")
    print(f"  declared R     : {spec['complexity']}")
    print(f"  declared cost  : {spec['declared_cost_per_packet']} units/packet")
    print(f"  mode/count     : {spec['mode']} / {spec['count']}")
    if spec["mode"] == "pulse":
        print(f"  pulse          : {spec['burst_size']} packets, {spec['gap_seconds']} s gap")
    else:
        print(f"  interval       : {spec['interval_seconds']} s")
    print(f"  log            : {spec['output']}")
    print(f"  event log      : {spec['events_output']}")
    print("  scope          : declared-cost traffic generation only")


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    config_path = args.config.expanduser().resolve()
    try:
        config = load_config(config_path)
        spec = validate_and_resolve(args, config)
        log = base_log(spec, config_path)
        print_plan(spec)

        if spec["dry_run"]:
            log["status"] = "DRY_RUN_VALIDATED"
            log["timing"]["validated_utc"] = utc_now()
        else:
            log["status"] = "RUNNING"
            atomic_json_write(spec["output"], log)
            transmit(spec, log)
            if log["status"] == "RUNNING":
                log["status"] = "COMPLETE"
    except KeyboardInterrupt:
        if "log" in locals():
            log["error"] = "Interrupted by user"
        return_code = 130
    except Exception as exc:
        if "log" not in locals():
            log = {
                "schema_version": 1,
                "generator": "SemantiGuard SALR generator",
                "generator_version": "2.0.0-phase3",
                "status": "FAILED",
                "error": f"{type(exc).__name__}: {exc}",
            }
        else:
            log["status"] = "FAILED"
            log["error"] = f"{type(exc).__name__}: {exc}"
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return_code = 1
    else:
        return_code = 0
    finally:
        if "log" in locals() and "spec" in locals():
            try:
                atomic_json_write(spec["output"], log)
            except Exception as write_exc:
                print(f"ERROR writing generator log: {write_exc}", file=sys.stderr)
                return_code = 1

    if "log" in locals():
        print(f"Status: {log.get('status')}")
    return return_code


if __name__ == "__main__":
    raise SystemExit(main())
