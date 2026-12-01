#!/usr/bin/env python3
"""Validate SemantiGuard Phase 4 telemetry CSV files.

The validator performs structural and semantic checks without requiring pandas
or jsonschema. It returns exit status 0 when no errors are found, 2 when errors
are found, and 1 for invalid invocation or unreadable inputs.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCHEMA = PROJECT_ROOT / "monitoring" / "telemetry_schema.json"
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "experiment_config.yaml"

try:
    import yaml
except ImportError as exc:  # pragma: no cover
    raise SystemExit("PyYAML is required: python3 -m pip install pyyaml") from exc


INTEGER_FIELDS = {
    "schema_version",
    "sample_id",
    "monotonic_ns",
    "register_index",
    "expected_refill_rate",
    "budget",
    "previous_budget",
    "budget_delta",
    "last_admitted_timestamp",
    "previous_last_admitted_timestamp",
    "refill_rate",
    "initialization_flag",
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
    "ipv4_packets_delta",
    "salr_packets_delta",
    "tcp_packets_delta",
    "udp_packets_delta",
    "icmp_packets_delta",
    "admitted_packets_delta",
    "dropped_packets_delta",
    "standard_admitted_packets_delta",
    "salr_admitted_packets_delta",
    "salr_dropped_packets_delta",
    "route_miss_packets_delta",
}
NUMBER_FIELDS = {
    "elapsed_seconds",
    "requested_poll_interval_seconds",
    "actual_poll_interval_seconds",
    "cli_roundtrip_seconds",
}
BOOLEAN_FIELDS = {"counter_reset_detected", "read_success"}
COUNTER_FIELDS = (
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
)


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate a Phase 4 telemetry CSV.")
    parser.add_argument("telemetry_csv", type=Path)
    parser.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--summary", type=Path, default=None)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument("--strict-warnings", action="store_true")
    return parser.parse_args(argv)


def load_json(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return value


def load_yaml(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        value = yaml.safe_load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"Expected YAML mapping in {path}")
    return value


def parse_bool(value: str) -> Optional[bool]:
    lowered = value.strip().lower()
    if lowered in {"true", "1", "yes"}:
        return True
    if lowered in {"false", "0", "no"}:
        return False
    return None


def parse_int(value: str) -> Optional[int]:
    if value == "":
        return None
    try:
        return int(value)
    except ValueError:
        return None


def parse_float(value: str) -> Optional[float]:
    if value == "":
        return None
    try:
        parsed = float(value)
    except ValueError:
        return None
    return parsed if math.isfinite(parsed) else None


def add_issue(
    issues: List[Dict[str, Any]],
    severity: str,
    code: str,
    message: str,
    row_number: Optional[int] = None,
) -> None:
    issue: Dict[str, Any] = {
        "severity": severity,
        "code": code,
        "message": message,
    }
    if row_number is not None:
        issue["row_number"] = row_number
    issues.append(issue)


def validate(
    csv_path: Path,
    schema: Mapping[str, Any],
    config: Mapping[str, Any],
    summary: Optional[Mapping[str, Any]],
) -> Dict[str, Any]:
    issues: List[Dict[str, Any]] = []
    expected_fields = [field["name"] for field in schema.get("fields", [])]
    nullable = {field["name"]: bool(field.get("nullable", True)) for field in schema.get("fields", [])}
    allowed_statuses = set(schema.get("allowed_statuses", []))
    allowed_variants = set(schema.get("allowed_variants", []))
    budget_cap = int(config["semantiguard"]["budget_cap"])

    rows: List[Dict[str, str]] = []
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        actual_fields = reader.fieldnames or []
        if actual_fields != expected_fields:
            add_issue(
                issues,
                "error",
                "HEADER_MISMATCH",
                f"Expected {len(expected_fields)} fields in the authoritative order; received {len(actual_fields)}.",
            )
        rows = list(reader)

    if not rows:
        add_issue(issues, "error", "EMPTY_DATASET", "Telemetry CSV has no data rows.")

    primary_seen: set[Tuple[str, str, str]] = set()
    groups: Dict[Tuple[str, str], List[Tuple[int, Dict[str, str]]]] = defaultdict(list)

    for row_number, row in enumerate(rows, start=2):
        for name in expected_fields:
            if name not in row:
                continue
            if not nullable.get(name, True) and row[name] == "":
                add_issue(
                    issues,
                    "error",
                    "REQUIRED_EMPTY",
                    f"Required field {name!r} is empty.",
                    row_number,
                )

        parsed_ints: Dict[str, Optional[int]] = {}
        parsed_numbers: Dict[str, Optional[float]] = {}
        for name in INTEGER_FIELDS:
            if name in row:
                parsed = parse_int(row[name])
                parsed_ints[name] = parsed
                if row[name] != "" and parsed is None:
                    add_issue(
                        issues, "error", "INVALID_INTEGER",
                        f"{name} is not an integer: {row[name]!r}", row_number
                    )
        for name in NUMBER_FIELDS:
            if name in row:
                parsed = parse_float(row[name])
                parsed_numbers[name] = parsed
                if row[name] != "" and parsed is None:
                    add_issue(
                        issues, "error", "INVALID_NUMBER",
                        f"{name} is not a finite number: {row[name]!r}", row_number
                    )
        for name in BOOLEAN_FIELDS:
            if name in row and parse_bool(row[name]) is None:
                add_issue(
                    issues, "error", "INVALID_BOOLEAN",
                    f"{name} is not a recognized boolean: {row[name]!r}", row_number
                )

        read_success_value = parse_bool(row.get("read_success", ""))
        if read_success_value is False:
            add_issue(
                issues,
                "error",
                "RUNTIME_READ_FAILURE",
                "Row is marked read_success=false and is not admissible as complete telemetry.",
                row_number,
            )

        try:
            datetime.fromisoformat(row["wallclock_timestamp_utc"])
        except Exception:
            add_issue(
                issues,
                "error",
                "INVALID_TIMESTAMP",
                f"wallclock_timestamp_utc is not ISO-8601: {row.get('wallclock_timestamp_utc')!r}",
                row_number,
            )

        key = (row.get("trial_id", ""), row.get("sample_id", ""), row.get("source_host", ""))
        if key in primary_seen:
            add_issue(issues, "error", "DUPLICATE_PRIMARY_KEY", f"Duplicate key {key}.", row_number)
        primary_seen.add(key)

        variant = row.get("variant", "")
        if variant not in allowed_variants:
            add_issue(issues, "error", "INVALID_VARIANT", f"Unknown variant {variant!r}.", row_number)
        status = row.get("sample_status", "")
        if status not in allowed_statuses:
            add_issue(issues, "error", "INVALID_STATUS", f"Unknown status {status!r}.", row_number)

        budget = parsed_ints.get("budget")
        if budget is not None and not 0 <= budget <= budget_cap:
            add_issue(
                issues, "error", "BUDGET_OUT_OF_RANGE",
                f"Budget {budget} is outside 0..{budget_cap}.", row_number
            )
        if variant == "vanilla" and row.get("budget", "") != "":
            add_issue(
                issues, "warning", "VANILLA_HAS_BUDGET",
                "Vanilla telemetry should not contain guarded budget values.", row_number
            )
        if variant == "guarded":
            for required in ("budget", "last_admitted_timestamp", "refill_rate", "initialization_flag"):
                if parse_bool(row.get("read_success", "")) is True and row.get(required, "") == "":
                    add_issue(
                        issues, "error", "GUARDED_FIELD_MISSING",
                        f"Successful guarded row is missing {required}.", row_number
                    )

        for counter in COUNTER_FIELDS:
            value = parsed_ints.get(counter)
            if value is not None and value < 0:
                add_issue(
                    issues, "error", "NEGATIVE_COUNTER",
                    f"{counter} is negative ({value}).", row_number
                )

        sample_id = parsed_ints.get("sample_id")
        if sample_id is not None:
            groups[(row.get("trial_id", ""), row.get("source_host", ""))].append((row_number, row))

    for group_key, group_rows in groups.items():
        group_rows.sort(key=lambda item: int(item[1]["sample_id"]))
        previous: Optional[Dict[str, str]] = None
        expected_sample = 0
        for row_number, row in group_rows:
            sample_id = int(row["sample_id"])
            if sample_id != expected_sample:
                add_issue(
                    issues,
                    "warning",
                    "SAMPLE_ID_GAP",
                    f"{group_key} expected sample_id {expected_sample} but found {sample_id}.",
                    row_number,
                )
                expected_sample = sample_id
            expected_sample += 1

            if previous is not None:
                previous_elapsed = float(previous["elapsed_seconds"])
                current_elapsed = float(row["elapsed_seconds"])
                if current_elapsed < previous_elapsed:
                    add_issue(
                        issues, "error", "ELAPSED_DECREASED",
                        f"Elapsed time decreased in {group_key}.", row_number
                    )
                previous_mono = int(previous["monotonic_ns"])
                current_mono = int(row["monotonic_ns"])
                if current_mono <= previous_mono:
                    add_issue(
                        issues, "error", "MONOTONIC_NOT_INCREASING",
                        f"monotonic_ns did not increase in {group_key}.", row_number
                    )

                if row["budget"] != "" and previous["budget"] != "":
                    expected_delta = int(row["budget"]) - int(previous["budget"])
                    if row["budget_delta"] == "" or int(row["budget_delta"]) != expected_delta:
                        add_issue(
                            issues, "error", "BUDGET_DELTA_MISMATCH",
                            f"Expected budget_delta {expected_delta}, found {row['budget_delta']!r}.",
                            row_number
                        )

                reset_flag = parse_bool(row["counter_reset_detected"])
                for counter in COUNTER_FIELDS:
                    if row[counter] == "" or previous[counter] == "":
                        continue
                    current = int(row[counter])
                    prior = int(previous[counter])
                    delta_name = f"{counter}_delta"
                    expected_delta = current - prior
                    if row[delta_name] == "" or int(row[delta_name]) != expected_delta:
                        add_issue(
                            issues, "error", "COUNTER_DELTA_MISMATCH",
                            f"{delta_name} should be {expected_delta}, found {row[delta_name]!r}.",
                            row_number
                        )
                    if current < prior and reset_flag is not True:
                        add_issue(
                            issues, "error", "UNFLAGGED_COUNTER_DECREASE",
                            f"{counter} decreased from {prior} to {current} without reset flag.",
                            row_number
                        )
            else:
                if row["actual_poll_interval_seconds"] != "":
                    add_issue(
                        issues, "warning", "FIRST_INTERVAL_PRESENT",
                        "The first row for a source should have an empty actual interval.", row_number
                    )
            previous = row

    if summary is not None and rows:
        trial_ids = {row["trial_id"] for row in rows}
        variants = {row["variant"] for row in rows}
        if summary.get("trial_id") not in trial_ids:
            add_issue(issues, "error", "SUMMARY_TRIAL_MISMATCH", "Summary trial_id does not match CSV.")
        if summary.get("variant") not in variants:
            add_issue(issues, "error", "SUMMARY_VARIANT_MISMATCH", "Summary variant does not match CSV.")
        if int(summary.get("source_rows_written", -1)) != len(rows):
            add_issue(
                issues, "error", "SUMMARY_ROW_COUNT_MISMATCH",
                f"Summary says {summary.get('source_rows_written')} rows; CSV contains {len(rows)}."
            )

    errors = sum(1 for item in issues if item["severity"] == "error")
    warnings = sum(1 for item in issues if item["severity"] == "warning")
    return {
        "schema_version": 1,
        "telemetry_csv": str(csv_path),
        "rows": len(rows),
        "source_groups": len(groups),
        "errors": errors,
        "warnings": warnings,
        "valid": errors == 0,
        "issues": issues,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    try:
        schema = load_json(args.schema)
        config = load_yaml(args.config)
        summary = load_json(args.summary) if args.summary else None
        report = validate(args.telemetry_csv, schema, config, summary)
        output = json.dumps(report, indent=2, sort_keys=True)
        print(output)
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(output + "\n", encoding="utf-8")
        if report["errors"] > 0:
            return 2
        if args.strict_warnings and report["warnings"] > 0:
            return 2
        return 0
    except Exception as exc:
        print(f"[ERROR] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
