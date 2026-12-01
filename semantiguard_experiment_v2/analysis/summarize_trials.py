#!/usr/bin/env python3
"""Create descriptive summaries for validated repeated trials."""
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


def summarise(frame: pd.DataFrame, groups: list[str], metrics: list[str]) -> pd.DataFrame:
    available_groups = [name for name in groups if name in frame.columns]
    available_metrics = [name for name in metrics if name in frame.columns]
    if frame.empty or not available_metrics:
        return pd.DataFrame(columns=available_groups + ["metric", "n", "mean", "sd", "median", "q1", "q3", "minimum", "maximum"])
    records = []
    grouped = frame.groupby(available_groups, dropna=False) if available_groups else [((), frame)]
    for key, group in grouped:
        key_tuple = key if isinstance(key, tuple) else (key,)
        base = dict(zip(available_groups, key_tuple))
        for metric in available_metrics:
            values = pd.to_numeric(group[metric], errors="coerce").dropna()
            if values.empty:
                continue
            record = dict(base)
            record.update({
                "metric": metric,
                "n": int(values.size),
                "mean": float(values.mean()),
                "sd": float(values.std(ddof=1)) if values.size > 1 else 0.0,
                "median": float(values.median()),
                "q1": float(values.quantile(0.25)),
                "q3": float(values.quantile(0.75)),
                "minimum": float(values.min()),
                "maximum": float(values.max()),
            })
            records.append(record)
    return pd.DataFrame(records)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    config = load_yaml(args.analysis_config)
    processed = PROJECT_ROOT / nested(config, "paths", "processed_directory", default="results/processed")
    tables = args.tables_dir or PROJECT_ROOT / nested(config, "paths", "tables_directory", default="results/tables")
    manifest_path = args.manifest or processed / "validated_trial_manifest.csv"
    tables.mkdir(parents=True, exist_ok=True)
    if not manifest_path.is_file():
        print("[Phase6] summary skipped: validated manifest is missing")
        return 0
    data = pd.read_csv(manifest_path)
    data = data[data["eligible_for_analysis"].astype(str).str.lower().isin(["true", "1", "yes"])].copy()

    metrics = [
        "attack_salr_admitted", "attack_salr_dropped", "attack_final_budget",
        "attack_minimum_budget", "legitimate_dropped", "legitimate_final_budget",
        "iperf_receiver_bps", "iperf_retransmits", "iperf_jitter_ms", "iperf_loss_percent",
        "ping_loss_percent", "ping_rtt_avg_ms", "effective_polling_rate_hz",
    ]
    trial_summary = summarise(data, ["trial_group", "variant", "traffic_type", "R", "refill_rate", "salr_mode"], metrics)
    threshold_summary = summarise(data[data["trial_group"].eq("threshold")], ["R", "variant"], ["attack_salr_admitted", "attack_salr_dropped", "attack_final_budget"])
    refill_summary = summarise(data[data["trial_group"].isin(["refill_burst", "pulse", "salr"])], ["R", "refill_rate", "salr_mode"], ["attack_salr_admitted", "attack_salr_dropped", "attack_minimum_budget", "attack_final_budget"])
    pulse_summary = summarise(data[data["trial_group"].eq("pulse")], ["R", "refill_rate", "salr_mode"], ["attack_salr_admitted", "attack_salr_dropped", "attack_final_budget"])
    trial_summary.to_csv(tables / "trial_summary.csv", index=False)
    threshold_summary.to_csv(tables / "threshold_summary.csv", index=False)
    refill_summary.to_csv(tables / "refill_summary.csv", index=False)
    pulse_summary.to_csv(tables / "pulse_summary.csv", index=False)
    print(f"[Phase6] summaries trial_rows={len(trial_summary)} threshold_rows={len(threshold_summary)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
