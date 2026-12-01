# Phase 8 experiment runbook

## Scope

Phase 8 is the live integration and acceptance phase in the VMware P4
BMv2/Mininet environment. The final Phase 9 experiment matrix must not begin
until every mandatory Phase 8 test passes.

## 1. Clean start

```bash
cd ~/SemantiGuard/semantiguard_experiment_v2
source .venv/bin/activate
sudo scripts/cleanup_trial.sh --force
sudo mn -c
```

Confirm that no stale switch, topology, analyzer, tcpdump, or iperf3 process is
running.

## 2. Record the environment

```bash
sudo scripts/collect_environment.sh \
  --output results/environment/phase8_host \
  --overwrite
```

## 3. Validate configuration

```bash
python3 topology/topology.py \
  --config config/experiment_config.yaml \
  --validate-only
```

Required mapping:

```text
h1  10.0.1.1  port 1  index 257
h2  10.0.2.2  port 2  index 514
h3  10.0.3.3  port 3  index 771
```

## 4. Compile

Follow `INSTALLATION_GUIDE.md`. Do not proceed with a stale JSON after a P4
source change.

## 5. Manual forwarding probe

```bash
sudo python3 topology/topology.py \
  --config config/experiment_config.yaml \
  --json build/main_guarded.json
```

Inside Mininet:

```text
nodes
net
dump
h1 ping -c 3 10.0.2.2
h3 ping -c 3 10.0.2.2
exit
```

Then:

```bash
sudo mn -c
```

## 6. Trial-runner dry runs

```bash
scripts/run_trial.sh \
  --trial-id DRY_R099 \
  --variant guarded \
  --traffic salr \
  --complexity 99 \
  --refill-rate 0 \
  --count 1 \
  --dry-run

scripts/run_suite.sh --suite smoke --repetitions 1 --dry-run
```

## 7. Mandatory smoke suite

```bash
sudo scripts/run_suite.sh \
  --suite smoke \
  --repetitions 1 \
  --stop-on-failure
```

This covers R=99, R=100, and ICMP.

## 8. Protocol-counter probes

```bash
sudo scripts/run_trial.sh \
  --trial-id PHASE8_TCP_COUNTER \
  --variant guarded \
  --traffic tcp_syn \
  --count 10 \
  --interval 0.05

sudo scripts/run_trial.sh \
  --trial-id PHASE8_UDP_COUNTER \
  --variant guarded \
  --traffic udp \
  --count 10 \
  --interval 0.05
```

## 9. Timestamp-accounting test

Run a short repeated-rejection sequence with a nonzero refill rate selected for
the VM's timestamp scale. Use a small controlled packet count first:

```bash
sudo scripts/run_trial.sh \
  --trial-id PHASE8_TIMESTAMP_REJECTION \
  --variant guarded \
  --traffic salr \
  --complexity 100 \
  --refill-rate 50 \
  --salr-mode rate-controlled \
  --rate-pps 10 \
  --count 10
```

Do not assume `50` is the final calibrated refill value. Inspect event timing,
register state, counters, and the canonical model. The test passes only when
refill is not counted twice.

## 10. Vanilla comparison probe

```bash
sudo scripts/run_trial.sh \
  --trial-id PHASE8_VANILLA_SALR \
  --variant vanilla \
  --traffic salr \
  --complexity 100 \
  --count 10
```

## 11. Mixed integration probe

```bash
sudo scripts/run_trial.sh \
  --trial-id PHASE8_MIXED_GUARDED \
  --variant guarded \
  --traffic mixed \
  --complexity 50 \
  --refill-rate 50 \
  --salr-mode burst \
  --count 100 \
  --duration 10 \
  --attack-delay 2
```

This is an integration test, not final thesis evidence.

## 12. Analyse Phase 8 trials

```bash
python3 analysis/run_analysis.py
```

Inspect:

```text
results/processed/trial_manifest.csv
results/analysis_reports/trial_validation_report.csv
results/tables/model_validation_by_trial.csv
results/tables/model_validation_summary.csv
```

## 13. Freeze gate

Before Phase 9:

- resolve every failed or warning trial;
- rerun affected acceptance tests;
- archive the accepted Phase 8 result directory;
- record source and configuration hashes;
- create a VM snapshot;
- do not modify code during Phase 9 without restarting the acceptance cycle.
