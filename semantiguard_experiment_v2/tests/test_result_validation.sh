#!/usr/bin/env bash
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/phase8_common.sh"
DRY_RUN=0
[[ "${1:-}" == "--dry-run" ]] && DRY_RUN=1
phase8_init

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "Would run the Phase 6 analysis pipeline over Phase 8 trials and verify required reports/tables."
  exit 0
fi

OUTPUT="${PROJECT_ROOT}/results/phase8_analysis"
rm -rf "$OUTPUT"
python3 "${PROJECT_ROOT}/analysis/run_analysis.py" \
  --trials-dir "${PROJECT_ROOT}/results/trials" \
  --output-root "$OUTPUT"

python3 "${SCRIPT_DIR}/phase8_assert.py" analysis --output-root "$OUTPUT"

python3 - "$OUTPUT/analysis_reports/trial_validation_report.csv" <<'PY'
import csv, sys
rows = list(csv.DictReader(open(sys.argv[1], encoding="utf-8")))
phase8 = [r for r in rows if r.get("trial_id", "").startswith("PHASE8_")]
if not phase8:
    raise SystemExit("No Phase 8 trials were found in the validation report.")
invalid = [r for r in phase8 if r.get("validation_status") in {"INVALID", "INCOMPLETE"}]
if invalid:
    raise SystemExit("Invalid Phase 8 trials: " + ", ".join(r["trial_id"] for r in invalid))
print(f"eligible_phase8_trials={len(phase8)}")
PY

phase8_pass PH8-015 \
  "Phase 6 analysis processed the Phase 8 trial bundles without invalid or incomplete accepted trials." \
  "results/phase8_analysis"
