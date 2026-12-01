#!/usr/bin/env python3
"""Compare independent token-bucket predictions with P4 counter/state evidence."""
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
    parser.add_argument("--reference", type=Path, default=None)
    parser.add_argument("--tables-dir", type=Path, default=None)
    parser.add_argument("--analysis-config", type=Path, default=DEFAULT_ANALYSIS_CONFIG)
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    config = load_yaml(args.analysis_config)
    processed = PROJECT_ROOT / nested(config, "paths", "processed_directory", default="results/processed")
    tables = args.tables_dir or PROJECT_ROOT / nested(config, "paths", "tables_directory", default="results/tables")
    manifest_path = args.manifest or processed / "validated_trial_manifest.csv"
    reference_path = args.reference or processed / "reference_model_trial_results.csv"
    tables.mkdir(parents=True, exist_ok=True)

    if not manifest_path.is_file() or not reference_path.is_file():
        pd.DataFrame().to_csv(tables / "model_validation_by_trial.csv", index=False)
        pd.DataFrame().to_csv(tables / "model_validation_summary.csv", index=False)
        print("[Phase6] model comparison skipped: required inputs are missing")
        return 0

    manifest = pd.read_csv(manifest_path)
    reference = pd.read_csv(reference_path)
    eligible = manifest[manifest["eligible_for_analysis"].astype(str).str.lower().isin(["true", "1", "yes"])].copy()
    columns = [
        "trial_id", "trial_group", "variant", "traffic_type", "R", "refill_rate", "repetition",
        "attack_salr_admitted", "attack_salr_dropped", "attack_final_budget", "validation_status",
    ]
    merged = reference.merge(eligible[columns], on="trial_id", how="inner")
    if merged.empty:
        merged.to_csv(tables / "model_validation_by_trial.csv", index=False)
        pd.DataFrame().to_csv(tables / "model_validation_summary.csv", index=False)
        print("[Phase6] model comparison has no eligible SALR trials")
        return 0

    merged["admission_error"] = merged["attack_salr_admitted"] - merged["predicted_admitted"]
    merged["rejection_error"] = merged["attack_salr_dropped"] - merged["predicted_rejected"]
    merged["final_budget_error"] = merged["attack_final_budget"] - merged["predicted_final_budget"]
    merged["admission_exact_match"] = merged["admission_error"].fillna(1).eq(0)
    merged["rejection_exact_match"] = merged["rejection_error"].fillna(1).eq(0)
    merged["budget_exact_match"] = merged["final_budget_error"].fillna(1).eq(0)
    merged["complete_exact_match"] = merged[["admission_exact_match", "rejection_exact_match", "budget_exact_match"]].all(axis=1)
    merged.to_csv(tables / "model_validation_by_trial.csv", index=False)

    summary = (
        merged.groupby("model_semantics", dropna=False)
        .agg(
            trials=("trial_id", "nunique"),
            rows=("trial_id", "size"),
            exact_trials=("complete_exact_match", "sum"),
            admission_exact_rate=("admission_exact_match", "mean"),
            rejection_exact_rate=("rejection_exact_match", "mean"),
            budget_exact_rate=("budget_exact_match", "mean"),
            mean_absolute_admission_error=("admission_error", lambda s: s.abs().mean()),
            median_absolute_admission_error=("admission_error", lambda s: s.abs().median()),
            maximum_absolute_admission_error=("admission_error", lambda s: s.abs().max()),
            mean_absolute_budget_error=("final_budget_error", lambda s: s.abs().mean()),
        )
        .reset_index()
    )
    summary["complete_exact_rate"] = summary["exact_trials"] / summary["rows"].where(summary["rows"] != 0)
    summary.to_csv(tables / "model_validation_summary.csv", index=False)
    atomic_json(tables / "model_validation_summary.json", {
        "schema_version": 1,
        "rows": summary.to_dict(orient="records"),
        "interpretation": "Canonical agreement tests the intended token-bucket model; implemented_phase2 agreement is diagnostic of the current P4 timestamp update semantics.",
    })
    print(f"[Phase6] model comparison rows={len(merged)} summary_models={len(summary)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
