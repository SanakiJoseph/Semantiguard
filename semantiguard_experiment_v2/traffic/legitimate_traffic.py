#!/usr/bin/env python3
"""Controlled benign-profile packet generator for SemantiGuard Experiment v2.

This utility creates repeatable IPv4 ICMP, UDP, or TCP-SYN packet profiles from
h3 to h2.  It is intended for protocol-counter, forwarding, and false-drop
checks.  It is *not* a TCP throughput benchmark; later trial automation uses
iperf3 for connected TCP and UDP performance measurements.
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
except ImportError as exc:  # pragma: no cover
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
    if host_name not in hosts or not isinstance(hosts[host_name], dict):
        raise ValueError(f"Host {host_name!r} is not defined correctly.")
    return hosts[host_name]


def validate_mac(value: str, label: str) -> str:
    parts = value.lower().split(":")
    if len(parts) != 6 or any(len(part) != 2 for part in parts):
        raise ValueError(f"{label} is invalid: {value}")
    try:
        [int(part, 16) for part in parts]
    except ValueError as exc:
        raise ValueError(f"{label} is invalid: {value}") from exc
    return ":".join(parts)


def atomic_json_write(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
    temporary.replace(path)


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Generate controlled non-SALR IPv4 packets for forwarding, counter, "
            "and false-drop validation."
        )
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--trial-id", required=True)
    parser.add_argument("--source-host", default="h3")
    parser.add_argument("--destination-host", default="h2")
    parser.add_argument("--interface", default=None)
    parser.add_argument("--src-ip", default=None)
    parser.add_argument("--dst-ip", default=None)
    parser.add_argument("--src-mac", default=None)
    parser.add_argument("--dst-mac", default=None)
    parser.add_argument("--protocol", choices=("icmp", "udp", "tcp"), required=True)
    parser.add_argument("--count", type=int, default=100)
    timing = parser.add_mutually_exclusive_group()
    timing.add_argument("--interval", type=float, default=None)
    timing.add_argument("--rate-pps", type=float, default=None)
    parser.add_argument("--payload-bytes", type=int, default=None)
    parser.add_argument("--source-port", type=int, default=40000)
    parser.add_argument("--destination-port", type=int, default=5001)
    parser.add_argument("--tcp-flags", default="S")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args(argv)


def validate_and_resolve(args: argparse.Namespace, config: Dict[str, Any]) -> Dict[str, Any]:
    source = resolve_host(config, args.source_host)
    destination = resolve_host(config, args.destination_host)
    if args.count <= 0:
        raise ValueError("--count must be positive.")
    payload_bytes = (0 if args.protocol == "tcp" else 32) if args.payload_bytes is None else args.payload_bytes
    if payload_bytes < 0 or payload_bytes > 1400:
        raise ValueError("--payload-bytes must be within 0..1400.")
    if not args.tcp_flags:
        raise ValueError("--tcp-flags cannot be empty.")
    if not 1 <= args.source_port <= 65535 or not 1 <= args.destination_port <= 65535:
        raise ValueError("TCP/UDP ports must be within 1..65535.")
    interval = 0.1 if args.interval is None and args.rate_pps is None else args.interval
    if args.rate_pps is not None:
        if args.rate_pps <= 0:
            raise ValueError("--rate-pps must be positive.")
        interval = 1.0 / args.rate_pps
    assert interval is not None
    if interval < 0:
        raise ValueError("--interval cannot be negative.")

    output = args.output or DEFAULT_OUTPUT_ROOT / args.trial_id / "legitimate_generator.json"
    output = output.expanduser()
    if output.exists() and not args.overwrite:
        raise FileExistsError(f"Output exists; use --overwrite to replace it: {output}")

    return {
        "trial_id": args.trial_id,
        "source_host": args.source_host,
        "destination_host": args.destination_host,
        "interface": args.interface or source["interface"],
        "src_ip": str(ipaddress.IPv4Address(args.src_ip or source["ip"])),
        "dst_ip": str(ipaddress.IPv4Address(args.dst_ip or destination["ip"])),
        "src_mac": validate_mac(args.src_mac or source["mac"], "source MAC"),
        "dst_mac": validate_mac(args.dst_mac or destination["mac"], "destination MAC"),
        "protocol": args.protocol,
        "count": args.count,
        "interval_seconds": interval,
        "requested_rate_pps": args.rate_pps,
        "payload_bytes": payload_bytes,
        "source_port": args.source_port,
        "destination_port": args.destination_port,
        "tcp_flags": args.tcp_flags,
        "output": output,
        "dry_run": bool(args.dry_run),
        "overwrite": bool(args.overwrite),
    }


def load_scapy() -> Tuple[Any, ...]:
    try:
        import scapy
        from scapy.all import Ether, ICMP, IP, Raw, TCP, UDP, sendp
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "Scapy is required for transmission. Install it with: "
            "python3 -m pip install scapy"
        ) from exc
    return Ether, ICMP, IP, Raw, TCP, UDP, sendp, getattr(scapy, "__version__", "unknown")


def build_packet(spec: Dict[str, Any]) -> Tuple[Any, str]:
    Ether, ICMP, IP, Raw, TCP, UDP, _sendp, version = load_scapy()
    packet = Ether(src=spec["src_mac"], dst=spec["dst_mac"]) / IP(
        src=spec["src_ip"], dst=spec["dst_ip"], ttl=64
    )
    if spec["protocol"] == "icmp":
        packet = packet / ICMP(type=8, code=0)
    elif spec["protocol"] == "udp":
        packet = packet / UDP(
            sport=spec["source_port"], dport=spec["destination_port"]
        )
    else:
        packet = packet / TCP(
            sport=spec["source_port"],
            dport=spec["destination_port"],
            flags=spec["tcp_flags"],
            seq=1,
        )
    if spec["payload_bytes"]:
        packet = packet / Raw(load=b"L" * spec["payload_bytes"])
    return packet, version


def check_runtime(spec: Dict[str, Any]) -> None:
    if os.geteuid() != 0:
        raise PermissionError("Packet transmission requires root privileges inside Mininet.")
    try:
        socket.if_nametoindex(spec["interface"])
    except OSError as exc:
        raise ValueError(f"Network interface is unavailable: {spec['interface']}") from exc


def make_log(spec: Dict[str, Any], config_path: Path) -> Dict[str, Any]:
    script = Path(__file__).resolve()
    return {
        "schema_version": 1,
        "generator": "SemantiGuard controlled benign-profile generator",
        "generator_version": "2.0.0-phase3",
        "trial_id": spec["trial_id"],
        "status": "PLANNED",
        "dry_run": spec["dry_run"],
        "purpose": (
            "Protocol forwarding/counter/false-drop control. TCP mode emits raw SYN "
            "probes and is not a connected-throughput test."
        ),
        "configuration": {
            key: (str(value) if isinstance(value, Path) else value)
            for key, value in spec.items()
            if key not in {"output", "overwrite"}
        },
        "provenance": {
            "script": str(script),
            "script_sha256": sha256_file(script),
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
            "generator_elapsed_seconds": None,
            "generator_submission_rate_pps": None,
        },
        "interpretation_note": (
            "Generator submission does not establish switch admission or end-to-end receipt; "
            "use Phase 2 counters and packet captures."
        ),
        "error": None,
    }


def print_plan(spec: Dict[str, Any]) -> None:
    print("SemantiGuard v2 controlled benign-profile plan")
    print(f"  trial          : {spec['trial_id']}")
    print(f"  protocol       : {spec['protocol']}")
    print(f"  path           : {spec['source_host']} -> {spec['destination_host']}")
    print(f"  interface      : {spec['interface']}")
    print(f"  addresses      : {spec['src_ip']} -> {spec['dst_ip']}")
    print(f"  count/interval : {spec['count']} / {spec['interval_seconds']} s")
    print(f"  output         : {spec['output']}")
    if spec["protocol"] == "tcp":
        print("  warning        : raw TCP-SYN probes; use iperf3 for throughput")


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    config_path = args.config.expanduser().resolve()
    return_code = 0
    try:
        config = load_config(config_path)
        spec = validate_and_resolve(args, config)
        log = make_log(spec, config_path)
        print_plan(spec)
        if spec["dry_run"]:
            log["status"] = "DRY_RUN_VALIDATED"
            log["timing"]["validated_utc"] = utc_now()
        else:
            check_runtime(spec)
            packet, scapy_version = build_packet(spec)
            log["provenance"]["scapy"] = scapy_version
            _Ether, _ICMP, _IP, _Raw, _TCP, _UDP, sendp, _version = load_scapy()
            log["status"] = "RUNNING"
            log["timing"]["start_utc"] = utc_now()
            start = time.monotonic_ns()
            sendp(
                packet,
                iface=spec["interface"],
                count=spec["count"],
                inter=spec["interval_seconds"],
                verbose=False,
                realtime=False,
            )
            end = time.monotonic_ns()
            elapsed = max((end - start) / 1e9, 0.0)
            log["timing"]["end_utc"] = utc_now()
            log["results"]["packets_submitted"] = spec["count"]
            log["results"]["generator_elapsed_seconds"] = elapsed
            if elapsed > 0:
                log["results"]["generator_submission_rate_pps"] = spec["count"] / elapsed
            log["status"] = "COMPLETE"
    except KeyboardInterrupt:
        if "log" in locals():
            log["status"] = "INTERRUPTED"
            log["error"] = "Interrupted by user"
        return_code = 130
    except Exception as exc:
        if "log" not in locals():
            log = {
                "schema_version": 1,
                "generator": "SemantiGuard controlled benign-profile generator",
                "generator_version": "2.0.0-phase3",
                "status": "FAILED",
                "error": f"{type(exc).__name__}: {exc}",
            }
        else:
            log["status"] = "FAILED"
            log["error"] = f"{type(exc).__name__}: {exc}"
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return_code = 1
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
