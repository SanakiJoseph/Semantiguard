#!/usr/bin/env bash
set -Eeuo pipefail

cd "$HOME/SemantiGuard/semantiguard_experiment_v2"
source .venv/bin/activate

REPORT="$PWD/results/phase9/analysis/final_production_382/analysis_reports/trial_validation_report.json"
SUMMARY="$PWD/results/phase9/analysis/final_production_382/FINAL_PHASE9_382_SUMMARY.json"
MATRIX="$PWD/results/phase9/design/phase9_production_matrix_1350.csv"
TRIALS="$PWD/results/phase9/trials"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
FREEZE="$PWD/results/phase9/provenance/final_382_validated_${STAMP}"

printf '%s\n' '============================================================'
printf '%s\n' 'PHASE 9 FINAL PROVENANCE FREEZE AND WARNING AUDIT'
printf '%s\n' '============================================================'

if pgrep -af '[r]un_phase9.py|[r]un_trial_phase9.sh|[t]opology/topology.py|[s]imple_switch|[i]perf3|[s]alr_attack.py|[a]nalyzer.py'; then
    echo 'ERROR: an experimental process is still active.'
    exit 10
fi

for required in "$REPORT" "$SUMMARY" "$MATRIX"; do
    test -s "$required" || {
        echo "ERROR: required final artifact missing or empty: $required"
        exit 11
    }
done

python3 - "$MATRIX" "$TRIALS" "$REPORT" <<'PYVERIFY'
import csv
import json
import sys
from collections import Counter
from pathlib import Path

matrix = Path(sys.argv[1])
trials = Path(sys.argv[2])
report = Path(sys.argv[3])

with matrix.open(newline='', encoding='utf-8') as handle:
    rows = [row for row in csv.DictReader(handle) if row.get('stage') == 'production']

expected = {row['trial_id'] for row in rows}
complete = {path.parent.name for path in trials.glob('*/COMPLETE')}
failed = {path.parent.name for path in trials.glob('*/FAILED')}

data = json.loads(report.read_text(encoding='utf-8'))

assert len(rows) == 382, len(rows)
assert len(expected) == 382, len(expected)
assert complete == expected, (len(complete), len(expected - complete), len(complete - expected))
assert not (failed & expected), failed & expected
assert data.get('trials') == 382, data
assert data.get('eligible') == 382, data
assert data.get('valid') == 279, data
assert data.get('valid_with_warning') == 103, data
assert data.get('invalid') == 0, data
assert data.get('incomplete') == 0, data

suite_counts = Counter(row['suite'] for row in rows)
assert suite_counts == {
    'cost_sweep': 57,
    'threshold': 40,
    'baselines': 60,
    'dynamic_refill': 120,
    'pulse_recovery': 15,
    'mixed': 90,
}, suite_counts

print('Final production rows:', len(rows))
print('Primary COMPLETE bundles:', len(complete))
print('Eligible:', data['eligible'])
print('VALID:', data['valid'])
print('VALID_WITH_WARNING:', data['valid_with_warning'])
print('Invalid:', data['invalid'])
print('Incomplete:', data['incomplete'])
print('PHASE 9 FREEZE PREFLIGHT: PASS')
PYVERIFY

mkdir -p \
  "$FREEZE/source" \
  "$FREEZE/evidence" \
  "$FREEZE/audits" \
  "$FREEZE/manifests"

# Freeze the controlling implementation and configuration.
cp -a VERSION "$FREEZE/source/"
for directory in phase9 p4 config monitoring scripts traffic topology tests; do
    cp -a "$directory" "$FREEZE/source/"
done

# Freeze compact final evidence and campaign records.
cp -a results/phase9/design "$FREEZE/evidence/"
cp -a results/phase9/calibration "$FREEZE/evidence/" 2>/dev/null || true
cp -a results/phase9/analysis/final_production_382 "$FREEZE/evidence/"
cp -a results/phase9/campaign_logs "$FREEZE/evidence/"

# Record current host/storage/runtime state.
{
    echo "created_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "hostname=$(hostname)"
    echo "project_root=$PWD"
    echo "version=$(cat VERSION)"
    echo
    uname -a
    echo
    df -hT /
    echo
    lsblk -o NAME,PATH,SIZE,TYPE,FSTYPE,MOUNTPOINTS
} > "$FREEZE/audits/final_host_and_storage_state.txt"

pgrep -af '[r]un_phase9.py|[r]un_trial_phase9.sh|[t]opology/topology.py|[s]imple_switch|[i]perf3|[s]alr_attack.py|[a]nalyzer.py' \
  > "$FREEZE/audits/runtime_process_check.txt" || true

# Create final trial, suite, warning and validation audit files.
python3 - "$MATRIX" "$TRIALS" "$REPORT" "$FREEZE/audits" <<'PYAUDIT'
from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

matrix = Path(sys.argv[1])
trials = Path(sys.argv[2])
report = Path(sys.argv[3])
out = Path(sys.argv[4])
out.mkdir(parents=True, exist_ok=True)

with matrix.open(newline='', encoding='utf-8') as handle:
    rows = [row for row in csv.DictReader(handle) if row.get('stage') == 'production']

validation = json.loads(report.read_text(encoding='utf-8'))
details = validation.get('details', [])
by_id = {row.get('trial_id'): row for row in details}

# Complete-trial register.
with (out / 'complete_trial_register.csv').open('w', newline='', encoding='utf-8') as handle:
    fields = ['sequence', 'trial_id', 'suite', 'variant', 'R', 'refill_regime', 'r_rate', 'repetition', 'validation_status']
    writer = csv.DictWriter(handle, fieldnames=fields)
    writer.writeheader()
    for row in sorted(rows, key=lambda item: int(item['sequence'])):
        trial_id = row['trial_id']
        writer.writerow({
            'sequence': row.get('sequence'),
            'trial_id': trial_id,
            'suite': row.get('suite'),
            'variant': row.get('variant'),
            'R': row.get('R'),
            'refill_regime': row.get('refill_regime'),
            'r_rate': row.get('r_rate'),
            'repetition': row.get('repetition'),
            'validation_status': by_id.get(trial_id, {}).get('status'),
        })

# Suite counts.
suite_counts = Counter(row['suite'] for row in rows)
with (out / 'suite_counts.csv').open('w', newline='', encoding='utf-8') as handle:
    writer = csv.writer(handle)
    writer.writerow(['suite', 'planned_and_complete_trials'])
    for suite, count in sorted(suite_counts.items()):
        writer.writerow([suite, count])

# Warning audit.
def warning_text(item):
    if isinstance(item, str):
        return item
    return json.dumps(item, sort_keys=True)

def warning_code(text):
    # Prefer a stable leading code such as NAME, NAME_2, or NAME-WARNING.
    match = re.match(r'^\s*([A-Z][A-Z0-9_-]{2,})\b', text)
    if match:
        return match.group(1)
    if ':' in text:
        return text.split(':', 1)[0].strip()[:120]
    return text.strip()[:120]

code_counts = Counter()
exact_counts = Counter()
suite_warning_trials = Counter()
warning_rows = []

for row in details:
    warnings = row.get('warnings') or []
    if warnings:
        suite_warning_trials[row.get('suite') or 'unknown'] += 1
    for warning in warnings:
        text = warning_text(warning)
        code = warning_code(text)
        code_counts[code] += 1
        exact_counts[text] += 1
        warning_rows.append({
            'trial_id': row.get('trial_id'),
            'suite': row.get('suite'),
            'status': row.get('status'),
            'warning_code': code,
            'warning_text': text,
        })

with (out / 'warning_trials.csv').open('w', newline='', encoding='utf-8') as handle:
    fields = ['trial_id', 'suite', 'status', 'warning_code', 'warning_text']
    writer = csv.DictWriter(handle, fieldnames=fields)
    writer.writeheader()
    writer.writerows(warning_rows)

with (out / 'warning_code_counts.csv').open('w', newline='', encoding='utf-8') as handle:
    writer = csv.writer(handle)
    writer.writerow(['warning_code', 'occurrences'])
    for code, count in code_counts.most_common():
        writer.writerow([code, count])

with (out / 'warning_exact_text_counts.csv').open('w', newline='', encoding='utf-8') as handle:
    writer = csv.writer(handle)
    writer.writerow(['warning_text', 'occurrences'])
    for text, count in exact_counts.most_common():
        writer.writerow([text, count])

with (out / 'warning_trial_counts_by_suite.csv').open('w', newline='', encoding='utf-8') as handle:
    writer = csv.writer(handle)
    writer.writerow(['suite', 'trials_with_warning'])
    for suite, count in sorted(suite_warning_trials.items()):
        writer.writerow([suite, count])

status_counts = Counter(row.get('status') for row in details)
warning_summary = {
    'schema_version': 1,
    'created_utc': datetime.now(timezone.utc).isoformat(),
    'trial_count': validation.get('trials'),
    'eligible': validation.get('eligible'),
    'status_counts': dict(status_counts),
    'trials_with_warning': sum(1 for row in details if row.get('warnings')),
    'warning_occurrences': len(warning_rows),
    'warning_code_counts': dict(code_counts),
    'warning_trial_counts_by_suite': dict(suite_warning_trials),
    'primary_analysis_rule': 'All 382 eligible trials remain in the primary analysis; warning status is audited and used for sensitivity analysis, not automatic exclusion.',
}
(out / 'warning_audit_summary.json').write_text(
    json.dumps(warning_summary, indent=2, sort_keys=True) + '\n',
    encoding='utf-8',
)

# Full file inventory without reading file contents.
with (out / 'trial_artifact_inventory.csv').open('w', newline='', encoding='utf-8') as handle:
    writer = csv.writer(handle)
    writer.writerow(['relative_path', 'size_bytes', 'mtime_ns'])
    for path in sorted(trials.rglob('*')):
        if path.is_file():
            stat = path.stat()
            writer.writerow([str(path.relative_to(trials)), stat.st_size, stat.st_mtime_ns])

print('Warning-status trials:', status_counts.get('VALID_WITH_WARNING', 0))
print('Warning occurrences:', len(warning_rows))
print('Warning audit:', out / 'warning_audit_summary.json')
PYAUDIT

# Hash source/control artifacts and all trial evidence except the very large BMv2 traces and PCAPs.
(
  cd "$PWD"
  find VERSION phase9 p4 config monitoring scripts traffic topology tests \
    -type f -print0 \
  | LC_ALL=C sort -z \
  | xargs -0 sha256sum \
  > "$FREEZE/manifests/source_and_control_sha256.txt"
)

(
  cd "$TRIALS"
  find . -type f \
    ! -name 'switch.log' \
    ! -name '*.pcap' \
    -print0 \
  | LC_ALL=C sort -z \
  | xargs -0 sha256sum \
  > "$FREEZE/manifests/primary_small_evidence_sha256.txt"
)

# Inventory the large evidence without reading 170+ GiB again.
python3 - "$TRIALS" "$FREEZE/manifests/large_evidence_inventory.csv" <<'PYLARGE'
import csv
import sys
from pathlib import Path

root = Path(sys.argv[1])
out = Path(sys.argv[2])

rows = []
for path in root.rglob('*'):
    if not path.is_file():
        continue
    if path.name == 'switch.log' or path.suffix == '.pcap':
        stat = path.stat()
        rows.append((str(path.relative_to(root)), stat.st_size, stat.st_mtime_ns))

with out.open('w', newline='', encoding='utf-8') as handle:
    writer = csv.writer(handle)
    writer.writerow(['relative_path', 'size_bytes', 'mtime_ns'])
    writer.writerows(sorted(rows))

print('Large-evidence files inventoried:', len(rows))
print('Large-evidence bytes:', sum(row[1] for row in rows))
PYLARGE

# Record prior provenance directories without recursively copying the new freeze into itself.
find results/phase9/provenance \
  -mindepth 1 -maxdepth 1 -type d \
  ! -path "$FREEZE" \
  -printf '%f\n' \
  | LC_ALL=C sort \
  > "$FREEZE/audits/prior_provenance_directories.txt"

# Final self-manifest for the compact freeze package.
(
  cd "$FREEZE"
  find . -type f ! -name 'freeze_sha256.txt' -print0 \
  | LC_ALL=C sort -z \
  | xargs -0 sha256sum \
  > freeze_sha256.txt
  sha256sum -c freeze_sha256.txt
)

ARCHIVE="${FREEZE}.tar.gz"
tar -C "$(dirname "$FREEZE")" -czf "$ARCHIVE" "$(basename "$FREEZE")"
sha256sum "$ARCHIVE" > "${ARCHIVE}.sha256"

sync

echo
echo "Final freeze directory: $FREEZE"
echo "Compact freeze archive: $ARCHIVE"
echo "Archive checksum: ${ARCHIVE}.sha256"
echo 'PHASE 9 FINAL PROVENANCE FREEZE: PASS'
echo
echo 'Optional large-evidence hashing command (run in tmux; it reads all switch.log and PCAP files):'
echo "find '$TRIALS' -type f \\( -name switch.log -o -name '*.pcap' \\) -print0 | LC_ALL=C sort -z | xargs -0 sha256sum > '$FREEZE/manifests/large_evidence_sha256.txt'"
