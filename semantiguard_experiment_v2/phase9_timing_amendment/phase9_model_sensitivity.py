#!/usr/bin/env python3
"""Confirmatory PCAP-to-BMv2 timing-sensitivity analysis for Phase 9."""
from __future__ import annotations

import argparse
import csv
import json
import math
import subprocess
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from statistics import mean
from typing import Any

CAP = 100_000
BASE_COST = 1_000


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--matrix', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--suite', default='dynamic_refill')
    parser.add_argument('--repetition', type=int, action='append', default=[])
    parser.add_argument('--max-low-near-error-pp', type=float, default=2.0)
    parser.add_argument('--max-suite-mae-pp', type=float, default=0.5)
    return parser.parse_args()


def boolean(value: Any) -> bool:
    return str(value).strip().lower() in {'true', '1', 'yes'}


def integer(value: Any) -> int:
    return int(float(value))


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline='', encoding='utf-8') as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def pcap_arrivals_us(pcap: Path) -> list[int]:
    command = [
        'tcpdump', '-tt', '-n', '-r', str(pcap),
        'ip proto 253 and src host 10.0.1.1 and dst host 10.0.2.2',
    ]
    result = subprocess.run(command, text=True, capture_output=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f'tcpdump failed for {pcap}: {result.stderr.strip()}')
    values: list[Decimal] = []
    for line in result.stdout.splitlines():
        fields = line.split()
        if not fields:
            continue
        try:
            values.append(Decimal(fields[0]))
        except Exception:
            continue
    if not values:
        return []
    base = values[0]
    scale = Decimal(1_000_000)
    return [int((value - base) * scale) for value in values]


def simulate(arrivals_us: list[int], r_value: int, refill_rate: int, semantics: str) -> dict[str, int]:
    cost = BASE_COST * (r_value + 1)
    budget = CAP
    timestamp = 0
    initialized = False
    admitted = 0
    rejected = 0
    for now in arrivals_us:
        if not initialized:
            timestamp = now
            initialized = True
        elapsed = max(now - timestamp, 0)
        available = min(CAP, budget + elapsed * refill_rate)
        if available >= cost:
            budget = available - cost
            admitted += 1
            timestamp = now
        else:
            budget = available
            rejected += 1
            if semantics == 'canonical':
                timestamp = now
    return {
        'admitted': admitted,
        'rejected': rejected,
        'final_budget': budget,
    }


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text('', encoding='utf-8')
        return
    with path.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    args = parse_args()
    matrix_rows = [row for row in read_csv(args.matrix) if row['suite'] == args.suite]
    if args.repetition:
        wanted = set(args.repetition)
        matrix_rows = [row for row in matrix_rows if int(row['repetition']) in wanted]
    expected = {row['trial_id']: row for row in matrix_rows}
    manifest = {row['trial_id']: row for row in read_csv(args.manifest)}
    missing = sorted(set(expected) - set(manifest))
    if missing:
        raise SystemExit('Manifest is missing expected trials: ' + ', '.join(missing))

    by_trial: list[dict[str, Any]] = []
    condition_values: dict[tuple[int, str], list[float]] = defaultdict(list)

    for trial_id in sorted(expected):
        design = expected[trial_id]
        row = manifest[trial_id]
        if not boolean(row.get('eligible_for_analysis')):
            raise SystemExit(f'Trial is not eligible: {trial_id}')
        trial_dir = Path(row['trial_directory'])
        arrivals = pcap_arrivals_us(trial_dir / 'pcap/s1-eth1.pcap')
        r_value = int(design['R'])
        refill_rate = int(design['r_rate'])
        regime = design['refill_regime']
        observed_admitted = integer(row['attack_salr_admitted'])
        observed_rejected = integer(row['attack_salr_dropped'])
        observed_total = observed_admitted + observed_rejected
        observed_budget = integer(row['attack_final_budget'])
        canonical = simulate(arrivals, r_value, refill_rate, 'canonical')
        historical = simulate(arrivals, r_value, refill_rate, 'implemented_phase2')
        pcap_total_exact = len(arrivals) == observed_total
        canonical_diff = canonical['admitted'] - observed_admitted
        historical_diff = historical['admitted'] - observed_admitted
        canonical_abs_error_pp = abs(canonical_diff) / observed_total * 100 if observed_total else math.nan
        historical_abs_error_pp = abs(historical_diff) / observed_total * 100 if observed_total else math.nan
        canonical_exact = canonical_diff == 0 and canonical['rejected'] == observed_rejected
        historical_exact = historical_diff == 0 and historical['rejected'] == observed_rejected
        if regime in {'zero', 'high'}:
            criterion = 'exact_count'
            criterion_pass = canonical_exact
        elif regime in {'low', 'near'}:
            criterion = f'abs_admission_error_pp<={args.max_low_near_error_pp}'
            criterion_pass = canonical_abs_error_pp <= args.max_low_near_error_pp
        else:
            criterion = 'not_applicable'
            criterion_pass = True
        budget_error = observed_budget - canonical['final_budget']
        budget_equiv_us = None if refill_rate == 0 else abs(budget_error) / refill_rate
        condition_values[(r_value, regime)].append(observed_admitted / observed_total if observed_total else math.nan)
        by_trial.append({
            'trial_id': trial_id,
            'repetition': int(design['repetition']),
            'R': r_value,
            'refill_regime': regime,
            'refill_rate': refill_rate,
            'pcap_packets': len(arrivals),
            'switch_packets': observed_total,
            'pcap_switch_packet_count_exact': pcap_total_exact,
            'observed_admitted': observed_admitted,
            'observed_rejected': observed_rejected,
            'canonical_admitted': canonical['admitted'],
            'canonical_rejected': canonical['rejected'],
            'canonical_admission_difference_packets': canonical_diff,
            'canonical_absolute_admission_error_pp': canonical_abs_error_pp,
            'canonical_exact_count_match': canonical_exact,
            'historical_admitted': historical['admitted'],
            'historical_rejected': historical['rejected'],
            'historical_admission_difference_packets': historical_diff,
            'historical_absolute_admission_error_pp': historical_abs_error_pp,
            'historical_exact_count_match': historical_exact,
            'observed_final_budget': observed_budget,
            'canonical_final_budget': canonical['final_budget'],
            'final_budget_error': budget_error,
            'budget_error_equivalent_microseconds': budget_equiv_us,
            'confirmatory_criterion': criterion,
            'confirmatory_criterion_pass': criterion_pass,
            'timing_source': 's1-eth1 Linux interface PCAP',
            'primary_outcome_source': 'BMv2 switch counters',
        })

    packet_exact_all = all(boolean(row['pcap_switch_packet_count_exact']) for row in by_trial)
    criteria_all = all(boolean(row['confirmatory_criterion_pass']) for row in by_trial)
    canonical_mae = mean(float(row['canonical_absolute_admission_error_pp']) for row in by_trial)
    historical_mae = mean(float(row['historical_absolute_admission_error_pp']) for row in by_trial)
    canonical_max = max(float(row['canonical_absolute_admission_error_pp']) for row in by_trial)
    canonical_outperforms = canonical_mae < historical_mae
    suite_mae_pass = canonical_mae <= args.max_suite_mae_pp

    condition_rows: list[dict[str, Any]] = []
    monotonic_by_r: dict[int, bool] = {}
    for (r_value, regime), values in sorted(condition_values.items()):
        condition_rows.append({
            'R': r_value,
            'refill_regime': regime,
            'trials': len(values),
            'mean_observed_admission_fraction': mean(values),
            'minimum_observed_admission_fraction': min(values),
            'maximum_observed_admission_fraction': max(values),
        })
    for r_value in sorted({key[0] for key in condition_values}):
        means = {
            regime: mean(condition_values[(r_value, regime)])
            for regime in ('zero', 'low', 'near', 'high')
            if (r_value, regime) in condition_values
        }
        monotonic_by_r[r_value] = (
            set(means) == {'zero', 'low', 'near', 'high'}
            and means['zero'] <= means['low'] <= means['near'] <= means['high']
        )
    monotonic_all = all(monotonic_by_r.values()) if monotonic_by_r else False

    passed = packet_exact_all and criteria_all and suite_mae_pass and canonical_outperforms and monotonic_all
    summary = {
        'schema_version': 1,
        'suite': args.suite,
        'repetitions': sorted({int(row['repetition']) for row in matrix_rows}),
        'trials': len(by_trial),
        'pcap_switch_packet_count_exact_all': packet_exact_all,
        'canonical_exact_count_matches': sum(boolean(row['canonical_exact_count_match']) for row in by_trial),
        'historical_exact_count_matches': sum(boolean(row['historical_exact_count_match']) for row in by_trial),
        'canonical_mean_absolute_admission_error_percentage_points': canonical_mae,
        'canonical_maximum_absolute_admission_error_percentage_points': canonical_max,
        'historical_mean_absolute_admission_error_percentage_points': historical_mae,
        'maximum_low_near_error_percentage_points': args.max_low_near_error_pp,
        'maximum_suite_mae_percentage_points': args.max_suite_mae_pp,
        'per_trial_confirmatory_criteria_all_pass': criteria_all,
        'suite_mae_pass': suite_mae_pass,
        'canonical_outperforms_historical': canonical_outperforms,
        'observed_admission_fraction_monotonic_by_R': {str(k): v for k, v in monotonic_by_r.items()},
        'observed_admission_fraction_monotonic_all': monotonic_all,
        'primary_outcome_source': 'BMv2 switch counters',
        'pcap_model_role': 'timing-sensitivity analysis, not ground-truth outcome source',
        'pass': passed,
    }

    args.output_dir.mkdir(parents=True, exist_ok=True)
    write_csv(args.output_dir / 'phase9_model_sensitivity_by_trial.csv', by_trial)
    write_csv(args.output_dir / 'phase9_model_sensitivity_by_condition.csv', condition_rows)
    (args.output_dir / 'phase9_model_sensitivity_summary.json').write_text(
        json.dumps(summary, indent=2, sort_keys=True) + '\n', encoding='utf-8'
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if passed else 2


if __name__ == '__main__':
    raise SystemExit(main())
