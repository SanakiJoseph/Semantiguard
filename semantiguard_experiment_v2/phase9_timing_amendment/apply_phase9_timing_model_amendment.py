#!/usr/bin/env python3
from __future__ import annotations

import csv
import hashlib
import json
import random
import re
import shutil
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path.cwd()
PACKAGE_DIR = Path(__file__).resolve().parent
MODEL_SOURCE = PACKAGE_DIR / 'phase9_model_sensitivity.py'
MODEL_DESTINATION = ROOT / 'phase9/phase9_model_sensitivity.py'
MATRIX = ROOT / 'results/phase9/design/phase9_production_matrix_1350.csv'
SUMMARY = MATRIX.with_suffix('.summary.json')
TRIAL_ROOT = ROOT / 'results/phase9/trials'
CHECKPOINT_ROOT = ROOT / 'results/phase9/model_checkpoint_dynamic_rep1'
MATRIX_V2 = ROOT / 'results/phase9/design/phase9_production_matrix_1350_v2.csv'
SUMMARY_V2 = MATRIX_V2.with_suffix('.summary.json')
PROVENANCE_ROOT = ROOT / 'results/phase9/provenance'
STAMP = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
FREEZE = PROVENANCE_ROOT / f'timing_model_amendment_{STAMP}'
EXCLUSIONS = FREEZE / 'dynamic_rep1_exclusion_registry.csv'
AMENDMENT = FREEZE / 'PHASE9_TIMING_MODEL_AMENDMENT.md'

if not MATRIX.is_file():
    raise SystemExit(f'Missing matrix: {MATRIX}')
if not MODEL_SOURCE.is_file():
    raise SystemExit(f'Missing companion analyzer: {MODEL_SOURCE}')
MODEL_DESTINATION.parent.mkdir(parents=True, exist_ok=True)
shutil.copy2(MODEL_SOURCE, MODEL_DESTINATION)

with MATRIX.open(newline='', encoding='utf-8') as handle:
    reader = csv.DictReader(handle)
    fieldnames = reader.fieldnames
    rows = list(reader)

if not fieldnames:
    raise SystemExit('Matrix has no header')

checkpoint_rows = [
    row for row in rows
    if row['suite'] == 'dynamic_refill' and int(row['repetition']) == 1
]
rep10_rows = [
    row for row in rows
    if row['suite'] == 'dynamic_refill' and int(row['repetition']) == 10
]

if len(checkpoint_rows) != 12:
    raise SystemExit(f'Expected 12 dynamic repetition-1 rows, found {len(checkpoint_rows)}')
if len(rep10_rows) != 12:
    raise SystemExit(f'Expected 12 dynamic repetition-10 templates, found {len(rep10_rows)}')

checkpoint_ids = {row['trial_id'] for row in checkpoint_rows}
if len(checkpoint_ids) != 12:
    raise SystemExit('Dynamic repetition-1 trial IDs are not unique')

missing_complete = [
    trial_id for trial_id in sorted(checkpoint_ids)
    if not (TRIAL_ROOT / trial_id / 'COMPLETE').is_file()
]
if missing_complete:
    raise SystemExit('Checkpoint trials are not all COMPLETE: ' + ', '.join(missing_complete))

FREEZE.mkdir(parents=True, exist_ok=False)
CHECKPOINT_ROOT.mkdir(parents=True, exist_ok=True)

# Preserve the pre-amendment design and current analysis evidence.
for path in [
    MATRIX,
    SUMMARY,
    ROOT / 'phase9/phase9_reference_model.py',
    ROOT / 'phase9/analysis_config_phase9.yaml',
    ROOT / 'results/phase9/analysis/production_checkpoint_dynamic_rep1/tables/dynamic_rep1_count_diagnostic.csv',
    ROOT / 'results/phase9/analysis/production_checkpoint_dynamic_rep1/tables/phase9_model_validation_by_trial.csv',
    ROOT / 'results/phase9/analysis/production_checkpoint_dynamic_rep1/tables/phase9_model_validation_summary.json',
]:
    if path.is_file():
        shutil.copy2(path, FREEZE / path.name)

# Hash every checkpoint artifact before moving it out of the confirmatory root.
artifact_lines: list[str] = []
for trial_id in sorted(checkpoint_ids):
    trial_dir = TRIAL_ROOT / trial_id
    for path in sorted(p for p in trial_dir.rglob('*') if p.is_file()):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        rel = path.relative_to(TRIAL_ROOT)
        artifact_lines.append(f'{digest}  {rel.as_posix()}')
(FREEZE / 'checkpoint_artifact_sha256.txt').write_text(
    '\n'.join(artifact_lines) + '\n', encoding='utf-8'
)

# Build a confirmatory matrix with dynamic repetitions 2..11.
dynamic_sequences = [int(row['sequence']) for row in rows if row['suite'] == 'dynamic_refill']
first_dynamic = min(dynamic_sequences)
last_dynamic = max(dynamic_sequences)

before = [row.copy() for row in rows if int(row['sequence']) < first_dynamic]
after = [row.copy() for row in rows if int(row['sequence']) > last_dynamic]
dynamic_kept = [
    row.copy() for row in rows
    if row['suite'] == 'dynamic_refill' and 2 <= int(row['repetition']) <= 10
]

rep11: list[dict[str, str]] = []
for template in rep10_rows:
    clone = template.copy()
    clone['repetition'] = '11'
    if not re.search(r'_REP10$', clone['trial_id']):
        raise SystemExit(f'Unexpected repetition-10 trial ID: {clone["trial_id"]}')
    clone['trial_id'] = re.sub(r'_REP10$', '_REP11', clone['trial_id'])
    clone['rationale'] = (
        clone['rationale']
        + '; confirmatory replacement after the preplanned timing-model checkpoint'
    )
    rep11.append(clone)

random.Random(2026080511).shuffle(rep11)
new_rows = before + dynamic_kept + rep11 + after
for sequence, row in enumerate(new_rows, start=1):
    row['sequence'] = str(sequence)

if len(new_rows) != 382:
    raise SystemExit(f'Amended matrix should contain 382 rows, found {len(new_rows)}')
if len({row['trial_id'] for row in new_rows}) != 382:
    raise SystemExit('Amended matrix trial IDs are not unique')

dynamic = [row for row in new_rows if row['suite'] == 'dynamic_refill']
repetitions = Counter(int(row['repetition']) for row in dynamic)
if set(repetitions) != set(range(2, 12)) or set(repetitions.values()) != {12}:
    raise SystemExit(f'Unexpected dynamic repetition structure: {dict(repetitions)}')
if checkpoint_ids & {row['trial_id'] for row in new_rows}:
    raise SystemExit('Checkpoint IDs remain in the amended matrix')

with MATRIX_V2.open('w', newline='', encoding='utf-8') as handle:
    writer = csv.DictWriter(handle, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(new_rows)

matrix_digest = hashlib.sha256(MATRIX_V2.read_bytes()).hexdigest()
suite_counts = Counter(row['suite'] for row in new_rows)
summary = {
    'schema_version': 2,
    'stage': 'production',
    'matrix': str(MATRIX_V2.relative_to(ROOT)),
    'matrix_sha256': matrix_digest,
    'trials': len(new_rows),
    'suite_counts': dict(suite_counts),
    'calibration_source': 'calibrated:refill_overrides_1350.yaml',
    'timing_model_amendment': {
        'checkpoint_role': 'analysis-method development; excluded from confirmatory analysis',
        'excluded_dynamic_repetition': 1,
        'confirmatory_dynamic_repetitions': list(range(2, 12)),
        'replacement_repetition': 11,
        'checkpoint_trial_count': 12,
    },
    'generated_utc': datetime.now(timezone.utc).isoformat(),
}
SUMMARY_V2.write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n', encoding='utf-8')

with EXCLUSIONS.open('w', newline='', encoding='utf-8') as handle:
    fields = ['trial_id', 'suite', 'original_repetition', 'role', 'reason', 'new_location']
    writer = csv.DictWriter(handle, fieldnames=fields)
    writer.writeheader()
    for row in sorted(checkpoint_rows, key=lambda x: x['trial_id']):
        writer.writerow({
            'trial_id': row['trial_id'],
            'suite': row['suite'],
            'original_repetition': row['repetition'],
            'role': 'timing_model_checkpoint',
            'reason': (
                'Preplanned first-repetition checkpoint used to establish a '
                'confirmatory PCAP-to-BMv2 timing sensitivity rule; excluded '
                'from primary effectiveness estimates.'
            ),
            'new_location': str((CHECKPOINT_ROOT / row['trial_id']).relative_to(ROOT)),
        })

AMENDMENT.write_text(f'''# Phase 9 Timing-Model Amendment

Generated UTC: {datetime.now(timezone.utc).isoformat()}

The preplanned first dynamic-refill repetition contained 12 complete trials.
Packet totals agreed exactly among the generator, ingress PCAP and BMv2
counters. Exact PCAP-timed canonical admission counts differed in three
near-threshold trials by 4, 9 and 62 packets out of 5,000 (0.08, 0.18 and
1.24 percentage points). Exact Decimal timestamp conversion did not remove
the differences. This identifies a Linux-interface-PCAP versus BMv2-ingress
clock-observation limitation, not packet loss or a counter-accounting error.

The 12 checkpoint trials are retained as method-development evidence but are
excluded from confirmatory effectiveness estimates. Dynamic-refill
repetitions 2 through 11 provide ten confirmatory repetitions per condition.
The primary outcome is the switch-observed admission/rejection proportion.
For confirmatory nonzero-refill model sensitivity, the frozen criteria are:

1. PCAP and switch packet totals must agree exactly.
2. Zero- and high-refill regimes must match canonical counts exactly.
3. Each low- or near-refill trial must have absolute canonical admission-rate
   error no greater than 2.0 percentage points.
4. Canonical suite mean absolute admission-rate error must not exceed 0.5
   percentage points.
5. Canonical mean absolute error must be lower than the historical Phase-2
   timestamp model.
6. Final-budget differences are reported descriptively because PCAP and BMv2
   timestamps are in different software clock domains; they are not used as
   the primary effectiveness outcome.

No P4 source, switch accounting rule, packet generator, completed Phase 8
evidence or completed trial artifact was altered.
''', encoding='utf-8')

# Move the checkpoint bundles after all provenance material is written.
for trial_id in sorted(checkpoint_ids):
    source = TRIAL_ROOT / trial_id
    destination = CHECKPOINT_ROOT / trial_id
    if destination.exists():
        raise SystemExit(f'Checkpoint destination already exists: {destination}')
    shutil.move(str(source), str(destination))

# Freeze hashes for the amendment products.
freeze_files = [p for p in sorted(FREEZE.iterdir()) if p.is_file()]
lines = []
for path in freeze_files:
    if path.name == 'amendment_sha256.txt':
        continue
    lines.append(f'{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}')
(FREEZE / 'amendment_sha256.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')

checksum_manifest = ROOT / 'phase9/checksums_phase9.sha256'
if checksum_manifest.is_file():
    entries = []
    for line in checksum_manifest.read_text(encoding='utf-8').splitlines():
        parts = line.split(maxsplit=1)
        if len(parts) == 2:
            entries.append(parts[1].strip())
    model_entry = './phase9_model_sensitivity.py'
    if model_entry not in entries:
        entries.append(model_entry)
    refreshed = []
    for entry in entries:
        path = ROOT / 'phase9' / entry.removeprefix('./')
        if path.is_file():
            refreshed.append(f'{hashlib.sha256(path.read_bytes()).hexdigest()}  {entry}')
    checksum_manifest.write_text('\n'.join(refreshed) + '\n', encoding='utf-8')

print(f'Amendment freeze: {FREEZE.relative_to(ROOT)}')
print(f'Amended matrix: {MATRIX_V2.relative_to(ROOT)}')
print(f'Checkpoint root: {CHECKPOINT_ROOT.relative_to(ROOT)}')
print('Checkpoint trials moved:', len(checkpoint_ids))
print('Confirmatory dynamic repetitions:', sorted(repetitions))
print('Amended production trials:', len(new_rows))
print('PHASE 9 TIMING-MODEL AMENDMENT: PASS')
