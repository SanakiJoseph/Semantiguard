#!/usr/bin/env python3
"""Summarize the live Phase 8 execution record and create the acceptance marker."""
from __future__ import annotations
import argparse
import csv
import json
from datetime import datetime, timezone
from pathlib import Path

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--record", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    rows = list(csv.DictReader(args.record.open(encoding="utf-8", newline="")))
    counts = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    passed = len(rows) == 16 and counts.get("PASS", 0) == 16
    summary = {
        "schema_version": 1,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "record": str(args.record),
        "tests": len(rows),
        "status_counts": counts,
        "phase8_pass": passed,
        "phase9_authorized": passed,
        "rule": "Phase 9 is authorized only when all 16 mandatory tests are PASS.",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n",
                           encoding="utf-8")
    pass_marker = args.output.parent / "PHASE8_PASS"
    fail_marker = args.output.parent / "PHASE8_NOT_PASSED"
    pass_marker.unlink(missing_ok=True)
    fail_marker.unlink(missing_ok=True)
    (pass_marker if passed else fail_marker).touch()
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if passed else 2

if __name__ == "__main__":
    raise SystemExit(main())
