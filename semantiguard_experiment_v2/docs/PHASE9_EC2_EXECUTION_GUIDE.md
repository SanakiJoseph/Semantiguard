# Phase 9 EC2 Execution Guide

## 1. Install the Phase 9 package

Back up the Phase 8 directory, copy the new ZIP to EC2, and extract it into a
new directory. Do not overwrite the only Phase 8 archive.

## 2. Activate and validate

```bash
cd ~/SemantiGuard/semantiguard_experiment_v2
source .venv/bin/activate
python3 -m pip install -r analysis/requirements.txt pyyaml scapy
sudo apt-get update
sudo apt-get install -y tshark tcpdump iperf3
python3 phase9/validate_phase9_design.py
```

## 3. Generate and inspect the pilot

```bash
python3 phase9/generate_phase9_matrix.py \
  --stage pilot \
  --output results/phase9/design/phase9_pilot_matrix.csv
column -s, -t results/phase9/design/phase9_pilot_matrix.csv | less -S
```

## 4. Execute pilot checkpoints

```bash
sudo -E .venv/bin/python3 phase9/run_phase9.py \
  --stage pilot --max-trials 3
sudo -E .venv/bin/python3 phase9/run_phase9.py \
  --stage pilot --resume
```

## 5. Calibrate refill

```bash
python3 phase9/calibrate_refill.py
cat results/phase9/calibration/refill_overrides.md
```

The output must say `approved: true`. Calibration prefers ingress PCAP timing and uses the generator rate only as a fallback. A non-approved calibration means the
achieved rate was unstable or too far from 1000 packets/s; do not start
production.

## 6. Generate production matrix

```bash
python3 phase9/generate_phase9_matrix.py \
  --stage production \
  --calibration results/phase9/calibration/refill_overrides.yaml \
  --output results/phase9/design/phase9_production_matrix.csv
```

## 7. Production checkpoints

```bash
sudo -E .venv/bin/python3 phase9/run_phase9.py \
  --stage production --suite cost_sweep --max-trials 3
sudo -E .venv/bin/python3 phase9/run_phase9.py \
  --stage production --suite cost_sweep --resume
```

Then run threshold, baselines, dynamic_refill, pulse_recovery, and mixed. This
suite-by-suite approach permits validation and disk checks between stages.

## 8. Analysis

```bash
python3 phase9/run_phase9_analysis.py --stage production
```

Primary publication tables are under
`results/phase9/analysis/production/tables/`.

## Operational recommendations

Maintain at least 20 GiB free before production; 30 GiB or more is preferred.
Do not use `--overwrite`. Use `--resume`; failed bundles are archived. Keep the
EC2 instance type, AMI, kernel, BMv2, P4C, Python, and package versions fixed.
Do not edit code after pilot approval without rerunning Phase 8.
