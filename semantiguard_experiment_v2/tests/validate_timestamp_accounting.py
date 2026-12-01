#!/usr/bin/env python3
"""Compare observed accounting with canonical and historical models."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def packet_times(
    pcap: Path,
    source: str,
    destination: str,
) -> list[float]:
    command = [
        "tcpdump",
        "-tt",
        "-n",
        "-r",
        str(pcap),
        (
            f"ip proto 253 and src host {source} "
            f"and dst host {destination}"
        ),
    ]

    proc = subprocess.run(
        command,
        text=True,
        capture_output=True,
        check=True,
    )

    times: list[float] = []

    for line in proc.stdout.splitlines():
        match = re.match(r"^(\d+\.\d+)\s", line)

        if match:
            times.append(float(match.group(1)))

    return times


def simulate(
    times: list[float],
    complexity: int,
    refill_rate: int,
    semantics: str,
) -> dict[str, int]:
    cap = 100_000
    cost = 1_000 * (complexity + 1)

    budget = cap
    timestamp = 0
    admitted = 0
    rejected = 0
    first = True
    base = times[0]

    for raw in times:
        now = int(round((raw - base) * 1_000_000))

        if first:
            timestamp = now
            first = False

        delta = max(now - timestamp, 0)
        available = min(cap, budget + delta * refill_rate)

        if available >= cost:
            budget = available - cost
            admitted += 1
            timestamp = now
        else:
            budget = available
            rejected += 1

            if semantics == "canonical":
                timestamp = now

    return {
        "admitted": admitted,
        "rejected": rejected,
        "final_budget": budget,
    }


def comparison(
    predicted: dict[str, int],
    observed: dict[str, int],
    tolerance_units: int,
) -> dict[str, object]:
    admission_error = (
        observed["admitted"] - predicted["admitted"]
    )
    rejection_error = (
        observed["rejected"] - predicted["rejected"]
    )
    budget_error = abs(
        observed["final_budget"] - predicted["final_budget"]
    )

    count_match = (
        admission_error == 0
        and rejection_error == 0
    )

    budget_match = budget_error <= tolerance_units

    return {
        "admission_error": admission_error,
        "rejection_error": rejection_error,
        "final_budget_absolute_error": budget_error,
        "count_match": count_match,
        "budget_within_tolerance": budget_match,
        "match": count_match and budget_match,
    }


def main() -> int:
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--trial-dir",
        type=Path,
        required=True,
    )
    parser.add_argument(
        "--report",
        type=Path,
        required=True,
    )
    parser.add_argument(
        "--budget-tolerance-microseconds",
        type=int,
        default=1_000,
    )

    args = parser.parse_args()

    plan = load(args.trial_dir / "trial_plan.json")
    state = load(
        args.trial_dir / "state" / "final_state.json"
    )

    pcap = args.trial_dir / "pcap" / "s1-eth1.pcap"

    times = packet_times(
        pcap,
        "10.0.1.1",
        "10.0.2.2",
    )

    if len(times) < 3:
        raise SystemExit(
            "Insufficient protocol-253 packets in ingress "
            f"PCAP: {len(times)}"
        )

    complexity = int(plan["complexity"])
    refill_rate = int(plan["refill_rate"])

    canonical = simulate(
        times,
        complexity,
        refill_rate,
        "canonical",
    )

    legacy = simulate(
        times,
        complexity,
        refill_rate,
        "implemented_phase2",
    )

    h1 = state["hosts"]["h1"]

    observed = {
        "admitted": int(
            h1["counters"]["salr_admitted_packets"]
        ),
        "rejected": int(
            h1["counters"]["salr_dropped_packets"]
        ),
        "final_budget": int(
            h1["registers"]["budget"]
        ),
    }

    tolerance_units = max(
        1,
        refill_rate
        * args.budget_tolerance_microseconds,
    )

    canonical_comparison = comparison(
        canonical,
        observed,
        tolerance_units,
    )

    legacy_comparison = comparison(
        legacy,
        observed,
        tolerance_units,
    )

    canonical_match = bool(
        canonical_comparison["match"]
    )
    legacy_match = bool(
        legacy_comparison["match"]
    )
    diagnostic_conclusive = canonical != legacy

    passed = (
        canonical_match
        and diagnostic_conclusive
        and not legacy_match
    )

    report = {
        "schema_version": 2,
        "trial_id": args.trial_dir.name,
        "packets_from_pcap": len(times),
        "timestamp_scale": (
            "BMv2 microsecond ingress model; Linux "
            "interface-PCAP deltas converted to microseconds"
        ),
        "clock_domain_note": (
            "PCAP timestamps and BMv2 ingress timestamps are "
            "observed in different software clock domains. "
            "Admission and rejection counts require exact "
            "agreement; final budget uses the configured "
            "microsecond-equivalent tolerance."
        ),
        "budget_tolerance_microseconds": (
            args.budget_tolerance_microseconds
        ),
        "budget_tolerance_units": tolerance_units,
        "canonical": canonical,
        "implemented_phase2": legacy,
        "observed": observed,
        "canonical_comparison": canonical_comparison,
        "legacy_comparison": legacy_comparison,
        "canonical_match": canonical_match,
        "legacy_match": legacy_match,
        "diagnostic_conclusive": diagnostic_conclusive,
        "pass": passed,
        "interpretation": (
            "The canonical model must match observed admission "
            "and rejection counts exactly, remain within the "
            "configured PCAP-to-ingress budget tolerance, and "
            "remain distinguishable from the historical "
            "admitted-only timestamp model."
        ),
    }

    args.report.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    args.report.write_text(
        json.dumps(
            report,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )

    print(
        json.dumps(
            report,
            indent=2,
            sort_keys=True,
        )
    )

    if not diagnostic_conclusive:
        return 3

    if not canonical_match or legacy_match:
        return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
