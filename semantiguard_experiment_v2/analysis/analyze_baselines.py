#!/usr/bin/env python3
"""Summarize legitimate TCP, UDP, ICMP, and controlled benign trials."""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Optional, Sequence

import pandas as pd

from common import DEFAULT_ANALYSIS_CONFIG, load_yaml, nested

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=None)
    parser.add_argument("--tables-dir", type=Path, default=None)
    parser.add_argument("--analysis-config", type=Path, default=DEFAULT_ANALYSIS_CONFIG)
    return parser.parse_args(argv)


def grouped_summary(frame: pd.DataFrame, metrics: list[str]) -> pd.DataFrame:
    records = []
    if frame.empty:
        return pd.DataFrame()
    for keys, group in frame.groupby(["traffic_type", "variant"], dropna=False):
        traffic, variant = keys
        record = {
            "traffic_type": traffic,
            "variant": variant,
            "valid_trials": int(group["trial_id"].nunique()),
            "legitimate_packets": pd.to_numeric(group.get("legitimate_ipv4_packets"), errors="coerce").sum(min_count=1),
            "legitimate_admitted": pd.to_numeric(group.get("legitimate_admitted"), errors="coerce").sum(min_count=1),
            "legitimate_dropped": pd.to_numeric(group.get("legitimate_dropped"), errors="coerce").sum(min_count=1),
        }
        admitted = record["legitimate_admitted"]
        dropped = record["legitimate_dropped"]
        denominator = admitted + dropped if pd.notna(admitted) and pd.notna(dropped) else None
        record["legitimate_false_drop_rate"] = (dropped / denominator) if denominator not in (None, 0) else None
        for metric in metrics:
            if metric not in group:
                continue
            values = pd.to_numeric(group[metric], errors="coerce").dropna()
            record[f"{metric}_median"] = float(values.median()) if not values.empty else None
            record[f"{metric}_q1"] = float(values.quantile(0.25)) if not values.empty else None
            record[f"{metric}_q3"] = float(values.quantile(0.75)) if not values.empty else None
            record[f"{metric}_minimum"] = float(values.min()) if not values.empty else None
            record[f"{metric}_maximum"] = float(values.max()) if not values.empty else None
        records.append(record)
    return pd.DataFrame(records)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    cfg = load_yaml(args.analysis_config)
    processed = PROJECT_ROOT / nested(cfg, "paths", "processed_directory", default="results/processed")
    tables = args.tables_dir or PROJECT_ROOT / nested(cfg, "paths", "tables_directory", default="results/tables")
    manifest_path = args.manifest or processed / "validated_trial_manifest.csv"
    tables.mkdir(parents=True, exist_ok=True)
    if not manifest_path.is_file():
        print("[Phase6] baseline analysis skipped: manifest missing")
        return 0
    data = pd.read_csv(manifest_path)
    data = data[data["eligible_for_analysis"].astype(str).str.lower().isin(["true", "1", "yes"])].copy()

    tcp = data[data["traffic_type"].eq("tcp_iperf")]
    udp = data[data["traffic_type"].eq("udp_iperf")]
    icmp = data[data["traffic_type"].isin(["ping", "icmp"])]
    controlled = data[data["traffic_type"].isin(["icmp", "udp", "tcp_syn"])]

    grouped_summary(tcp, ["iperf_sender_bps", "iperf_receiver_bps", "iperf_retransmits", "iperf_seconds", "legitimate_minimum_budget", "legitimate_final_budget"]).to_csv(tables / "tcp_baseline_summary.csv", index=False)
    grouped_summary(udp, ["iperf_receiver_bps", "iperf_jitter_ms", "iperf_lost_packets", "iperf_loss_percent", "legitimate_minimum_budget", "legitimate_final_budget"]).to_csv(tables / "udp_baseline_summary.csv", index=False)
    grouped_summary(icmp, ["ping_loss_percent", "ping_rtt_min_ms", "ping_rtt_avg_ms", "ping_rtt_max_ms", "ping_rtt_mdev_ms", "legitimate_minimum_budget", "legitimate_final_budget"]).to_csv(tables / "icmp_baseline_summary.csv", index=False)
    grouped_summary(controlled, ["legitimate_ipv4_packets", "legitimate_admitted", "legitimate_dropped", "legitimate_final_budget"]).to_csv(tables / "benign_counter_summary.csv", index=False)
    print(f"[Phase6] baseline valid tcp={len(tcp)} udp={len(udp)} icmp={len(icmp)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
