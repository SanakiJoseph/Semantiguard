#!/usr/bin/env python3
"""Build one authoritative row per Phase 5 trial bundle."""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

from common import (
    COUNTERS,
    DEFAULT_ANALYSIS_CONFIG,
    DEFAULT_EXPERIMENT_CONFIG,
    atomic_json,
    classify_expected_boundary,
    counter_delta,
    find_generator_log,
    generator_metrics,
    host_from_state,
    infer_trial_group,
    load_json,
    load_yaml,
    nested,
    parse_iperf3,
    parse_ping,
    pcap_flow_counts,
    pcap_sizes,
    safe_float,
    safe_int,
    state_register,
    telemetry_source,
    trial_directories,
    write_csv,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]

MANIFEST_FIELDS = [
    "schema_version", "analysis_version", "trial_id", "trial_group", "trial_directory",
    "variant", "traffic_type", "salr_mode", "repetition", "R", "declared_cost",
    "expected_full_bucket_decision", "refill_rate", "duration_seconds",
    "packet_count_requested", "packet_count_submitted", "generator_status",
    "generator_elapsed_seconds", "generator_rate_pps", "completion_status",
    "metadata_status", "failure_reason", "pcap_enabled", "artifact_count",
    "telemetry_samples", "telemetry_success_rate", "effective_polling_rate_hz",
    "telemetry_validation_valid", "telemetry_validation_errors", "telemetry_validation_warnings",
    "attack_source_host", "attack_source_ip", "attack_register_index",
    "attack_initial_budget", "attack_minimum_budget", "attack_final_budget",
    "attack_ipv4_packets", "attack_salr_packets", "attack_admitted", "attack_dropped",
    "attack_salr_admitted", "attack_salr_dropped", "attack_route_misses",
    "legitimate_source_host", "legitimate_source_ip", "legitimate_register_index",
    "legitimate_initial_budget", "legitimate_minimum_budget", "legitimate_final_budget",
    "legitimate_ipv4_packets", "legitimate_tcp_packets", "legitimate_udp_packets",
    "legitimate_icmp_packets", "legitimate_admitted", "legitimate_dropped",
    "legitimate_route_misses", "iperf_protocol", "iperf_sender_bps", "iperf_receiver_bps",
    "iperf_retransmits", "iperf_jitter_ms", "iperf_lost_packets", "iperf_packets",
    "iperf_loss_percent", "iperf_seconds", "ping_transmitted", "ping_received",
    "ping_loss_percent", "ping_rtt_min_ms", "ping_rtt_avg_ms", "ping_rtt_max_ms",
    "ping_rtt_mdev_ms", "pcap_s1_eth1_bytes", "pcap_s1_eth2_bytes", "pcap_s1_eth3_bytes",
    "pcap_salr_ingress_packets", "pcap_salr_egress_packets", "pcap_tcp_ingress_packets",
    "pcap_tcp_egress_packets", "validation_status", "validation_error_count",
    "validation_warning_count", "eligible_for_analysis",
]


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials-dir", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--experiment-config", type=Path, default=DEFAULT_EXPERIMENT_CONFIG)
    parser.add_argument("--analysis-config", type=Path, default=DEFAULT_ANALYSIS_CONFIG)
    parser.add_argument("--include-incomplete", action="store_true")
    parser.add_argument("--skip-pcap-counts", action="store_true")
    return parser.parse_args(argv)


def completion_status(trial_dir: Path) -> str:
    if (trial_dir / "COMPLETE").exists():
        return "COMPLETE"
    if (trial_dir / "FAILED").exists():
        return "FAILED"
    if (trial_dir / "RUNNING").exists():
        return "RUNNING"
    return "UNKNOWN"


def source_metrics(
    host: str,
    initial: Mapping[str, Any],
    final: Mapping[str, Any],
    summary: Mapping[str, Any],
) -> Dict[str, Any]:
    source = telemetry_source(summary, host)
    result: Dict[str, Any] = {
        "initial_budget": safe_int(source.get("initial_budget")),
        "minimum_budget": safe_int(source.get("minimum_budget")),
        "final_budget": safe_int(source.get("final_budget")),
    }
    if result["initial_budget"] is None:
        result["initial_budget"] = state_register(initial, host, "budget")
    if result["final_budget"] is None:
        result["final_budget"] = state_register(final, host, "budget")
    if result["minimum_budget"] is None:
        result["minimum_budget"] = result["final_budget"]
    for counter in COUNTERS:
        result[counter] = counter_delta(initial, final, host, counter)
    return result


def build_row(
    trial_dir: Path,
    experiment: Mapping[str, Any],
    analysis: Mapping[str, Any],
    skip_pcap_counts: bool,
) -> Dict[str, Any]:
    plan = load_json(trial_dir / "trial_plan.json", {}) or {}
    metadata = load_json(trial_dir / "metadata.json", {}) or {}
    telemetry = load_json(trial_dir / "telemetry_summary.json", {}) or {}
    telemetry_validation = load_json(trial_dir / "telemetry_validation.json", {}) or {}
    initial = load_json(trial_dir / "state" / "initial_state.json", {}) or {}
    final = load_json(trial_dir / "state" / "final_state.json", {}) or {}
    trial_id = str(plan.get("trial_id") or metadata.get("trial_id") or trial_dir.name)
    variant = str(plan.get("variant") or metadata.get("variant") or "")
    traffic = str(plan.get("traffic") or metadata.get("traffic") or "")
    complexity = safe_int(plan.get("complexity"))
    budget_cap = int(nested(experiment, "semantiguard", "budget_cap", default=100000))
    base_cost = int(nested(experiment, "semantiguard", "salr_base_cost", default=1000))
    declared_cost = base_cost * (complexity + 1) if complexity is not None and traffic in {"salr", "mixed"} else None

    generator_path = find_generator_log(trial_dir, prefer_salr=traffic in {"salr", "mixed"})
    generator = generator_metrics(generator_path)
    attack = source_metrics("h1", initial, final, telemetry)
    legitimate = source_metrics("h3", initial, final, telemetry)
    iperf = parse_iperf3(trial_dir / "traffic" / "iperf3_client.json")
    ping = parse_ping(trial_dir / "traffic" / "ping.txt")
    sizes = pcap_sizes(trial_dir)
    flow_counts = {} if skip_pcap_counts else pcap_flow_counts(trial_dir, experiment)

    polling = nested(telemetry, "poll_interval_statistics_seconds", "effective_polling_rate_hz")
    row: Dict[str, Any] = {
        "schema_version": 1,
        "analysis_version": analysis.get("analysis_version", "2.0.0-phase6"),
        "trial_id": trial_id,
        "trial_group": infer_trial_group(trial_id, traffic),
        "trial_directory": str(trial_dir),
        "variant": variant,
        "traffic_type": traffic,
        "salr_mode": plan.get("salr_mode"),
        "repetition": safe_int(plan.get("repetition")),
        "R": complexity if traffic in {"salr", "mixed"} else None,
        "declared_cost": declared_cost,
        "expected_full_bucket_decision": classify_expected_boundary(complexity, budget_cap, base_cost) if traffic in {"salr", "mixed"} else None,
        "refill_rate": safe_int(plan.get("refill_rate")),
        "duration_seconds": safe_float(plan.get("duration_seconds")),
        "packet_count_requested": generator.get("generator_packets_requested") or safe_int(plan.get("count")),
        "packet_count_submitted": generator.get("generator_packets_submitted"),
        "generator_status": generator.get("generator_status"),
        "generator_elapsed_seconds": generator.get("generator_elapsed_seconds"),
        "generator_rate_pps": generator.get("generator_rate_pps"),
        "completion_status": completion_status(trial_dir),
        "metadata_status": metadata.get("status"),
        "failure_reason": (trial_dir / "failure_reason.txt").read_text(encoding="utf-8", errors="replace").strip() if (trial_dir / "failure_reason.txt").is_file() else None,
        "pcap_enabled": not bool(safe_int(plan.get("pcap_disabled")) or 0),
        "artifact_count": len(metadata.get("artifact_manifest", {})) if isinstance(metadata.get("artifact_manifest"), Mapping) else None,
        "telemetry_samples": safe_int(telemetry.get("sample_cycles_attempted")),
        "telemetry_success_rate": safe_float(telemetry.get("source_row_success_rate")),
        "effective_polling_rate_hz": safe_float(polling),
        "telemetry_validation_valid": telemetry_validation.get("valid"),
        "telemetry_validation_errors": safe_int(telemetry_validation.get("errors")),
        "telemetry_validation_warnings": safe_int(telemetry_validation.get("warnings")),
        "attack_source_host": "h1",
        "attack_source_ip": nested(experiment, "hosts", "h1", "ip"),
        "attack_register_index": safe_int(nested(experiment, "hosts", "h1", "register_index")),
        "legitimate_source_host": "h3",
        "legitimate_source_ip": nested(experiment, "hosts", "h3", "ip"),
        "legitimate_register_index": safe_int(nested(experiment, "hosts", "h3", "register_index")),
        "validation_status": "UNVALIDATED",
        "validation_error_count": None,
        "validation_warning_count": None,
        "eligible_for_analysis": False,
    }
    counter_renames = {
        "ipv4_packets": "ipv4_packets", "salr_packets": "salr_packets",
        "tcp_packets": "tcp_packets", "udp_packets": "udp_packets",
        "icmp_packets": "icmp_packets", "admitted_packets": "admitted",
        "dropped_packets": "dropped", "salr_admitted_packets": "salr_admitted",
        "salr_dropped_packets": "salr_dropped", "route_miss_packets": "route_misses",
    }
    for name, suffix in counter_renames.items():
        row[f"attack_{suffix}"] = attack.get(name)
        row[f"legitimate_{suffix}"] = legitimate.get(name)
    for name in ("initial_budget", "minimum_budget", "final_budget"):
        row[f"attack_{name}"] = attack.get(name)
        row[f"legitimate_{name}"] = legitimate.get(name)
    row.update(iperf)
    row.update(ping)
    row.update(sizes)
    row.update(flow_counts)
    return row


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    experiment = load_yaml(args.experiment_config)
    analysis = load_yaml(args.analysis_config)
    trials_dir = args.trials_dir or PROJECT_ROOT / nested(analysis, "paths", "trials_directory", default="results/trials")
    output_dir = args.output_dir or PROJECT_ROOT / nested(analysis, "paths", "processed_directory", default="results/processed")
    rows: List[Dict[str, Any]] = []
    for trial_dir in trial_directories(trials_dir):
        row = build_row(trial_dir, experiment, analysis, args.skip_pcap_counts)
        if args.include_incomplete or row["completion_status"] == "COMPLETE":
            rows.append(row)
    output_dir.mkdir(parents=True, exist_ok=True)
    write_csv(output_dir / "trial_manifest.csv", rows, MANIFEST_FIELDS)
    atomic_json(output_dir / "trial_manifest.json", {"schema_version": 1, "rows": rows})
    print(f"[Phase6] manifest rows={len(rows)} output={output_dir / 'trial_manifest.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
