#!/usr/bin/env python3
"""Run the complete SemantiGuard Phase 6 analysis pipeline in dependency order."""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path
from typing import List, Optional, Sequence

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ANALYSIS_DIR = Path(__file__).resolve().parent


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials-dir", type=Path, default=None)
    parser.add_argument("--output-root", type=Path, default=None, help="Alternative root containing processed/tables/figures/analysis_reports.")
    parser.add_argument("--include-ineligible-model", action="store_true")
    parser.add_argument("--skip-pcap-counts", action="store_true")
    return parser.parse_args(argv)


def execute(script: str, arguments: List[str]) -> None:
    command = [sys.executable, str(ANALYSIS_DIR / script), *arguments]
    print("[Phase6] $", " ".join(command))
    subprocess.run(command, cwd=PROJECT_ROOT, check=True)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    common: List[str] = []
    if args.trials_dir:
        common.extend(["--trials-dir", str(args.trials_dir.resolve())])
    if args.skip_pcap_counts:
        common.append("--skip-pcap-counts")

    if args.output_root:
        root = args.output_root.resolve()
        processed, tables, figures, reports = [root / name for name in ("processed", "tables", "figures", "analysis_reports")]
    else:
        processed = PROJECT_ROOT / "results" / "processed"
        tables = PROJECT_ROOT / "results" / "tables"
        figures = PROJECT_ROOT / "results" / "figures"
        reports = PROJECT_ROOT / "results" / "analysis_reports"
    for path in (processed, tables, figures, reports):
        path.mkdir(parents=True, exist_ok=True)

    execute("build_trial_manifest.py", common + ["--output-dir", str(processed), "--include-incomplete"])
    validate_args = ["--processed-dir", str(processed), "--reports-dir", str(reports)]
    if args.trials_dir:
        validate_args.extend(["--trials-dir", str(args.trials_dir.resolve())])
    if args.skip_pcap_counts:
        validate_args.append("--skip-pcap-counts")
    execute("validate_results.py", validate_args)

    model_args = ["--manifest", str(processed / "validated_trial_manifest.csv"), "--output-dir", str(processed)]
    if args.include_ineligible_model:
        model_args.append("--include-ineligible")
    execute("token_bucket_reference.py", model_args)
    execute("compare_predicted_observed.py", ["--manifest", str(processed / "validated_trial_manifest.csv"), "--reference", str(processed / "reference_model_trial_results.csv"), "--tables-dir", str(tables)])
    execute("summarize_trials.py", ["--manifest", str(processed / "validated_trial_manifest.csv"), "--tables-dir", str(tables)])
    execute("analyze_baselines.py", ["--manifest", str(processed / "validated_trial_manifest.csv"), "--tables-dir", str(tables)])
    execute("analyze_mixed_traffic.py", ["--manifest", str(processed / "validated_trial_manifest.csv"), "--tables-dir", str(tables)])
    execute("generate_figures.py", ["--manifest", str(processed / "validated_trial_manifest.csv"), "--tables-dir", str(tables), "--figures-dir", str(figures)])
    print(f"[Phase6] complete output_root={processed.parent}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
