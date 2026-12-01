#!/usr/bin/env python3
"""Compare legitimate TCP performance across baseline and attack conditions."""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Optional, Sequence

import pandas as pd

from common import DEFAULT_ANALYSIS_CONFIG, atomic_json, load_yaml, nested

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=None)
    parser.add_argument("--tables-dir", type=Path, default=None)
    parser.add_argument("--analysis-config", type=Path, default=DEFAULT_ANALYSIS_CONFIG)
    return parser.parse_args(argv)


def condition(row: pd.Series) -> str:
    if row.get("traffic_type") == "tcp_iperf":
        return f"baseline_{row.get('variant')}"
    if row.get("traffic_type") == "mixed":
        return f"attack_{row.get('variant')}"
    return "other"


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    cfg = load_yaml(args.analysis_config)
    processed = PROJECT_ROOT / nested(cfg, "paths", "processed_directory", default="results/processed")
    tables = args.tables_dir or PROJECT_ROOT / nested(cfg, "paths", "tables_directory", default="results/tables")
    manifest_path = args.manifest or processed / "validated_trial_manifest.csv"
    tables.mkdir(parents=True, exist_ok=True)
    if not manifest_path.is_file():
        print("[Phase6] mixed analysis skipped: manifest missing")
        return 0
    data = pd.read_csv(manifest_path)
    data = data[data["eligible_for_analysis"].astype(str).str.lower().isin(["true", "1", "yes"])].copy()
    subset = data[data["traffic_type"].isin(["tcp_iperf", "mixed"])].copy()
    if subset.empty:
        pd.DataFrame().to_csv(tables / "mixed_tcp_summary.csv", index=False)
        pd.DataFrame().to_csv(tables / "mixed_trial_packet_accounting.csv", index=False)
        return 0
    subset["condition"] = subset.apply(condition, axis=1)
    accounting_columns = [
        "trial_id", "condition", "variant", "R", "refill_rate", "repetition",
        "iperf_receiver_bps", "iperf_retransmits", "attack_salr_packets",
        "attack_salr_admitted", "attack_salr_dropped", "attack_minimum_budget",
        "attack_final_budget", "legitimate_tcp_packets", "legitimate_admitted",
        "legitimate_dropped", "legitimate_minimum_budget", "legitimate_final_budget",
        "validation_status",
    ]
    subset[[column for column in accounting_columns if column in subset.columns]].to_csv(tables / "mixed_trial_packet_accounting.csv", index=False)

    records = []
    for name, group in subset.groupby("condition", dropna=False):
        throughput = pd.to_numeric(group["iperf_receiver_bps"], errors="coerce").dropna()
        retrans = pd.to_numeric(group["iperf_retransmits"], errors="coerce").dropna()
        record = {
            "condition": name,
            "valid_trials": int(group["trial_id"].nunique()),
            "receiver_bps_median": float(throughput.median()) if not throughput.empty else None,
            "receiver_bps_q1": float(throughput.quantile(0.25)) if not throughput.empty else None,
            "receiver_bps_q3": float(throughput.quantile(0.75)) if not throughput.empty else None,
            "retransmits_median": float(retrans.median()) if not retrans.empty else None,
            "salr_admitted_total": pd.to_numeric(group["attack_salr_admitted"], errors="coerce").sum(min_count=1),
            "salr_dropped_total": pd.to_numeric(group["attack_salr_dropped"], errors="coerce").sum(min_count=1),
            "legitimate_dropped_total": pd.to_numeric(group["legitimate_dropped"], errors="coerce").sum(min_count=1),
        }
        records.append(record)
    summary = pd.DataFrame(records)
    baseline_candidates = summary[summary["condition"].str.startswith("baseline_", na=False)]
    baseline = baseline_candidates["receiver_bps_median"].dropna().median() if not baseline_candidates.empty else None
    summary["throughput_retention_percent"] = summary["receiver_bps_median"].apply(lambda value: value / baseline * 100 if baseline not in (None, 0) and pd.notna(value) else None)
    guarded = summary.loc[summary["condition"].eq("attack_guarded"), "receiver_bps_median"]
    vanilla = summary.loc[summary["condition"].eq("attack_vanilla"), "receiver_bps_median"]
    improvement = None
    if not guarded.empty and not vanilla.empty and pd.notna(guarded.iloc[0]) and pd.notna(vanilla.iloc[0]):
        improvement = float(guarded.iloc[0] - vanilla.iloc[0])
    summary["guarded_minus_vanilla_bps"] = improvement
    summary.to_csv(tables / "mixed_tcp_summary.csv", index=False)
    atomic_json(tables / "mixed_tcp_summary.json", {
        "schema_version": 1,
        "baseline_receiver_bps": None if baseline is None else float(baseline),
        "guarded_minus_vanilla_bps": improvement,
        "rows": summary.to_dict(orient="records"),
        "scope": "End-to-end VMware/Mininet/BMv2 throughput; not isolated switch pipeline latency.",
    })
    print(f"[Phase6] mixed conditions={len(summary)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
