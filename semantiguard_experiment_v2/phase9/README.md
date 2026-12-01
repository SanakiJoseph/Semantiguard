# SemantiGuard Phase 9

Phase 9 is an isolated pilot and production campaign built on the final Phase 8
16/16 acceptance result. The existing Phase 8 P4 programs, topology, telemetry,
trial runner, and cleanup code are not modified by this package.

## Final production design

| Suite | Conditions | Repetitions | Trials |
|---|---:|---:|---:|
| Cost sweep | 19 R values, r_rate=0 | 3 | 57 |
| Dense threshold | R=95..102, r_rate=0 | 5 | 40 |
| Benign baselines | ping/TCP/UDP × guarded/vanilla | 10 | 60 |
| Dynamic refill | R=20,50,80 × zero/low/near/high | 10 | 120 |
| Pulse recovery | R=50 × gaps 0.1/0.5/2.0 s | 5 | 15 |
| Mixed TCP+SALR | central R=50 sensitivity plus R=20/80 edges | 10 | 90 |
| **Total** |  |  | **382** |

The pilot contains 19 trials. Pilot and Phase 8 bundles are excluded from the
production analysis by directory isolation.

## Refill-rate design

At target attack rate 1000 packets/s:

`r_rate = 1000 × (R + 1) × 1000 / 1,000,000 = R + 1`

Nominal values are:

| R | zero | low (~0.5×) | near (1×) | high (2×) |
|---:|---:|---:|---:|---:|
| 20 | 0 | 10 | 21 | 42 |
| 50 | 0 | 25 | 51 | 102 |
| 80 | 0 | 40 | 81 | 162 |

The production matrix is generated only after the pilot calibration recalculates
these values from the achieved median ingress-PCAP packet rate. In guarded mixed
trials h1 receives the experimental attack r_rate while h3 remains at 250, so
legitimate traffic is not confounded by the attack-source refill regime.

## Commands

```bash
cd ~/SemantiGuard/semantiguard_experiment_v2
source .venv/bin/activate
python3 phase9/validate_phase9_design.py
python3 phase9/generate_phase9_matrix.py --stage pilot --output results/phase9/design/phase9_pilot_matrix.csv
sudo -E .venv/bin/python3 phase9/run_phase9.py --stage pilot --resume
python3 phase9/calibrate_refill.py
python3 phase9/generate_phase9_matrix.py --stage production --calibration results/phase9/calibration/refill_overrides.yaml --output results/phase9/design/phase9_production_matrix.csv
sudo -E .venv/bin/python3 phase9/run_phase9.py --stage production --resume
python3 phase9/run_phase9_analysis.py --stage production
```

Run a three-trial live checkpoint before the complete pilot:

```bash
sudo -E .venv/bin/python3 phase9/run_phase9.py --stage pilot --max-trials 3
```
