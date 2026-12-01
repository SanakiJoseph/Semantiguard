# SemantiGuard Experiment v2

**Current implementation status:** Phase 8 passed all 16 mandatory tests in a clean AWS EC2 regression. Phase 9 is implemented under `phase9/` with isolated pilot and production directories, calibrated refill-rate selection, paired/randomized execution, PCAP-timed reference modelling, and publication-oriented statistics.

SemantiGuard v2 is a reproducible BMv2/Mininet experiment for **per-source-index token-bucket enforcement over a packet-declared processing-cost class**. The implementation must not be described as direct measurement of ALU cycles, actual packet residency, genuine recirculation, or ASIC line-rate performance.

## Stable topology and runtime interface

| Host | Role | IPv4 address | Switch port | Register index |
|---|---|---:|---:|---:|
| h1 | SALR source | 10.0.1.1/24 | 1 | 257 |
| h2 | target/server | 10.0.2.2/24 | 2 | 514 |
| h3 | legitimate source | 10.0.3.3/24 | 3 | 771 |

The Phase 1 topology and Phase 2 P4 interface remain unchanged:

```text
MyIngress.ipv4_lpm
MyIngress.check_reflex_budget
```

## Completed phases

### Phase 0 — Preservation

The original project, readable source snapshot, and SHA-256 checksums are retained under `original_backup/`.

### Phase 1 — Topology and configuration

`config/experiment_config.yaml` is the authoritative source for hosts, addresses, ports, source indices, budget constants, file paths, and runtime-object names.

### Phase 2 — P4 implementations

- `p4/main_guarded.p4` implements corrected rejection semantics, the R=99/R=100 boundary, per-source counters, checksum verification, and an `@atomic` token-bucket state transaction.
- `p4/main_vanilla.p4` is a forwarding-only comparator with the same parser, table/action interface, checksum handling, and counters.

### Phase 3 — Traffic generation

- `traffic/salr_attack.py` generates protocol-253 packets whose 16-bit `recirc_count` field is the declared complexity value R.
- `traffic/legitimate_traffic.py` generates controlled ICMP, UDP, and TCP-SYN profiles for forwarding, counter, and false-drop checks.
- `traffic/traffic_profiles.yaml` defines the expanded cost sweep, threshold checks, burst/pulse profiles, benign controls, and Phase 5 performance profiles.

Generator completion means packets were submitted by userspace. It does **not** prove switch ingress, admission, egress delivery, actual processing cost, or mitigation latency. Phase 4 now collects P4 register/counter observations; PCAP reconciliation remains required in Phase 5.


### Phase 4 — Counter-aware telemetry

- `monitoring/analyzer.py` polls the guarded registers and the eleven Phase 2 counters through one batched `simple_switch_CLI` transaction per sampling cycle.
- `monitoring/counter_map.json` is the authoritative mapping between logical telemetry fields and P4 runtime object names.
- `monitoring/telemetry_schema.json` defines the 50-column long-format CSV.
- `monitoring/validate_telemetry.py` checks schema conformance, timestamps, budget bounds, cumulative-counter behaviour, deltas, duplicate keys, and optional summary consistency.

A drop-counter increment is an externally observed enforcement outcome. Its observation time is bounded by the achieved polling cadence and must not be reported as packet-internal enforcement latency. A positive budget delta is labelled `POST_GAP_REFILL_OBSERVED` because lazy refill is applied when a later packet arrives.

## Validate Phase 4 without BMv2

```bash
python3 monitoring/analyzer.py \
  --trial-id DRY_TELEMETRY_GUARDED \
  --variant guarded \
  --source-host h1 \
  --source-host h3 \
  --duration 5 \
  --dry-run
```

The dry run validates the configuration, watched indices, runtime-object map, command count, paths, and timing parameters without invoking `simple_switch_CLI`.

## Live guarded telemetry

Run this in the VMware guest while BMv2 is active:

```bash
python3 monitoring/analyzer.py \
  --trial-id THRESHOLD_R099_REP1 \
  --variant guarded \
  --source-host h1 \
  --expected-refill-rate 0 \
  --interval 0.05 \
  --duration 15 \
  --overwrite
```

For a mixed trial, monitor both source indices:

```bash
python3 monitoring/analyzer.py \
  --trial-id MIX_TCP_SALR_GUARDED_REP1 \
  --variant guarded \
  --source-host h1 \
  --source-host h3 \
  --interval 0.05 \
  --duration 30 \
  --overwrite
```

For the vanilla comparator, the same counters are read but guarded register columns remain empty:

```bash
python3 monitoring/analyzer.py \
  --trial-id MIX_TCP_SALR_VANILLA_REP1 \
  --variant vanilla \
  --source-host h1 \
  --source-host h3 \
  --interval 0.05 \
  --duration 30 \
  --overwrite
```

Each trial writes:

```text
results/telemetry/<trial-id>/telemetry.csv
results/telemetry/<trial-id>/telemetry_summary.json
results/telemetry/<trial-id>/telemetry_cli_errors.log   # only when reads fail
```

Validate a completed dataset:

```bash
python3 monitoring/validate_telemetry.py \
  results/telemetry/THRESHOLD_R099_REP1/telemetry.csv \
  --summary results/telemetry/THRESHOLD_R099_REP1/telemetry_summary.json \
  --report results/telemetry/THRESHOLD_R099_REP1/validation_report.json
```

The collector returns exit status `2` when any source row could not be read completely. This prevents silent acceptance of incomplete telemetry.

## Prerequisites for live traffic

Inside the VMware guest:

```bash
python3 -m pip install pyyaml scapy
```

Run the generator inside the correct Mininet host namespace, for example from the Mininet CLI:

```text
mininet> h1 python3 traffic/salr_attack.py ...
mininet> h3 python3 traffic/legitimate_traffic.py ...
```

The scripts require root privileges for live Layer-2 transmission. Their `--dry-run` mode does not require Scapy or a live Mininet interface.

## Validate Phase 3 without sending packets

```bash
python3 traffic/salr_attack.py   --trial-id DRY_COST_R099   --complexity 99   --mode standard   --count 1   --interval 0   --dry-run   --overwrite

python3 traffic/salr_attack.py   --trial-id DRY_PULSE_R020   --complexity 20   --mode pulse   --count 100   --burst-size 20   --gap-seconds 0.5   --dry-run   --overwrite

python3 traffic/legitimate_traffic.py   --trial-id DRY_ICMP_CONTROL   --protocol icmp   --count 10   --dry-run   --overwrite
```

Default dry-run logs are written under `results/traffic_logs/<trial-id>/`.

## Live SALR examples

Single-packet threshold checks:

```text
mininet> h1 python3 traffic/salr_attack.py --trial-id THRESHOLD_R099_REP1 --complexity 99 --mode standard --count 1 --interval 0 --overwrite
mininet> h1 python3 traffic/salr_attack.py --trial-id THRESHOLD_R100_REP1 --complexity 100 --mode standard --count 1 --interval 0 --overwrite
```

Burst and pulse traffic:

```text
mininet> h1 python3 traffic/salr_attack.py --trial-id BURST_R020_REP1 --complexity 20 --mode burst --count 500 --overwrite
mininet> h1 python3 traffic/salr_attack.py --trial-id PULSE_R050_REP1 --complexity 50 --mode pulse --count 500 --burst-size 50 --gap-seconds 0.5 --overwrite
```

Rate-controlled traffic:

```text
mininet> h1 python3 traffic/salr_attack.py --trial-id RATE_R030_REP1 --complexity 30 --mode rate-controlled --rate-pps 100 --count 500 --overwrite
```

The original positional syntax remains accepted for transition purposes:

```text
mininet> h1 python3 traffic/salr_attack.py 20 500 burst
```

## Controlled benign-profile examples

```text
mininet> h3 python3 traffic/legitimate_traffic.py --trial-id ICMP_COUNTER_REP1 --protocol icmp --count 100 --interval 0.01 --overwrite
mininet> h3 python3 traffic/legitimate_traffic.py --trial-id UDP_COUNTER_REP1 --protocol udp --count 100 --interval 0.01 --overwrite
mininet> h3 python3 traffic/legitimate_traffic.py --trial-id TCP_SYN_COUNTER_REP1 --protocol tcp --count 100 --interval 0.01 --overwrite
```

The TCP profile sends raw SYN probes. Use iperf3 in Phase 5 for connected TCP throughput and retransmission measurements.

## Boundary interpretation

```text
Declared cost = 1000 × (R + 1)
```

- R=99 costs 100000 and may be admitted from a full bucket, leaving zero.
- R=100 costs 101000 and is always rejected, preserving the full available balance.

## Output files

`salr_attack.py` writes:

- `salr_generator.json`: configuration, checksums, timing, submitted counts, and status.
- `salr_events.jsonl`: burst/gap or transmission-completion events.

`legitimate_traffic.py` writes:

- `legitimate_generator.json`: controlled benign-profile configuration and submission summary.

See `DATA_DICTIONARY.md` for field definitions and `LIMITATIONS.md` before interpreting any result.

## Phase 5 — Reproducible trial automation

Phase 5 adds a one-command trial lifecycle:

1. clean stale Mininet/BMv2 processes;
2. collect exact environment metadata;
3. compile the selected P4 variant;
4. start the three-host topology and load forwarding rules;
5. reset all eleven counters and, for guarded mode, all four registers at h1/h2/h3 indices;
6. verify the initialized state;
7. start per-interface PCAP collection and counter-aware telemetry;
8. run SALR, controlled benign, ping, TCP iperf3, UDP iperf3, or mixed TCP+SALR traffic;
9. export final tables, registers, and counters;
10. validate telemetry, generate hashes, mark the trial complete, and clean the topology.

Dry-run example:

```bash
scripts/run_trial.sh \
  --trial-id DRY_THRESHOLD_R099 \
  --variant guarded \
  --traffic salr \
  --complexity 99 \
  --refill-rate 0 \
  --count 1 \
  --dry-run
```

Live threshold example:

```bash
sudo scripts/run_trial.sh \
  --trial-id THRESHOLD_R099_REP1 \
  --variant guarded \
  --traffic salr \
  --complexity 99 \
  --refill-rate 0 \
  --count 1
```

Mixed legitimate TCP and SALR comparison:

```bash
sudo scripts/run_trial.sh \
  --trial-id MIX_TCP_SALR_GUARDED_REP1 \
  --variant guarded \
  --traffic mixed \
  --complexity 50 \
  --refill-rate 50 \
  --salr-mode burst \
  --count 500 \
  --duration 20 \
  --attack-delay 5
```

Run a predefined suite:

```bash
scripts/run_suite.sh --suite threshold --repetitions 5 --dry-run
sudo scripts/run_suite.sh --suite smoke --repetitions 1
```

The `burst` suite accepts target-calibrated refill values. Its defaults are placeholders and must not be treated as universal BMv2 thresholds.

Each successful trial is stored under `results/trials/<trial-id>/` with environment metadata, trial plan, telemetry, traffic logs, switch-state exports, PCAPs, validation reports, checksums, and a `COMPLETE` marker.


## Phase 7 — Reproducibility documentation and pre-Phase 8 gate

Phase 7 adds the `docs/` deployment package and corrects the guarded accounting
timestamp so it advances after every processed packet. The runtime name
`MyIngress.t_last` remains unchanged; its corrected meaning is the last
accounted packet timestamp.

Start with:

```text
docs/README.md
docs/PRE_PHASE8_CORRECTION.md
docs/EXPERIMENT_RUNBOOK.md
docs/PHASE8_TEST_PLAN.md
```

The main live implementation occurs in Phase 8. Phase 9 must not begin until all
mandatory Phase 8 tests are recorded as passed in
`docs/PHASE8_TEST_RECORD.csv`.

## Pending phases

- Phase 6: reference-model analysis, tables, and figures.
- Phase 7: final reproducibility documentation.
- Phase 8: integration tests.
- Phase 9: final experiment execution.


## Phase 6 — Independent analysis, validation, tables, and figures

Phase 6 treats every Phase 5 trial directory as immutable evidence. It builds a trial manifest, rejects incomplete or internally inconsistent runs, executes an implementation-independent token-bucket model, compares predictions with P4 counters and final register state, summarizes repeated trials, parses `iperf3` and ping outputs, and creates figures only from validated trials.

Install the analysis dependencies inside the VMware guest:

```bash
python3 -m pip install -r analysis/requirements.txt
```

Run the complete pipeline after trial data exist under `results/trials/`:

```bash
python3 analysis/run_analysis.py
```

Run the same pipeline against another trial directory:

```bash
python3 analysis/run_analysis.py \
  --trials-dir /path/to/trials \
  --output-root /path/to/analysis_output
```

The master runner executes, in order:

```text
build_trial_manifest.py
validate_results.py
token_bucket_reference.py
compare_predicted_observed.py
summarize_trials.py
analyze_baselines.py
analyze_mixed_traffic.py
generate_figures.py
```

Generated real-data outputs will be written under:

```text
results/processed/
results/tables/
results/figures/
results/analysis_reports/
```

### Phase 6 validation fixtures

Synthetic bundles under `tests/fixtures/phase6_mock_trials/` verify the pipeline. They include valid R=99 and R=100 trials, guarded and vanilla TCP/mixed trials, UDP and ICMP controls, an invalid telemetry trial, an incomplete trial, and a refill diagnostic. They are labelled synthetic and must never be reported as experimental evidence.

Run the self-test:

```bash
python3 tests/test_phase6_analysis.py
```

### Canonical and implementation-diagnostic models

The primary reference is the canonical token bucket, in which the accounting timestamp is advanced after every processed packet. Phase 6 also includes an `implemented_phase2` diagnostic because the current guarded P4 stores the refilled balance after rejection while preserving the prior admitted timestamp. Under repeated rejections with nonzero refill, that combination can count some elapsed refill more than once. Single-packet cost and threshold trials are unaffected, but refill/burst trials must compare both models and the P4 logic should be corrected before final Phase 9 execution.

### Interpretation boundaries

- Declared cost is not measured ALU occupancy or physical packet residency.
- `iperf3` and ping are end-to-end virtual-network measurements.
- Telemetry is externally polled state and cannot establish packet-internal enforcement latency.
- Generator counts, P4 counters, receiver evidence, and packet captures must be reconciled.
- Only `VALID` and `VALID_WITH_WARNING` real trials are eligible for summaries; warnings remain visible in all reports.

## Remaining phases

- Phase 7: finalize README, data dictionary, reproducibility instructions, and research-facing documentation after live command verification.
- Phase 8: run compilation, forwarding, reset, boundary, protocol-counter, and result-validation integration tests in VMware.
- Phase 9: execute the approved repeated experiment matrix and regenerate the final tables and figures from real data.


## Phase 8 — Executable integration and acceptance tests

Phase 8 adds executable tests for compilation, forwarding, register reset,
protocol counters, R=99/R=100 boundaries, corrected timestamp accounting,
telemetry, PCAPs, vanilla comparison, mixed traffic, analysis integration, and
cleanup.

Dry-run the complete plan:

```bash
tests/run_phase8_tests.sh --dry-run
```

Execute in the VMware P4 environment:

```bash
source .venv/bin/activate
sudo -E env PATH="$PATH"   tests/run_phase8_tests.sh   --reset-record
```

See `docs/PHASE8_LIVE_EXECUTION.md`. The package does not pre-mark live tests as
passed. Phase 9 is authorized only when `results/phase8/PHASE8_PASS` exists.


## Phase 9

See `phase9/README.md`, `docs/PHASE9_EXPERIMENTAL_PROTOCOL.md`, and `docs/PHASE9_EC2_EXECUTION_GUIDE.md`.
