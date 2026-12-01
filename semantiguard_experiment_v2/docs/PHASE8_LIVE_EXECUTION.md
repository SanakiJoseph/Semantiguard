# Phase 8 live execution

Phase 8 is not complete merely because this package exists. It is complete only
after the 16 mandatory tests have been executed in the VMware BMv2/Mininet
environment and the generated summary reports `phase8_pass: true`.

## Run the dry plan

```bash
tests/run_phase8_tests.sh --dry-run
```

## Run all live tests

Activate the Python environment first, then preserve its `PATH` while invoking
the root-required test harness:

```bash
source .venv/bin/activate
sudo -E env PATH="$PATH"   tests/run_phase8_tests.sh   --reset-record
```

## Run one group

```bash
sudo -E env PATH="$PATH"   tests/run_phase8_tests.sh   --only boundary
```

Available groups:

```text
preflight
compile
forwarding
reset
counters
boundary
timestamp
telemetry
comparator
analysis
cleanup
```

## Live outputs

```text
results/phase8/
├── PHASE8_TEST_RECORD.csv
├── phase8_summary.json
├── PHASE8_PASS or PHASE8_NOT_PASSED
├── logs/
└── evidence/
```

`PHASE8_PASS` is created only when all 16 tests are recorded as `PASS`.

## Timestamp-accounting calibration

The packaged timing trial uses R=80, refill rate 1 and approximately 20 ms
between packets. The validator derives packet times from the ingress PCAP and
compares both the canonical and historical Phase-2 models.

The trial fails as inconclusive when both models predict the same result. This
is intentional. Adjust the interval or refill setting and rerun until the
observed result agrees with the canonical model and differs from the historical
model.

## Phase 9 gate

Do not run the final experiment matrix until:

```bash
cat results/phase8/phase8_summary.json
test -f results/phase8/PHASE8_PASS
```

both confirm acceptance.
