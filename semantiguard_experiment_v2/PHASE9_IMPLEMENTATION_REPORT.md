# SemantiGuard Phase 9 Implementation Report

## Status

Phase 9 has been implemented as version `2.1.0-phase9-ready`. It preserves the
Phase 8 validated P4, topology, telemetry, cleanup, and core trial code while
adding an isolated Phase 9 runner, pilot calibration, production matrix,
Phase 9-specific per-source refill control, validation, PCAP-timed reference
modelling, and publication-oriented statistics.

## Matrix

The pilot has 19 trials. The recommended production campaign has 382 trials:
57 broad cost-sweep trials, 40 dense threshold trials, 60 benign paired
baselines, 120 dynamic-refill trials, 15 pulse-recovery trials, and 90 mixed
TCP+SALR trials.

## R values

Broad sweep: `0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 98, 99, 100, 101, 120, 150, 200, 255`.

Dense threshold: every integer from `95` to `102`.

Dynamic and mixed characterization: `R=20, 50, 80`.

## r_rate design

At a nominal 1,000 packets/s, the equilibrium `r_rate` equals `R+1` because
`cost=1000(R+1)` and the BMv2 timestamp scale is 1,000,000 ticks/s.

| R | zero | low | near | high |
|---:|---:|---:|---:|---:|
| 20 | 0 | 10 | 21 | 42 |
| 50 | 0 | 25 | 51 | 102 |
| 80 | 0 | 40 | 81 | 162 |

These are previews only. The live pilot uses ingress PCAP timing to calculate
approved target-specific values before production. Guarded mixed trials assign
the experimental rate to h1 and retain `r_rate=250` at h3 to avoid starving
legitimate traffic merely because the attack-source regime is zero or low.

## Validation completed during package construction

- All original Phase 5, Phase 6, Phase 8, and monitoring checksum manifests were verified.
- Every Phase 9 Python file passed `py_compile`.
- Every Phase 9 shell script passed `bash -n`.
- The static Phase 9 design validator passed.
- Pilot matrix count: 19, with no duplicate identifiers.
- Production matrix count: 382, with no duplicate identifiers.
- Guarded and vanilla controls exist for ping, TCP, and UDP.
- Pilot and production output roots are separate from Phase 8.
- Refill calibration and matrix override logic were exercised with synthetic calibration inputs.
- The Phase 9 runner was exercised through dry-run commands.

## Required next step

Do not start all 382 trials immediately. Upload and extract this package on the
same EC2 instance, run the design validator, execute the 19-trial pilot, approve
the refill calibration, regenerate the production matrix, then run production
suite by suite.
