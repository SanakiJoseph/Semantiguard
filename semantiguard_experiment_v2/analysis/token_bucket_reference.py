#!/usr/bin/env python3
"""Generate canonical and Phase-2-diagnostic token-bucket predictions."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from common import (
    DEFAULT_ANALYSIS_CONFIG,
    DEFAULT_EXPERIMENT_CONFIG,
    atomic_json,
    load_json,
    load_yaml,
    nested,
    safe_float,
    safe_int,
    write_csv,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]

PACKET_FIELDS = [
    "schema_version", "trial_id", "model_semantics", "packet_number", "arrival_seconds",
    "delta_seconds", "delta_ticks", "R", "declared_cost", "refill_rate",
    "budget_before_refill", "refill_credit", "available_budget", "predicted_decision",
    "predicted_budget_after", "timestamp_before", "timestamp_after", "timing_source",
]
TRIAL_FIELDS = [
    "schema_version", "trial_id", "model_semantics", "packets_modelled", "predicted_admitted",
    "predicted_rejected", "predicted_final_budget", "first_rejection_packet",
    "maximum_available_budget", "minimum_budget_after", "timing_source",
]


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--experiment-config", type=Path, default=DEFAULT_EXPERIMENT_CONFIG)
    parser.add_argument("--analysis-config", type=Path, default=DEFAULT_ANALYSIS_CONFIG)
    parser.add_argument("--include-ineligible", action="store_true")
    return parser.parse_args(argv)


def read_manifest(path: Path) -> List[Dict[str, Any]]:
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def arrival_schedule(plan: Mapping[str, Any], trial_dir: Path) -> Tuple[List[float], str]:
    count = safe_int(plan.get("count")) or 0
    if count <= 0:
        return [], "missing"
    # Future generators may write one packet_submitted event per packet.  Use
    # those timestamps when available.  The current Phase 3 generator does not.
    event_files = sorted((trial_dir / "traffic").glob("*_events.jsonl")) if (trial_dir / "traffic").is_dir() else []
    exact: List[float] = []
    for path in event_files:
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                event = json.loads(line)
                if event.get("event") == "packet_submitted" and safe_float(event.get("elapsed_seconds")) is not None:
                    exact.append(float(event["elapsed_seconds"]))
        except (OSError, json.JSONDecodeError):
            exact = []
        if len(exact) == count:
            return sorted(exact), "packet_event_log"

    mode = str(plan.get("salr_mode") or "standard")
    interval = safe_float(plan.get("interval_seconds")) or 0.0
    rate = safe_float(plan.get("rate_pps"))
    if mode == "rate-controlled" and rate and rate > 0:
        interval = 1.0 / rate
    if mode == "pulse":
        burst_size = safe_int(plan.get("burst_size")) or count
        gap = safe_float(plan.get("gap_seconds")) or 0.0
        offsets: List[float] = []
        cursor = 0.0
        packet = 0
        epsilon = 1e-9
        while packet < count:
            current = min(burst_size, count - packet)
            offsets.extend(cursor + i * epsilon for i in range(current))
            packet += current
            if packet < count:
                cursor += gap
        return offsets, "configured_pulse_schedule"
    return [index * interval for index in range(count)], "configured_interval"


def simulate(
    trial_id: str,
    complexity: int,
    refill_rate: int,
    arrivals: Sequence[float],
    budget_cap: int,
    base_cost: int,
    ticks_per_second: int,
    semantics: str,
    timing_source: str,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    budget = budget_cap
    timestamp_ticks = 0
    initialized = False
    admitted = 0
    rejected = 0
    first_rejection: Optional[int] = None
    packet_rows: List[Dict[str, Any]] = []
    max_available = 0
    minimum_after = budget_cap
    previous_arrival = 0.0
    cost = base_cost * (complexity + 1)

    for number, arrival in enumerate(arrivals, start=1):
        now_ticks = int(round(arrival * ticks_per_second))
        if not initialized:
            budget = budget_cap
            timestamp_ticks = now_ticks
            initialized = True
        before = budget
        delta_ticks = max(now_ticks - timestamp_ticks, 0)
        refill = delta_ticks * refill_rate
        available = min(budget_cap, before + refill)
        decision = "ADMIT" if available >= cost else "REJECT"
        after = available - cost if decision == "ADMIT" else available
        if decision == "ADMIT":
            admitted += 1
            timestamp_after = now_ticks
        else:
            rejected += 1
            first_rejection = first_rejection or number
            timestamp_after = timestamp_ticks if semantics == "implemented_phase2" else now_ticks
        packet_rows.append({
            "schema_version": 1,
            "trial_id": trial_id,
            "model_semantics": semantics,
            "packet_number": number,
            "arrival_seconds": arrival,
            "delta_seconds": arrival - previous_arrival if number > 1 else 0.0,
            "delta_ticks": delta_ticks,
            "R": complexity,
            "declared_cost": cost,
            "refill_rate": refill_rate,
            "budget_before_refill": before,
            "refill_credit": refill,
            "available_budget": available,
            "predicted_decision": decision,
            "predicted_budget_after": after,
            "timestamp_before": timestamp_ticks,
            "timestamp_after": timestamp_after,
            "timing_source": timing_source,
        })
        budget = after
        timestamp_ticks = timestamp_after
        previous_arrival = arrival
        max_available = max(max_available, available)
        minimum_after = min(minimum_after, after)

    summary = {
        "schema_version": 1,
        "trial_id": trial_id,
        "model_semantics": semantics,
        "packets_modelled": len(arrivals),
        "predicted_admitted": admitted,
        "predicted_rejected": rejected,
        "predicted_final_budget": budget,
        "first_rejection_packet": first_rejection,
        "maximum_available_budget": max_available if arrivals else None,
        "minimum_budget_after": minimum_after if arrivals else None,
        "timing_source": timing_source,
    }
    return packet_rows, summary


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    experiment = load_yaml(args.experiment_config)
    analysis = load_yaml(args.analysis_config)
    manifest = args.manifest or PROJECT_ROOT / nested(analysis, "paths", "validated_manifest_csv", default="results/processed/validated_trial_manifest.csv")
    output = args.output_dir or PROJECT_ROOT / nested(analysis, "paths", "processed_directory", default="results/processed")
    rows = read_manifest(manifest)
    packet_results: List[Dict[str, Any]] = []
    trial_results: List[Dict[str, Any]] = []
    budget_cap = int(nested(analysis, "model", "budget_cap", default=nested(experiment, "semantiguard", "budget_cap", default=100000)))
    base_cost = int(nested(analysis, "model", "salr_base_cost", default=nested(experiment, "semantiguard", "salr_base_cost", default=1000)))
    ticks = int(nested(analysis, "model", "timestamp_ticks_per_second", default=1000000))
    semantics = [str(nested(analysis, "model", "primary_semantics", default="canonical"))]
    semantics.extend(str(item) for item in nested(analysis, "model", "diagnostic_semantics", default=[]))

    for row in rows:
        if row.get("traffic_type") not in {"salr", "mixed"}:
            continue
        if row.get("variant") != "guarded":
            continue
        eligible = str(row.get("eligible_for_analysis", "")).lower() in {"1", "true", "yes"}
        if not args.include_ineligible and not eligible:
            continue
        complexity = safe_int(row.get("R"))
        refill = safe_int(row.get("refill_rate")) or 0
        trial_dir = Path(str(row.get("trial_directory")))
        plan = load_json(trial_dir / "trial_plan.json", {}) or {}
        if complexity is None:
            continue
        arrivals, timing_source = arrival_schedule(plan, trial_dir)
        for model_semantics in dict.fromkeys(semantics):
            packet_rows, trial_row = simulate(
                str(row.get("trial_id")), complexity, refill, arrivals,
                budget_cap, base_cost, ticks, model_semantics, timing_source,
            )
            packet_results.extend(packet_rows)
            trial_results.append(trial_row)

    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / "reference_model_packet_results.csv", packet_results, PACKET_FIELDS)
    write_csv(output / "reference_model_trial_results.csv", trial_results, TRIAL_FIELDS)
    atomic_json(output / "reference_model_summary.json", {
        "schema_version": 1,
        "packet_rows": len(packet_results),
        "trial_model_rows": len(trial_results),
        "models": list(dict.fromkeys(semantics)),
        "timestamp_ticks_per_second": ticks,
        "timestamp_unit_note": nested(analysis, "model", "timestamp_unit_note"),
    })
    print(f"[Phase6] reference packet_rows={len(packet_results)} trial_models={len(trial_results)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
