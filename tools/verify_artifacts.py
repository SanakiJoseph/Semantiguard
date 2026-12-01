#!/usr/bin/env python3
"""Read-only package and frozen-evidence checks; no experimental execution."""
from pathlib import Path
from collections import Counter, defaultdict
import csv, hashlib, statistics, math
ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "publication" / "Evidence"

def read(name):
    with (EVIDENCE / name).open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))

def require(condition, message):
    if not condition:
        raise SystemExit("FAIL: " + message)

def significant(row):
    return bool(row["p_holm"]) and float(row["p_holm"]) < 0.05

def main():
    count = 0
    for line in (ROOT / "SHA256SUMS.txt").read_text().splitlines():
        expected, relative = line.split(maxsplit=1)
        file = ROOT / relative
        require(file.is_file() and hashlib.sha256(file.read_bytes()).hexdigest() == expected,
                "checksum mismatch: " + relative)
        count += 1
    print(f"PASS: {count} deposited file checksums")
    trials = read("phase9_trial_level_dataset_382.csv")
    require(len(trials) == len({r["trial_id"] for r in trials}) == 382, "trial count or uniqueness")
    require(Counter(r["suite"] for r in trials) == {"baselines":60,"cost_sweep":57,"threshold":40,"dynamic_refill":120,"pulse_recovery":15,"mixed":90}, "suite counts")
    require(Counter(r["validation_status_final"] for r in trials) == {"VALID":279,"VALID_WITH_WARNING":103}, "validation counts")
    frozen = read("frozen_contrast_results.csv")
    require(len(frozen) == len({r["contrast_id"] for r in frozen}) == 37, "contrast count")
    require(Counter(r["role"] for r in frozen) == {"primary":20,"secondary":17}, "contrast roles")
    require(Counter(r["role"] for r in frozen if significant(r)) == {"primary":15,"secondary":6}, "significance counts")
    sensitivity = read("population_sensitivity_contrast_results.csv")
    require(len(sensitivity) == 74 and Counter(r["status"] for r in sensitivity) == {"ESTIMATED":59,"SUPPRESSED":15}, "sensitivity counts")
    print("PASS: 382 unique trials; 37 contrasts (21 significant); 74 sensitivity rows")
    pairs = read("mixed_guarded_vanilla_comparisons_60.csv")
    require(len(pairs) == 60 and len({r["vanilla_trial_id"] for r in pairs}) == 30, "mixed reference counts")
    groups = defaultdict(list)
    for row in pairs:
        groups[int(row["R"]),row["refill_regime"].upper()].append(float(row["throughput_retention_percent"])-100)
    require(len(groups) == 6 and all(len(g) == 10 for g in groups.values()), "mixed group sizes")
    by_id = {row["contrast_id"]:row for row in frozen}
    for (cost,regime),values in sorted(groups.items()):
        key=f"MIX_R{cost:03d}_{regime}_VS_100PCT"
        estimate=statistics.median(values)
        require(math.isclose(estimate,float(by_id[key]["estimate"]),abs_tol=1e-9),key)
        print(f"PASS: {key}: median {estimate:.2f} pp")
    print("Archive consistency checks passed. No inferential or live experiment rerun was performed.")

if __name__ == "__main__":
    main()
