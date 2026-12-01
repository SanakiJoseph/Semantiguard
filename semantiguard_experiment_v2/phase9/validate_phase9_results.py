#!/usr/bin/env python3
"""Validate Phase 9 trial bundles with separate attack and legitimate refill rates."""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "analysis"))

from common import (
    COUNTERS,
    DEFAULT_ANALYSIS_CONFIG,
    DEFAULT_EXPERIMENT_CONFIG,
    atomic_json,
    counter_delta,
    load_json,
    load_yaml,
    nested,
    safe_float,
    safe_int,
    state_register,
    trial_directories,
    write_csv,
)
from build_trial_manifest import MANIFEST_FIELDS, build_row

REPORT_FIELDS = [
    "trial_id", "trial_directory", "validation_status", "eligible_for_analysis",
    "error_count", "warning_count", "errors", "warnings", "completion_status",
    "variant", "traffic_type", "R", "refill_rate", "repetition",
]


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials-dir", type=Path, default=None)
    parser.add_argument("--processed-dir", type=Path, default=None)
    parser.add_argument("--reports-dir", type=Path, default=None)
    parser.add_argument("--experiment-config", type=Path, default=DEFAULT_EXPERIMENT_CONFIG)
    parser.add_argument("--analysis-config", type=Path, default=DEFAULT_ANALYSIS_CONFIG)
    parser.add_argument("--skip-pcap-counts", action="store_true")
    return parser.parse_args(argv)


def issue(bucket: List[str], code: str, message: str) -> None:
    bucket.append(f"{code}: {message}")


def required_artifacts(trial_dir: Path, row: Mapping[str, Any]) -> List[Path]:
    required = [
        trial_dir / "COMPLETE",
        trial_dir / "trial_plan.json",
        trial_dir / "metadata.json",
        trial_dir / "telemetry.csv",
        trial_dir / "telemetry_summary.json",
        trial_dir / "telemetry_validation.json",
        trial_dir / "state" / "initial_state.json",
        trial_dir / "state" / "final_state.json",
        trial_dir / "state" / "initial_state_raw.txt",
        trial_dir / "state" / "final_state_raw.txt",
        trial_dir / "environment" / "environment_summary.json",
    ]
    traffic = row.get("traffic_type")
    if traffic in {"salr", "mixed"}:
        traffic_dir = trial_dir / "traffic"
        if not any(traffic_dir.glob("*_generator.json")):
            required.append(traffic_dir / "<salr_generator_missing>.json")
    if traffic in {"tcp_iperf", "udp_iperf", "mixed"}:
        required.append(trial_dir / "traffic" / "iperf3_client.json")
    if traffic == "ping":
        required.append(trial_dir / "traffic" / "ping.txt")
    if traffic in {"icmp", "udp", "tcp_syn"}:
        traffic_dir = trial_dir / "traffic"
        if not any(traffic_dir.glob("*legitimate*_generator.json")) and not any(traffic_dir.glob("legitimate_generator.json")):
            required.append(traffic_dir / "<legitimate_generator_missing>.json")
    return required


def validate_trial(
    trial_dir: Path,
    row: Dict[str, Any],
    experiment: Mapping[str, Any],
    analysis: Mapping[str, Any],
) -> Tuple[str, List[str], List[str]]:
    errors: List[str] = []
    warnings: List[str] = []
    missing = [str(path.relative_to(trial_dir)) if path.is_relative_to(trial_dir) else str(path) for path in required_artifacts(trial_dir, row) if not path.exists()]
    if missing:
        for name in missing:
            issue(errors, "MISSING_ARTIFACT", name)
        return "INCOMPLETE", errors, warnings

    metadata = load_json(trial_dir / "metadata.json", {}) or {}
    telemetry = load_json(trial_dir / "telemetry_summary.json", {}) or {}
    telemetry_validation = load_json(trial_dir / "telemetry_validation.json", {}) or {}
    initial = load_json(trial_dir / "state" / "initial_state.json", {}) or {}
    final = load_json(trial_dir / "state" / "final_state.json", {}) or {}
    plan = load_json(trial_dir / "trial_plan.json", {}) or {}

    if row.get("completion_status") != "COMPLETE":
        issue(errors, "TRIAL_NOT_COMPLETE", str(row.get("completion_status")))
    if metadata.get("status") != "COMPLETE":
        issue(errors, "METADATA_NOT_COMPLETE", str(metadata.get("status")))
    if telemetry_validation.get("valid") is not True:
        issue(errors, "TELEMETRY_INVALID", f"errors={telemetry_validation.get('errors')}")
    success_rate = safe_float(telemetry.get("source_row_success_rate"))
    minimum_success = float(nested(analysis, "validation", "telemetry_minimum_success_rate", default=1.0))
    if success_rate is None:
        issue(errors, "MISSING_TELEMETRY_SUCCESS_RATE", "telemetry summary has no success rate")
    elif success_rate < minimum_success:
        issue(errors, "TELEMETRY_READ_FAILURE", f"success_rate={success_rate:.6f}")

    pcap_enabled = bool(row.get("pcap_enabled"))
    if pcap_enabled and bool(nested(analysis, "validation", "require_nonempty_pcaps_when_enabled", default=True)):
        for port in (1, 2, 3):
            path = trial_dir / "pcap" / f"s1-eth{port}.pcap"
            if not path.is_file() or path.stat().st_size <= 24:
                issue(errors, "PCAP_MISSING_OR_EMPTY", str(path.relative_to(trial_dir)))

    variant = row.get("variant")
    refill_rate = safe_int(row.get("refill_rate")) or 0
    legitimate_refill_rate = safe_int(plan.get("legitimate_refill_rate"))
    if legitimate_refill_rate is None:
        legitimate_refill_rate = refill_rate
    budget_cap = int(nested(experiment, "semantiguard", "budget_cap", default=100000))
    if variant == "guarded":
        for host in ("h1", "h2", "h3"):
            expected_rate = legitimate_refill_rate if host == "h3" else refill_rate
            expected = {
                "budget": budget_cap,
                "last_admitted_timestamp": 0,
                "refill_rate": expected_rate,
                "initialization_flag": 0,
            }
            for register, value in expected.items():
                observed = state_register(initial, host, register)
                if observed is None:
                    issue(errors, "INITIAL_REGISTER_MISSING", f"{host}.{register}")
                elif observed != value:
                    issue(errors, "INITIAL_REGISTER_MISMATCH", f"{host}.{register}: expected={value}, observed={observed}")

    for host in ("h1", "h2", "h3"):
        for counter in COUNTERS:
            delta = counter_delta(initial, final, host, counter)
            if delta is None:
                issue(errors, "COUNTER_MISSING", f"{host}.{counter}")
            elif delta < 0:
                issue(errors, "COUNTER_DECREASED", f"{host}.{counter} delta={delta}")

    traffic = str(row.get("traffic_type") or "")
    attack_ipv4 = safe_int(row.get("attack_ipv4_packets"))
    attack_admitted = safe_int(row.get("attack_admitted"))
    attack_dropped = safe_int(row.get("attack_dropped"))
    attack_route = safe_int(row.get("attack_route_misses"))
    if attack_ipv4 is not None and attack_admitted is not None and attack_dropped is not None:
        if attack_admitted + attack_dropped != attack_ipv4:
            issue(warnings, "ATTACK_ACCOUNTING_MISMATCH", f"ipv4={attack_ipv4}, admitted+dropped={attack_admitted + attack_dropped}")
        if attack_route and attack_route > 0:
            issue(warnings, "ATTACK_ROUTE_MISS", f"route_miss_packets={attack_route}")

    if traffic in {"salr", "mixed"}:
        salr = safe_int(row.get("attack_salr_packets"))
        salr_admit = safe_int(row.get("attack_salr_admitted"))
        salr_drop = safe_int(row.get("attack_salr_dropped"))
        if None not in (salr, salr_admit, salr_drop) and salr_admit + salr_drop != salr:
            issue(errors, "SALR_ACCOUNTING_MISMATCH", f"salr={salr}, admitted+dropped={salr_admit + salr_drop}")
        submitted = safe_int(row.get("packet_count_submitted"))
        if submitted is not None and salr is not None and submitted != salr:
            issue(warnings, "GENERATOR_COUNTER_DIFFERENCE", f"submitted={submitted}, switch_salr={salr}")

    complexity = safe_int(row.get("R"))
    count = safe_int(row.get("packet_count_submitted")) or safe_int(row.get("packet_count_requested"))
    if traffic == "salr" and count == 1 and refill_rate == 0 and complexity is not None and variant == "guarded":
        salr_admit = safe_int(row.get("attack_salr_admitted"))
        salr_drop = safe_int(row.get("attack_salr_dropped"))
        final_budget = safe_int(row.get("attack_final_budget"))
        base = int(nested(experiment, "semantiguard", "salr_base_cost", default=1000))
        cost = base * (complexity + 1)
        if cost <= budget_cap:
            expected_budget = budget_cap - cost
            if salr_admit != 1 or salr_drop != 0:
                issue(errors, "BOUNDARY_ADMISSION_MISMATCH", f"R={complexity}, admitted={salr_admit}, dropped={salr_drop}")
            if final_budget != expected_budget:
                issue(errors, "BOUNDARY_BUDGET_MISMATCH", f"R={complexity}, expected={expected_budget}, observed={final_budget}")
        else:
            if salr_admit != 0 or salr_drop != 1:
                issue(errors, "BOUNDARY_REJECTION_MISMATCH", f"R={complexity}, admitted={salr_admit}, dropped={salr_drop}")
            if final_budget != budget_cap:
                issue(errors, "REJECTION_BUDGET_NOT_PRESERVED", f"R={complexity}, expected={budget_cap}, observed={final_budget}")

    # Nonzero-refill trials are compared with the independent PCAP-timed
    # canonical model during Phase 9 analysis.
    if variant == "guarded" and refill_rate > 0 and (safe_int(row.get("attack_salr_dropped")) or 0) > 1:
        issue(warnings, "NONZERO_REFILL_MODEL_COMPARISON_REQUIRED", "repeated rejections with nonzero refill require the Phase 9 PCAP-timed model comparison")

    if errors:
        return "INVALID", errors, warnings
    if warnings:
        return "VALID_WITH_WARNING", errors, warnings
    return "VALID", errors, warnings


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    experiment = load_yaml(args.experiment_config)
    analysis = load_yaml(args.analysis_config)
    trials_dir = args.trials_dir or PROJECT_ROOT / nested(analysis, "paths", "trials_directory", default="results/trials")
    processed = args.processed_dir or PROJECT_ROOT / nested(analysis, "paths", "processed_directory", default="results/processed")
    reports = args.reports_dir or PROJECT_ROOT / nested(analysis, "paths", "reports_directory", default="results/analysis_reports")
    accepted = set(nested(analysis, "validation", "accepted_statuses", default=["VALID", "VALID_WITH_WARNING"]))

    manifest_rows: List[Dict[str, Any]] = []
    report_rows: List[Dict[str, Any]] = []
    detailed: List[Dict[str, Any]] = []
    for trial_dir in trial_directories(trials_dir):
        row = build_row(trial_dir, experiment, analysis, args.skip_pcap_counts)
        status, errors, warnings = validate_trial(trial_dir, row, experiment, analysis)
        row["validation_status"] = status
        row["validation_error_count"] = len(errors)
        row["validation_warning_count"] = len(warnings)
        row["eligible_for_analysis"] = status in accepted
        manifest_rows.append(row)
        report_rows.append({
            "trial_id": row["trial_id"],
            "trial_directory": row["trial_directory"],
            "validation_status": status,
            "eligible_for_analysis": status in accepted,
            "error_count": len(errors),
            "warning_count": len(warnings),
            "errors": errors,
            "warnings": warnings,
            "completion_status": row["completion_status"],
            "variant": row["variant"],
            "traffic_type": row["traffic_type"],
            "R": row["R"],
            "refill_rate": row["refill_rate"],
            "repetition": row["repetition"],
        })
        detailed.append({"trial_id": row["trial_id"], "status": status, "errors": errors, "warnings": warnings})

    processed.mkdir(parents=True, exist_ok=True)
    reports.mkdir(parents=True, exist_ok=True)
    write_csv(processed / "validated_trial_manifest.csv", manifest_rows, MANIFEST_FIELDS)
    atomic_json(processed / "validated_trial_manifest.json", {"schema_version": 1, "rows": manifest_rows})
    write_csv(reports / "trial_validation_report.csv", report_rows, REPORT_FIELDS)
    summary = {
        "schema_version": 1,
        "trials": len(report_rows),
        "valid": sum(row["validation_status"] == "VALID" for row in report_rows),
        "valid_with_warning": sum(row["validation_status"] == "VALID_WITH_WARNING" for row in report_rows),
        "invalid": sum(row["validation_status"] == "INVALID" for row in report_rows),
        "incomplete": sum(row["validation_status"] == "INCOMPLETE" for row in report_rows),
        "eligible": sum(bool(row["eligible_for_analysis"]) for row in report_rows),
        "details": detailed,
    }
    atomic_json(reports / "trial_validation_report.json", summary)
    print(f"[Phase6] validated={len(report_rows)} eligible={summary['eligible']} report={reports / 'trial_validation_report.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
