#!/usr/bin/env python3
"""Generate publication-ready figures only from validated Phase 6 outputs."""
from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

import matplotlib.pyplot as plt
import pandas as pd
from pandas.errors import EmptyDataError

from common import DEFAULT_ANALYSIS_CONFIG, load_yaml, nested, write_csv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
INDEX_FIELDS = ["figure_id", "title", "status", "source", "png", "pdf", "note"]


def safe_read_csv(path: Path) -> pd.DataFrame:
    if not path.is_file():
        return pd.DataFrame()
    try:
        return pd.read_csv(path)
    except EmptyDataError:
        return pd.DataFrame()


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=None)
    parser.add_argument("--tables-dir", type=Path, default=None)
    parser.add_argument("--figures-dir", type=Path, default=None)
    parser.add_argument("--analysis-config", type=Path, default=DEFAULT_ANALYSIS_CONFIG)
    return parser.parse_args(argv)


def save_figure(fig: plt.Figure, base: Path, dpi: int, formats: Sequence[str]) -> Dict[str, str]:
    base.parent.mkdir(parents=True, exist_ok=True)
    paths: Dict[str, str] = {}
    for fmt in formats:
        path = base.with_suffix(f".{fmt}")
        fig.savefig(path, dpi=dpi, bbox_inches="tight")
        paths[fmt] = str(path)
    plt.close(fig)
    return paths


def record(index: List[Dict[str, str]], figure_id: str, title: str, status: str, source: str, paths: Optional[Dict[str, str]] = None, note: str = "") -> None:
    paths = paths or {}
    index.append({
        "figure_id": figure_id,
        "title": title,
        "status": status,
        "source": source,
        "png": paths.get("png", ""),
        "pdf": paths.get("pdf", ""),
        "note": note,
    })


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    cfg = load_yaml(args.analysis_config)
    processed = PROJECT_ROOT / nested(cfg, "paths", "processed_directory", default="results/processed")
    tables = args.tables_dir or PROJECT_ROOT / nested(cfg, "paths", "tables_directory", default="results/tables")
    figures = args.figures_dir or PROJECT_ROOT / nested(cfg, "paths", "figures_directory", default="results/figures")
    manifest_path = args.manifest or processed / "validated_trial_manifest.csv"
    dpi = int(nested(cfg, "figures", "dpi", default=300))
    formats = [str(item) for item in nested(cfg, "figures", "formats", default=["png", "pdf"])]
    figures.mkdir(parents=True, exist_ok=True)
    index: List[Dict[str, str]] = []

    manifest = safe_read_csv(manifest_path)
    if not manifest.empty and "eligible_for_analysis" in manifest:
        manifest = manifest[manifest["eligible_for_analysis"].astype(str).str.lower().isin(["true", "1", "yes"])].copy()

    # A. Cost function.
    if not manifest.empty and manifest["R"].notna().any():
        values = manifest[manifest["traffic_type"].isin(["salr", "mixed"])][["R", "declared_cost"]].dropna().drop_duplicates().sort_values("R")
        fig, ax = plt.subplots(figsize=(7.2, 4.6))
        ax.plot(values["R"], values["declared_cost"], marker="o")
        ax.axhline(100000, linestyle="--")
        ax.set_xlabel("Declared complexity R")
        ax.set_ylabel("Declared cost units")
        ax.set_title("Declared cost function and full-bucket boundary")
        ax.grid(True, alpha=0.3)
        paths = save_figure(fig, figures / "figure_A_declared_cost", dpi, formats)
        record(index, "A", "Declared cost function", "GENERATED", str(manifest_path), paths)
    else:
        record(index, "A", "Declared cost function", "SKIPPED", str(manifest_path), note="No validated R values.")

    # B. Expected versus observed final balance for single-packet cost/threshold trials.
    single = manifest[
        manifest["trial_group"].isin(["cost_sweep", "threshold", "smoke"])
        & manifest["R"].notna()
        & manifest["attack_final_budget"].notna()
        & (pd.to_numeric(manifest["packet_count_submitted"], errors="coerce") == 1)
    ].copy() if not manifest.empty else pd.DataFrame()
    if not single.empty:
        single["expected_final_budget"] = (100000 - pd.to_numeric(single["declared_cost"], errors="coerce")).clip(lower=0)
        single.loc[pd.to_numeric(single["declared_cost"], errors="coerce") > 100000, "expected_final_budget"] = 100000
        grouped = single.groupby("R", as_index=False).agg(observed=("attack_final_budget", "median"), expected=("expected_final_budget", "median"))
        fig, ax = plt.subplots(figsize=(7.2, 4.6))
        ax.plot(grouped["R"], grouped["expected"], marker="o", label="Expected")
        ax.plot(grouped["R"], grouped["observed"], marker="x", label="Observed")
        ax.set_xlabel("Declared complexity R")
        ax.set_ylabel("Final budget units")
        ax.set_title("Expected and observed final budget")
        ax.legend()
        ax.grid(True, alpha=0.3)
        paths = save_figure(fig, figures / "figure_B_final_budget", dpi, formats)
        record(index, "B", "Expected versus observed final budget", "GENERATED", str(manifest_path), paths)
    else:
        record(index, "B", "Expected versus observed final budget", "SKIPPED", str(manifest_path), note="No validated single-packet trials.")

    # C. Threshold decisions.
    threshold = single[pd.to_numeric(single["R"], errors="coerce").between(95, 102)] if not single.empty else pd.DataFrame()
    if not threshold.empty:
        grouped = threshold.groupby("R", as_index=False).agg(admitted=("attack_salr_admitted", "median"), dropped=("attack_salr_dropped", "median"))
        fig, ax = plt.subplots(figsize=(7.2, 4.6))
        ax.plot(grouped["R"], grouped["admitted"], marker="o", label="Admitted")
        ax.plot(grouped["R"], grouped["dropped"], marker="x", label="Rejected")
        ax.set_xlabel("Declared complexity R")
        ax.set_ylabel("Median packet count")
        ax.set_title("Admission transition around R=99/100")
        ax.legend()
        ax.grid(True, alpha=0.3)
        paths = save_figure(fig, figures / "figure_C_threshold_decision", dpi, formats)
        record(index, "C", "Threshold admission decision", "GENERATED", str(manifest_path), paths)
    else:
        record(index, "C", "Threshold admission decision", "SKIPPED", str(manifest_path), note="No validated threshold trials.")

    # D. Predicted versus observed admissions.
    model_path = tables / "model_validation_by_trial.csv"
    model = safe_read_csv(model_path)
    if not model.empty:
        fig, ax = plt.subplots(figsize=(6.3, 5.0))
        for semantics, group in model.groupby("model_semantics"):
            ax.scatter(group["predicted_admitted"], group["attack_salr_admitted"], label=semantics)
        maximum = max(pd.to_numeric(model["predicted_admitted"], errors="coerce").max(), pd.to_numeric(model["attack_salr_admitted"], errors="coerce").max())
        ax.plot([0, maximum], [0, maximum], linestyle="--")
        ax.set_xlabel("Predicted admitted packets")
        ax.set_ylabel("Observed admitted packets")
        ax.set_title("Reference-model and P4 admission counts")
        ax.legend()
        ax.grid(True, alpha=0.3)
        paths = save_figure(fig, figures / "figure_D_predicted_observed", dpi, formats)
        record(index, "D", "Predicted versus observed admissions", "GENERATED", str(model_path), paths)
    else:
        record(index, "D", "Predicted versus observed admissions", "SKIPPED", str(model_path), note="No model-comparison rows.")

    # E. Refill trajectories from telemetry CSVs.
    trajectory_trials = manifest[manifest["trial_group"].isin(["refill_burst", "pulse", "salr"]) & manifest["trial_directory"].notna()].head(6) if not manifest.empty else pd.DataFrame()
    trajectories = []
    for _, row in trajectory_trials.iterrows():
        telemetry_path = Path(str(row["trial_directory"])) / "telemetry.csv"
        if telemetry_path.is_file():
            data = pd.read_csv(telemetry_path)
            data = data[(data["source_host"] == "h1") & data["budget"].notna()]
            if not data.empty:
                data = data[["elapsed_seconds", "budget"]].copy()
                data["label"] = f"R={row['R']}, r={row['refill_rate']}"
                trajectories.append(data)
    if trajectories:
        fig, ax = plt.subplots(figsize=(7.4, 4.8))
        for data in trajectories:
            ax.plot(data["elapsed_seconds"], data["budget"], label=data["label"].iloc[0])
        ax.set_xlabel("External observation time (s)")
        ax.set_ylabel("Observed budget")
        ax.set_title("Externally observed budget trajectories")
        ax.legend()
        ax.grid(True, alpha=0.3)
        paths = save_figure(fig, figures / "figure_E_refill_trajectories", dpi, formats)
        record(index, "E", "Refill-rate budget trajectories", "GENERATED", "validated trial telemetry", paths, note="External polling, not packet-internal timing.")
    else:
        record(index, "E", "Refill-rate budget trajectories", "SKIPPED", "validated trial telemetry", note="No eligible trajectory telemetry.")

    # F. Pulse/post-gap refill uses the same evidence but pulse trials only.
    pulse_trials = manifest[manifest["trial_group"].eq("pulse") & manifest["trial_directory"].notna()].head(4) if not manifest.empty else pd.DataFrame()
    pulse_data = []
    for _, row in pulse_trials.iterrows():
        telemetry_path = Path(str(row["trial_directory"])) / "telemetry.csv"
        if telemetry_path.is_file():
            data = pd.read_csv(telemetry_path)
            data = data[(data["source_host"] == "h1") & data["budget"].notna()]
            if not data.empty:
                data = data[["elapsed_seconds", "budget", "sample_status"]].copy()
                data["label"] = f"R={row['R']}, r={row['refill_rate']}"
                pulse_data.append(data)
    if pulse_data:
        fig, ax = plt.subplots(figsize=(7.4, 4.8))
        for data in pulse_data:
            ax.step(data["elapsed_seconds"], data["budget"], where="post", label=data["label"].iloc[0])
        ax.set_xlabel("External observation time (s)")
        ax.set_ylabel("Observed budget")
        ax.set_title("Pulse and post-gap budget observations")
        ax.legend()
        ax.grid(True, alpha=0.3)
        paths = save_figure(fig, figures / "figure_F_pulse_refill", dpi, formats)
        record(index, "F", "Pulse and post-gap refill", "GENERATED", "validated pulse telemetry", paths, note="A rise is observed when a later packet triggers lazy refill.")
    else:
        record(index, "F", "Pulse and post-gap refill", "SKIPPED", "validated pulse telemetry", note="No eligible pulse trials.")

    # G. Mixed TCP throughput.
    mixed_path = tables / "mixed_tcp_summary.csv"
    mixed = safe_read_csv(mixed_path)
    if not mixed.empty and mixed["receiver_bps_median"].notna().any():
        plot = mixed.dropna(subset=["receiver_bps_median"]).copy()
        fig, ax = plt.subplots(figsize=(7.2, 4.6))
        ax.bar(plot["condition"], plot["receiver_bps_median"] / 1e6)
        ax.set_xlabel("Condition")
        ax.set_ylabel("Median receiver throughput (Mbit/s)")
        ax.set_title("Legitimate TCP performance")
        ax.tick_params(axis="x", rotation=20)
        ax.grid(True, axis="y", alpha=0.3)
        paths = save_figure(fig, figures / "figure_G_tcp_performance", dpi, formats)
        record(index, "G", "Legitimate TCP performance", "GENERATED", str(mixed_path), paths, note="End-to-end virtual-network throughput.")
    else:
        record(index, "G", "Legitimate TCP performance", "SKIPPED", str(mixed_path), note="No validated baseline/mixed throughput results.")

    # H. UDP/ICMP impact, whichever is available.
    udp_path = tables / "udp_baseline_summary.csv"
    icmp_path = tables / "icmp_baseline_summary.csv"
    udp = safe_read_csv(udp_path)
    icmp = safe_read_csv(icmp_path)
    if not udp.empty and "iperf_loss_percent_median" in udp and udp["iperf_loss_percent_median"].notna().any():
        plot = udp.dropna(subset=["iperf_loss_percent_median"])
        fig, ax = plt.subplots(figsize=(6.8, 4.5))
        ax.bar(plot["variant"], plot["iperf_loss_percent_median"])
        ax.set_xlabel("Variant")
        ax.set_ylabel("Median UDP loss (%)")
        ax.set_title("UDP baseline loss")
        ax.grid(True, axis="y", alpha=0.3)
        paths = save_figure(fig, figures / "figure_H_udp_loss", dpi, formats)
        record(index, "H", "UDP baseline loss", "GENERATED", str(udp_path), paths)
    elif not icmp.empty and "ping_rtt_avg_ms_median" in icmp and icmp["ping_rtt_avg_ms_median"].notna().any():
        plot = icmp.dropna(subset=["ping_rtt_avg_ms_median"])
        fig, ax = plt.subplots(figsize=(6.8, 4.5))
        ax.bar(plot["variant"], plot["ping_rtt_avg_ms_median"])
        ax.set_xlabel("Variant")
        ax.set_ylabel("Median mean RTT (ms)")
        ax.set_title("ICMP baseline RTT")
        ax.grid(True, axis="y", alpha=0.3)
        paths = save_figure(fig, figures / "figure_H_icmp_rtt", dpi, formats)
        record(index, "H", "ICMP baseline RTT", "GENERATED", str(icmp_path), paths)
    else:
        record(index, "H", "UDP or ICMP baseline impact", "SKIPPED", f"{udp_path}; {icmp_path}", note="No validated UDP/ICMP metric available.")

    write_csv(figures / "figure_index.csv", index, INDEX_FIELDS)
    print(f"[Phase6] figures generated={sum(item['status']=='GENERATED' for item in index)} skipped={sum(item['status']=='SKIPPED' for item in index)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
