#!/usr/bin/env python3
"""Self-test for the Phase 6 analysis pipeline using synthetic fixtures only."""
from __future__ import annotations

import csv
import json
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = PROJECT_ROOT / "tests" / "fixtures" / "phase6_mock_trials"
OUTPUT = PROJECT_ROOT / "tests" / "phase6_validation_outputs"


def csv_rows(path: Path):
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def main() -> int:
    subprocess.run([sys.executable, str(PROJECT_ROOT / "tests" / "build_phase6_mock_trials.py")], cwd=PROJECT_ROOT, check=True)
    shutil.rmtree(OUTPUT, ignore_errors=True)
    subprocess.run([
        sys.executable,
        str(PROJECT_ROOT / "analysis" / "run_analysis.py"),
        "--trials-dir", str(FIXTURES),
        "--output-root", str(OUTPUT),
        "--skip-pcap-counts",
    ], cwd=PROJECT_ROOT, check=True)

    validation = json.loads((OUTPUT / "analysis_reports" / "trial_validation_report.json").read_text(encoding="utf-8"))
    assert validation["trials"] == 11, validation
    assert validation["eligible"] == 9, validation
    assert validation["invalid"] == 1, validation
    assert validation["incomplete"] == 1, validation
    assert validation["valid_with_warning"] == 1, validation

    model = csv_rows(OUTPUT / "tables" / "model_validation_summary.csv")
    by_name = {row["model_semantics"]: row for row in model}
    assert float(by_name["implemented_phase2"]["complete_exact_rate"]) == 1.0, by_name
    assert float(by_name["canonical"]["complete_exact_rate"]) < 1.0, by_name

    figure_index = csv_rows(OUTPUT / "figures" / "figure_index.csv")
    assert len(figure_index) == 8, figure_index
    assert sum(row["status"] == "GENERATED" for row in figure_index) >= 6, figure_index

    required = [
        OUTPUT / "processed" / "validated_trial_manifest.csv",
        OUTPUT / "processed" / "reference_model_packet_results.csv",
        OUTPUT / "tables" / "model_validation_by_trial.csv",
        OUTPUT / "tables" / "mixed_tcp_summary.csv",
        OUTPUT / "tables" / "tcp_baseline_summary.csv",
        OUTPUT / "analysis_reports" / "trial_validation_report.csv",
    ]
    assert all(path.is_file() for path in required), required
    print("Phase 6 synthetic validation: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
