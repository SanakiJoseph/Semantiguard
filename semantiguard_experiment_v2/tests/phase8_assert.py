#!/usr/bin/env python3
"""Assertions for live Phase 8 trial bundles."""
from __future__ import annotations
import argparse
import csv
import json
from pathlib import Path
from typing import Any

def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))

def final_host(trial: Path, host: str):
    state = load_json(trial / "state" / "final_state.json")
    return state["hosts"][host]

def require_complete(trial: Path):
    required = [
        "COMPLETE", "trial_plan.json", "metadata.json", "telemetry.csv",
        "telemetry_summary.json", "telemetry_validation.json",
        "state/initial_state_raw.txt", "state/final_state_raw.txt",
        "state/final_state.json", "environment/environment_summary.json",
    ]
    missing = [item for item in required if not (trial / item).is_file()]
    if missing:
        raise SystemExit("Missing required artifacts: " + ", ".join(missing))
    validation = load_json(trial / "telemetry_validation.json")
    if not validation.get("valid", False):
        raise SystemExit("Telemetry validation did not pass.")
    return validation

def cmd_complete(args):
    validation = require_complete(args.trial_dir)
    print(json.dumps({
        "trial": args.trial_dir.name,
        "complete": True,
        "telemetry_rows": validation.get("rows"),
        "telemetry_warnings": validation.get("warnings"),
    }, indent=2))

def cmd_counter(args):
    require_complete(args.trial_dir)
    item = final_host(args.trial_dir, args.host)
    observed = item["counters"].get(args.counter)
    if observed is None or int(observed) < args.minimum:
        raise SystemExit(
            f"{args.host}.{args.counter} expected >= {args.minimum}, observed {observed}"
        )
    print(f"{args.host}.{args.counter}={observed}")

def cmd_boundary(args):
    require_complete(args.trial_dir)
    item = final_host(args.trial_dir, "h1")
    registers = item["registers"]
    counters = item["counters"]
    budget = registers.get("budget")
    admitted = counters.get("salr_admitted_packets")
    dropped = counters.get("salr_dropped_packets")
    if args.r == 99:
        expected = (0, 1, 0)
    elif args.r == 100:
        expected = (100000, 0, 1)
    else:
        raise SystemExit("Boundary assertion supports only R=99 or R=100.")
    if budget != expected[0] or admitted != expected[1] or dropped != expected[2]:
        raise SystemExit(
            f"R={args.r}: expected budget/admitted/dropped={expected}; "
            f"observed {(budget, admitted, dropped)}"
        )
    print(json.dumps({
        "R": args.r, "budget": budget,
        "salr_admitted_packets": admitted,
        "salr_dropped_packets": dropped,
    }, indent=2))

def cmd_telemetry(args):
    validation = require_complete(args.trial_dir)
    rows = list(csv.DictReader((args.trial_dir / "telemetry.csv").open(
        encoding="utf-8", newline=""
    )))
    failed = [row for row in rows if row.get("read_success", "").lower() != "true"]
    if failed:
        raise SystemExit(f"Telemetry contains {len(failed)} failed read rows.")
    if validation.get("errors", 1) != 0:
        raise SystemExit("Telemetry validation contains errors.")
    print(f"telemetry_rows={len(rows)} read_failures=0")

def cmd_pcap(args):
    require_complete(args.trial_dir)
    required = ["s1-eth1.pcap", "s1-eth2.pcap", "s1-eth3.pcap"]
    evidence = {}
    for name in required:
        path = args.trial_dir / "pcap" / name
        size = path.stat().st_size if path.is_file() else 0
        evidence[name] = size
        if size < args.minimum_bytes:
            raise SystemExit(f"PCAP is missing or too small: {name} ({size} bytes)")
    print(json.dumps(evidence, indent=2))

def cmd_timestamp(args):
    require_complete(args.trial_dir)
    rows = list(csv.DictReader((args.trial_dir / "telemetry.csv").open(
        encoding="utf-8", newline=""
    )))
    values = []
    drop_values = []
    for row in rows:
        if row.get("source_host") != "h1":
            continue
        value = row.get("last_admitted_timestamp", "")
        if value:
            values.append(int(value))
            if int(row.get("salr_dropped_packets", "0") or 0) > 0:
                drop_values.append(int(value))
    distinct = sorted(set(drop_values))
    if len(distinct) < args.minimum_distinct:
        raise SystemExit(
            f"Expected at least {args.minimum_distinct} distinct t_last values "
            f"after rejection, observed {len(distinct)}."
        )
    print(json.dumps({
        "distinct_timestamp_values_after_drop": len(distinct),
        "minimum": min(distinct),
        "maximum": max(distinct),
    }, indent=2))

def cmd_analysis(args):
    required = [
        "processed/trial_manifest.csv",
        "analysis_reports/trial_validation_report.csv",
        "tables/model_validation_by_trial.csv",
        "tables/model_validation_summary.csv",
    ]
    missing = [rel for rel in required if not (args.output_root / rel).is_file()]
    if missing:
        raise SystemExit("Missing analysis outputs: " + ", ".join(missing))
    print("analysis_outputs=present")

def parser():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="command", required=True)
    q = sub.add_parser("complete")
    q.add_argument("--trial-dir", type=Path, required=True)
    q.set_defaults(func=cmd_complete)
    q = sub.add_parser("counter")
    q.add_argument("--trial-dir", type=Path, required=True)
    q.add_argument("--host", required=True)
    q.add_argument("--counter", required=True)
    q.add_argument("--minimum", type=int, default=1)
    q.set_defaults(func=cmd_counter)
    q = sub.add_parser("boundary")
    q.add_argument("--trial-dir", type=Path, required=True)
    q.add_argument("--r", type=int, required=True)
    q.set_defaults(func=cmd_boundary)
    q = sub.add_parser("telemetry")
    q.add_argument("--trial-dir", type=Path, required=True)
    q.set_defaults(func=cmd_telemetry)
    q = sub.add_parser("pcap")
    q.add_argument("--trial-dir", type=Path, required=True)
    q.add_argument("--minimum-bytes", type=int, default=24)
    q.set_defaults(func=cmd_pcap)
    q = sub.add_parser("timestamp")
    q.add_argument("--trial-dir", type=Path, required=True)
    q.add_argument("--minimum-distinct", type=int, default=3)
    q.set_defaults(func=cmd_timestamp)
    q = sub.add_parser("analysis")
    q.add_argument("--output-root", type=Path, required=True)
    q.set_defaults(func=cmd_analysis)
    return p

def main():
    args = parser().parse_args()
    args.func(args)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
