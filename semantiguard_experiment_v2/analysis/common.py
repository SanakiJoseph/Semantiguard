#!/usr/bin/env python3
"""Shared utilities for SemantiGuard Phase 6 analysis.

The module intentionally separates raw evidence from derived results.  It never
modifies a trial bundle.  Missing or malformed evidence is returned explicitly
so validation code can classify the trial rather than silently substituting a
value.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import re
import shutil
import statistics
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Mapping, Optional, Sequence, Tuple

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EXPERIMENT_CONFIG = PROJECT_ROOT / "config" / "experiment_config.yaml"
DEFAULT_ANALYSIS_CONFIG = PROJECT_ROOT / "analysis" / "analysis_config.yaml"

COUNTERS = [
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
]


def load_yaml(path: Path) -> Dict[str, Any]:
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"YAML root must be a mapping: {path}")
    return payload


def load_json(path: Path, default: Any = None) -> Any:
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return default


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fieldnames), extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({name: normalize_csv(row.get(name)) for name in fieldnames})


def normalize_csv(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (list, tuple, set)):
        return ";".join(str(item) for item in value)
    if isinstance(value, dict):
        return json.dumps(value, sort_keys=True)
    return value


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def safe_int(value: Any) -> Optional[int]:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def safe_float(value: Any) -> Optional[float]:
    if value in (None, ""):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def nested(mapping: Mapping[str, Any], *keys: str, default: Any = None) -> Any:
    current: Any = mapping
    for key in keys:
        if not isinstance(current, Mapping) or key not in current:
            return default
        current = current[key]
    return current


def trial_directories(root: Path) -> List[Path]:
    if not root.is_dir():
        return []
    return sorted(path for path in root.iterdir() if path.is_dir() and not path.name.startswith("."))


def infer_trial_group(trial_id: str, traffic: str) -> str:
    upper = trial_id.upper()
    prefixes = [
        ("COST_", "cost_sweep"),
        ("THRESHOLD_", "threshold"),
        ("BURST_", "refill_burst"),
        ("PULSE_", "pulse"),
        ("MIX_", "mixed"),
        ("TCP_", "tcp_baseline"),
        ("UDP_", "udp_baseline"),
        ("PING_", "icmp_baseline"),
        ("ICMP_", "icmp_baseline"),
        ("SMOKE_", "smoke"),
    ]
    for prefix, group in prefixes:
        if upper.startswith(prefix):
            return group
    return {
        "salr": "salr",
        "mixed": "mixed",
        "tcp_iperf": "tcp_baseline",
        "udp_iperf": "udp_baseline",
        "ping": "icmp_baseline",
    }.get(traffic, "other")


def host_from_state(state: Mapping[str, Any], host: str) -> Mapping[str, Any]:
    hosts = state.get("hosts", {}) if isinstance(state, Mapping) else {}
    item = hosts.get(host, {}) if isinstance(hosts, Mapping) else {}
    return item if isinstance(item, Mapping) else {}


def state_register(state: Mapping[str, Any], host: str, name: str) -> Optional[int]:
    return safe_int(nested(host_from_state(state, host), "registers", name))


def state_counter(state: Mapping[str, Any], host: str, name: str) -> Optional[int]:
    return safe_int(nested(host_from_state(state, host), "counters", name))


def counter_delta(initial: Mapping[str, Any], final: Mapping[str, Any], host: str, name: str) -> Optional[int]:
    before = state_counter(initial, host, name)
    after = state_counter(final, host, name)
    if before is None or after is None:
        return None
    return after - before


def telemetry_source(summary: Mapping[str, Any], host: str) -> Mapping[str, Any]:
    sources = summary.get("sources", {}) if isinstance(summary, Mapping) else {}
    item = sources.get(host, {}) if isinstance(sources, Mapping) else {}
    return item if isinstance(item, Mapping) else {}


def find_generator_log(trial_dir: Path, prefer_salr: bool = False) -> Optional[Path]:
    traffic_dir = trial_dir / "traffic"
    if not traffic_dir.is_dir():
        return None
    candidates = sorted(traffic_dir.glob("*_generator.json"))
    if prefer_salr:
        salr = [path for path in candidates if "salr" in path.name.lower()]
        if salr:
            return salr[0]
    return candidates[0] if candidates else None


def generator_metrics(path: Optional[Path]) -> Dict[str, Any]:
    payload = load_json(path, {}) if path else {}
    configuration = payload.get("configuration", {}) if isinstance(payload, Mapping) else {}
    results = payload.get("results", {}) if isinstance(payload, Mapping) else {}
    timing = payload.get("timing", {}) if isinstance(payload, Mapping) else {}
    return {
        "generator_status": payload.get("status") if isinstance(payload, Mapping) else None,
        "generator_packets_requested": safe_int(results.get("packets_requested")),
        "generator_packets_submitted": safe_int(results.get("packets_submitted")),
        "generator_elapsed_seconds": safe_float(results.get("generator_elapsed_seconds")),
        "generator_rate_pps": safe_float(results.get("generator_submission_rate_pps")),
        "generator_start_utc": timing.get("start_utc"),
        "generator_end_utc": timing.get("end_utc"),
        "declared_cost_per_packet": safe_int(configuration.get("declared_cost_per_packet")),
    }


def parse_iperf3(path: Path) -> Dict[str, Any]:
    payload = load_json(path, {})
    if not isinstance(payload, Mapping):
        return {}
    end = payload.get("end", {}) if isinstance(payload.get("end"), Mapping) else {}
    start = payload.get("start", {}) if isinstance(payload.get("start"), Mapping) else {}
    test_start = start.get("test_start", {}) if isinstance(start.get("test_start"), Mapping) else {}
    protocol = str(test_start.get("protocol", "")).upper() or None
    sent = end.get("sum_sent", {}) if isinstance(end.get("sum_sent"), Mapping) else {}
    received = end.get("sum_received", {}) if isinstance(end.get("sum_received"), Mapping) else {}
    udp_sum = end.get("sum", {}) if isinstance(end.get("sum"), Mapping) else {}
    if protocol == "UDP" or udp_sum:
        summary = udp_sum or received or sent
        return {
            "iperf_protocol": "UDP",
            "iperf_sender_bps": safe_float(sent.get("bits_per_second")),
            "iperf_receiver_bps": safe_float(summary.get("bits_per_second")),
            "iperf_retransmits": None,
            "iperf_jitter_ms": safe_float(summary.get("jitter_ms")),
            "iperf_lost_packets": safe_int(summary.get("lost_packets")),
            "iperf_packets": safe_int(summary.get("packets")),
            "iperf_loss_percent": safe_float(summary.get("lost_percent")),
            "iperf_seconds": safe_float(summary.get("seconds")),
        }
    return {
        "iperf_protocol": protocol or "TCP",
        "iperf_sender_bps": safe_float(sent.get("bits_per_second")),
        "iperf_receiver_bps": safe_float(received.get("bits_per_second")),
        "iperf_retransmits": safe_int(sent.get("retransmits")),
        "iperf_jitter_ms": None,
        "iperf_lost_packets": None,
        "iperf_packets": None,
        "iperf_loss_percent": None,
        "iperf_seconds": safe_float(received.get("seconds") or sent.get("seconds")),
    }


def parse_ping(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8", errors="replace")
    count = re.search(r"(\d+) packets transmitted,\s*(\d+) (?:packets )?received,.*?([\d.]+)% packet loss", text)
    rtt = re.search(r"(?:rtt|round-trip) min/avg/max/(?:mdev|stddev) = ([\d.]+)/([\d.]+)/([\d.]+)/([\d.]+) ms", text)
    return {
        "ping_transmitted": safe_int(count.group(1)) if count else None,
        "ping_received": safe_int(count.group(2)) if count else None,
        "ping_loss_percent": safe_float(count.group(3)) if count else None,
        "ping_rtt_min_ms": safe_float(rtt.group(1)) if rtt else None,
        "ping_rtt_avg_ms": safe_float(rtt.group(2)) if rtt else None,
        "ping_rtt_max_ms": safe_float(rtt.group(3)) if rtt else None,
        "ping_rtt_mdev_ms": safe_float(rtt.group(4)) if rtt else None,
    }


def pcap_sizes(trial_dir: Path) -> Dict[str, Optional[int]]:
    result: Dict[str, Optional[int]] = {}
    for port in (1, 2, 3):
        path = trial_dir / "pcap" / f"s1-eth{port}.pcap"
        result[f"pcap_s1_eth{port}_bytes"] = path.stat().st_size if path.is_file() else None
    return result


def tshark_packet_count(path: Path, display_filter: str) -> Optional[int]:
    executable = shutil.which("tshark")
    if not executable or not path.is_file() or path.stat().st_size == 0:
        return None
    try:
        proc = subprocess.run(
            [executable, "-r", str(path), "-Y", display_filter, "-T", "fields", "-e", "frame.number"],
            text=True,
            capture_output=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return sum(1 for line in proc.stdout.splitlines() if line.strip())


def pcap_flow_counts(trial_dir: Path, config: Mapping[str, Any]) -> Dict[str, Optional[int]]:
    h1 = nested(config, "hosts", "h1", "ip")
    h2 = nested(config, "hosts", "h2", "ip")
    h3 = nested(config, "hosts", "h3", "ip")
    salr_filter = f"ip.src=={h1} && ip.dst=={h2} && ip.proto==253"
    tcp_filter = f"ip.src=={h3} && ip.dst=={h2} && tcp"
    return {
        "pcap_salr_ingress_packets": tshark_packet_count(trial_dir / "pcap" / "s1-eth1.pcap", salr_filter),
        "pcap_salr_egress_packets": tshark_packet_count(trial_dir / "pcap" / "s1-eth2.pcap", salr_filter),
        "pcap_tcp_ingress_packets": tshark_packet_count(trial_dir / "pcap" / "s1-eth3.pcap", tcp_filter),
        "pcap_tcp_egress_packets": tshark_packet_count(trial_dir / "pcap" / "s1-eth2.pcap", tcp_filter),
    }


def median(values: Iterable[Optional[float]]) -> Optional[float]:
    cleaned = [float(value) for value in values if value is not None and math.isfinite(float(value))]
    return statistics.median(cleaned) if cleaned else None


def quantile(values: Sequence[float], probability: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def descriptive(values: Iterable[Any]) -> Dict[str, Optional[float]]:
    cleaned = [float(value) for value in values if safe_float(value) is not None]
    if not cleaned:
        return {"n": 0, "mean": None, "sd": None, "median": None, "q1": None, "q3": None, "minimum": None, "maximum": None}
    return {
        "n": len(cleaned),
        "mean": statistics.fmean(cleaned),
        "sd": statistics.stdev(cleaned) if len(cleaned) > 1 else 0.0,
        "median": statistics.median(cleaned),
        "q1": quantile(cleaned, 0.25),
        "q3": quantile(cleaned, 0.75),
        "minimum": min(cleaned),
        "maximum": max(cleaned),
    }


def classify_expected_boundary(complexity: Optional[int], budget_cap: int, base_cost: int) -> Optional[str]:
    if complexity is None:
        return None
    cost = base_cost * (complexity + 1)
    return "ADMIT_FROM_FULL" if cost <= budget_cap else "REJECT_FROM_FULL"
