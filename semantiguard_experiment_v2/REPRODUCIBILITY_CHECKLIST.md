# Reproducibility checklist

## Phase 0

- [x] Original upload preserved as an immutable ZIP.
- [x] Key source files copied into a readable snapshot.
- [x] SHA-256 checksums generated.
- [x] Original files not overwritten.

## Phase 1

- [x] One authoritative YAML configuration created.
- [x] h1, h2, and h3 roles fixed.
- [x] IP addresses, MAC addresses, switch ports, and interfaces fixed.
- [x] Register indices recomputed and validated.
- [x] No index collision among the three canonical hosts.
- [x] Static routes and neighbour entries defined.
- [x] One forwarding-rule file selected.
- [x] Configuration can be validated without Mininet.
- [ ] Connectivity tested against corrected Phase 2 P4 builds.

## Required before final experiment execution

- [ ] Exact CPU model captured using `lscpu`.
- [ ] VMware guest vCPU and RAM allocation recorded.
- [ ] OS, kernel, Mininet, BMv2, P4 compiler, Python, Scapy, and iperf3 versions recorded.
- [ ] Guarded and vanilla P4 files compile.
- [ ] Forwarding tests pass for h1→h2 and h3→h2.
- [ ] Registers and counters reset before every trial.
- [ ] Every trial produces metadata, telemetry, counters, traffic logs, PCAPs, and a completion marker.

## Phase 2 P4 checks

- [ ] Confirm `p4c-bm2-ss --version` and save the output.
- [ ] Compile `p4/main_guarded.p4` to `build/main_guarded.json`.
- [ ] Compile `p4/main_vanilla.p4` to `build/main_vanilla.json`.
- [ ] Confirm both JSON files expose `MyIngress.ipv4_lpm`.
- [ ] Load the unchanged `config/forwarding_rules.txt` against each variant.
- [ ] Confirm guarded runtime registers are readable at indices 257, 514, and 771.
- [ ] Confirm the eleven counters are readable at the same indices in both variants.
- [ ] Confirm a rejected `R=100` packet leaves a full 100000-unit balance unchanged after Phase 3 provides the generator.
- [ ] Record compiler warnings or target errors rather than suppressing them.

## Phase 3 traffic checks

- [x] SALR generator reads the stable central YAML configuration.
- [x] SALR generator supports standard, burst, pulse, and rate-controlled modes.
- [x] R is validated as an unsigned 16-bit declared-complexity value.
- [x] Generator logs include script and configuration checksums.
- [x] Dry-run validation works without Scapy or Mininet.
- [x] Controlled ICMP, UDP, and TCP-SYN packet profiles are defined from h3 to h2.
- [x] Expanded R sweep and R=95..102 threshold profiles are recorded in YAML.
- [ ] Install and record the Scapy version in the VMware guest.
- [ ] Run one live packet of each protocol and confirm matching Phase 2 counter increments.
- [ ] Compare generator-submitted counts with ingress and egress PCAP counts.
- [ ] Confirm h1 traffic increments index 257 and h3 traffic increments index 771.
- [ ] Confirm no generator log is accepted as proof of packet admission without counter/PCAP evidence.

## Phase 4 telemetry checks

- [x] Analyzer reads the stable Phase 2 runtime names from a machine-readable counter map.
- [x] Guarded and vanilla variants are handled explicitly.
- [x] Multiple source indices can be observed in one long-format dataset.
- [x] Actual polling interval and CLI round-trip duration are recorded.
- [x] Every cumulative counter has a per-sample delta.
- [x] Missing fields, CLI timeouts, parser failures, and counter decreases are surfaced rather than silently discarded.
- [x] A summary JSON records polling statistics, success rate, first observed state changes, and file checksums.
- [x] A standalone validator checks the CSV and optional summary.
- [ ] Probe the installed VMware `simple_switch_CLI` output format using one guarded sample.
- [ ] Confirm all four guarded registers parse at indices 257, 514, and 771.
- [ ] Confirm all eleven counters parse on both P4 variants.
- [ ] Measure the achievable polling rate for one watched source.
- [ ] Measure the achievable polling rate for simultaneous h1/h3 observation.
- [ ] Confirm `R=99` produces an admission-counter increment and zero balance.
- [ ] Confirm `R=100` produces SALR/drop-counter increments while preserving a full available balance.
- [ ] Confirm vanilla rows leave guarded register columns empty and still expose the same packet counters.
- [ ] Validate every final telemetry CSV before Phase 6 analysis.



## Phase 5 trial-automation checklist

- [ ] Run `bash -n scripts/*.sh`.
- [ ] Run `scripts/run_trial.sh ... --dry-run` for every traffic class.
- [ ] Confirm `p4c-bm2-ss`, `simple_switch`, `simple_switch_CLI`, `mn`, `mnexec`, `tcpdump`, `iperf3`, Scapy, and PyYAML are installed.
- [ ] Confirm the exact CPU model from `results/.../environment/lscpu.txt`.
- [ ] Confirm all eleven counter-reset commands are accepted.
- [ ] Confirm guarded register read-back equals `b_curr=B_MAX`, `t_last=0`, configured `r_rate`, and `initialized=0`.
- [ ] Confirm h1, h2, and h3 namespace PIDs are resolved.
- [ ] Confirm all three PCAP files are non-empty.
- [ ] Confirm the analyzer achieved a usable polling cadence and contains no read failures.
- [ ] Confirm the telemetry validator passed.
- [ ] Confirm every accepted trial has a `COMPLETE` marker and no `FAILED` marker.
- [ ] Recalibrate burst refill values before the final Phase 9 suite.


## Phase 6 analysis checklist

- [ ] Install `analysis/requirements.txt` in the same environment used for analysis.
- [ ] Run `python3 tests/test_phase6_analysis.py` and confirm `PASS`.
- [ ] Confirm raw trial directories remain unchanged after analysis.
- [ ] Review every `INVALID`, `INCOMPLETE`, and `VALID_WITH_WARNING` row before publication.
- [ ] Verify the BMv2 timestamp tick conversion in `analysis/analysis_config.yaml`.
- [ ] Install `tshark` when PCAP flow-count reconciliation is required.
- [ ] Compare canonical and `implemented_phase2` predictions for every nonzero-refill rejection trial.
- [ ] Correct and retest P4 rejection timestamp semantics before Phase 9 refill experiments.
- [ ] Confirm all manuscript and thesis values originate from generated tables, not manual transcription.
- [ ] Exclude `tests/fixtures/phase6_mock_trials/` and `tests/phase6_validation_outputs/` from empirical reporting.


## Phase 7

- [x] VMware setup guide added.
- [x] Installation and package-verification guide added.
- [x] Dependency-ordered Phase 8 runbook added.
- [x] Formal Phase 8 acceptance-test plan added.
- [x] Blank Phase 8 execution record added.
- [x] Expected-output and interpretation guides added.
- [x] Troubleshooting guide added.
- [x] Guarded accounting timestamp advances after every processed packet.
- [x] Runtime table, action, register, and counter names preserved.
- [ ] Guarded and vanilla programs compiled in the VMware environment.
- [ ] Repeated-rejection timestamp correction validated live.
- [ ] All Phase 8 tests recorded as passed.

## Phase 8

- [x] Executable integration-test harness added.
- [x] Tests mapped to PH8-001 through PH8-016.
- [x] Live record remains NOT_RUN at package generation.
- [x] Timestamp test compares canonical and historical models using ingress PCAP timing.
- [x] Phase 9 authorization marker is generated only after all tests pass.
- [ ] Execute Phase 8 in the VMware P4/BMv2/Mininet environment.
- [ ] Resolve every failed or inconclusive test.
- [ ] Confirm `results/phase8/PHASE8_PASS`.
