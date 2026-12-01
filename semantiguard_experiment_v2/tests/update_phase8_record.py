#!/usr/bin/env python3
"""Update one row in the Phase 8 execution record."""
from __future__ import annotations
import argparse
import csv
import getpass
from datetime import datetime, timezone
from pathlib import Path

ALLOWED = {"NOT_RUN", "PASS", "FAIL", "SKIP"}

def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--record", type=Path, required=True)
    p.add_argument("--test-id", required=True)
    p.add_argument("--status", choices=sorted(ALLOWED), required=True)
    p.add_argument("--observed-result", default="")
    p.add_argument("--evidence", default="")
    p.add_argument("--corrective-action", default="")
    p.add_argument("--executed-by", default=getpass.getuser())
    return p.parse_args()

def main():
    args = parse_args()
    with args.record.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
        fieldnames = list(rows[0].keys()) if rows else []
    found = False
    for row in rows:
        if row.get("test_id") == args.test_id:
            row["status"] = args.status
            row["observed_result"] = args.observed_result
            row["required_evidence"] = args.evidence or row.get("required_evidence", "")
            row["corrective_action"] = args.corrective_action
            row["executed_by"] = args.executed_by
            row["executed_utc"] = datetime.now(timezone.utc).isoformat()
            found = True
            break
    if not found:
        raise SystemExit(f"Unknown Phase 8 test id: {args.test_id}")
    temp = args.record.with_suffix(args.record.suffix + ".tmp")
    with temp.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(args.record)
    print(f"{args.test_id}={args.status}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
