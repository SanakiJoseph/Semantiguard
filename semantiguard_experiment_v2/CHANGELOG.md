# 2.1.0-phase9-ready — 2026-08-05

- Added isolated Phase 9 pilot and production campaign implementation.
- Added 19-trial pilot and 382-trial recommended production matrix.
- Added target-specific refill calibration at R=20, 50, and 80.
- Added complete guarded/vanilla ping, TCP, and UDP baselines.
- Added alternating paired order and deterministic randomized condition order.
- Added PCAP-timed canonical/historical reference modelling.
- Added Phase 9 paired effects and bootstrap publication tables.
- Preserved the validated Phase 8 P4, topology, telemetry, and trial-runner code.

# Changelog

## 2.0.0-phase8 — Executable BMv2/Mininet integration gate

### Added

- Phase 8 preflight, compilation, forwarding, register-reset, protocol-counter,
  SALR-boundary, timestamp-accounting, telemetry/PCAP, comparator/mixed,
  analysis, and cleanup tests.
- `tests/run_phase8_tests.sh` as the dependency-ordered integration runner.
- Live test-record updater and Phase 8 summary/acceptance marker generator.
- PCAP-timed canonical-versus-Phase-2 timestamp-accounting validator.
- `docs/PHASE8_LIVE_EXECUTION.md`.
- `tests/phase8_config.yaml` and `tests/checksums_phase8.sha256`.

### Preserved

- Phase 7 guarded timestamp correction.
- All inherited P4, topology, traffic, telemetry, automation, and analysis
  executable files remain byte-identical.

### Status

- Static packaging validation is complete.
- Live VMware/BMv2/Mininet acceptance tests remain `NOT_RUN`.
- Phase 9 is blocked until all 16 tests pass.


## 2.0.0-phase7 — Reproducibility documentation and accounting correction

### Added

- `docs/README.md`: ordered documentation index.
- `docs/VMWARE_SETUP.md`: exact host/guest/toolchain recording requirements.
- `docs/INSTALLATION_GUIDE.md`: dependency, checksum, static validation, and compilation instructions.
- `docs/EXPERIMENT_RUNBOOK.md`: dependency-ordered Phase 8 implementation procedure.
- `docs/PHASE8_TEST_PLAN.md`: mandatory acceptance tests and evidence requirements.
- `docs/PHASE8_TEST_RECORD.csv`: blank live execution record.
- `docs/TROUBLESHOOTING.md`, `RESULT_INTERPRETATION.md`, and `EXPECTED_OUTPUTS.md`.
- `docs/PRE_PHASE8_CORRECTION.md`: explanation and acceptance test for the timestamp correction.

### Corrected

- `p4/main_guarded.p4` now advances `t_last` after every processed packet,
  including rejection. This prevents elapsed refill credit from being reused
  after the refilled balance has already been stored.
- The runtime object name remains unchanged for Phase 1–6 compatibility.

### Preserved

- The vanilla P4 program, topology, forwarding rules, traffic generators,
  telemetry schema, automation scripts, and Phase 6 analysis code remain
  unchanged.
- The canonical Phase 6 model remains the intended current implementation
  model. The `implemented_phase2` model remains historical diagnostic support.

### Deployment boundary

- Phase 7 does not claim live BMv2 success.
- Phase 8 performs compilation, Mininet/BMv2 integration, acceptance testing,
  and environment-specific corrections.
- Phase 9 executes the final experiment matrix only after Phase 8 passes.


## 2.0.0-phase6 — Independent analysis and reproducible result generation

### Added

- `analysis/common.py`: evidence parsers, state/counter extraction, `iperf3`/ping parsing, optional `tshark` packet counts, and descriptive utilities.
- `analysis/build_trial_manifest.py`: one authoritative row per Phase 5 trial bundle.
- `analysis/validate_results.py`: `VALID`, `VALID_WITH_WARNING`, `INVALID`, and `INCOMPLETE` classification with explicit issues.
- `analysis/token_bucket_reference.py`: packet-level canonical and Phase-2-diagnostic reference models.
- `analysis/compare_predicted_observed.py`: P4 counter/register agreement tables.
- `analysis/summarize_trials.py`: repeated-trial descriptive summaries.
- `analysis/analyze_baselines.py`: TCP, UDP, ICMP, and benign-counter summaries.
- `analysis/analyze_mixed_traffic.py`: baseline, vanilla-under-attack, and guarded-under-attack comparison.
- `analysis/generate_figures.py`: PNG/PDF figures from validated processed data only.
- `analysis/run_analysis.py`: dependency-ordered master pipeline.
- `analysis/analysis_config.yaml`, `analysis/result_schema.json`, and `analysis/requirements.txt`.
- Synthetic fixtures and a Phase 6 self-test under `tests/`.

### Preserved

- Phase 1 topology and source-index mapping.
- Phase 2 P4 table/action/runtime object names.
- Phase 3 traffic-generation interfaces.
- Phase 4 telemetry schema.
- Phase 5 trial-runner interfaces and raw trial layout.

### Diagnostic finding

The current Phase 2 guarded P4 preserves `t_last` on rejection while writing the refilled balance. Repeated rejections with nonzero refill can therefore diverge from the canonical token-bucket update. Phase 6 reports both canonical and implementation-diagnostic predictions so the issue is visible before Phase 9.


## 2.0.0-phase5 — Reproducible trial automation

### Added

- `scripts/common.sh`: shared configuration, compilation, BMv2 CLI, namespace, PID, and hashing functions.
- `scripts/run_trial.sh`: complete single-trial lifecycle for SALR, controlled benign, ping, TCP/UDP iperf3, and mixed TCP+SALR experiments.
- `scripts/run_suite.sh`: smoke, cost-sweep, threshold, baseline, burst, mixed, and combined suite orchestration.
- `scripts/reset_switch_state.sh`: eleven-counter reset and guarded register initialization/read-back verification at all three configured source indices.
- `scripts/export_switch_state.sh`: raw and parsed initial/final forwarding, register, and counter evidence.
- `scripts/collect_environment.sh`: exact hardware, guest OS, virtualisation, compiler, BMv2, Mininet, Python, iperf3, tcpdump, and source-hash metadata.
- `scripts/cleanup_trial.sh`: PID-scoped cleanup plus Mininet cleanup.
- Per-interface PCAP collection on `s1-eth1`, `s1-eth2`, and `s1-eth3`.
- Trial plan, metadata, artifact manifest, checksums, completion markers, and telemetry validation.

### Preserved

- Phase 1 topology, addresses, ports, and source-index mapping.
- Phase 2 P4 programs, table/action names, registers, and eleven counters.
- Phase 3 traffic-generator interfaces and profiles.
- Phase 4 telemetry schemas, runtime map, and interpretation boundaries.

### Scientific interpretation

- PCAPs and counters provide packet evidence but do not measure ASIC ALU occupancy.
- iperf3 and ping report end-to-end virtual-network performance, not pure switch processing latency.
- Polling timestamps remain external observation bounds.
- Burst refill values must be calibrated from the actual VMware/BMv2 run before final experiments.


## 2.0.0-phase4 — Counter-aware telemetry

### Added

- `monitoring/analyzer.py`: guarded/vanilla-aware BMv2 telemetry collector with batched runtime reads.
- `monitoring/counter_map.json`: authoritative register and counter runtime map.
- `monitoring/telemetry_schema.json`: 50-column long-format CSV schema.
- `monitoring/validate_telemetry.py`: structural and semantic telemetry validator.
- Measured actual polling intervals and CLI round-trip times.
- Multi-source monitoring for mixed SALR and legitimate-traffic trials.
- Per-source summary statistics, first observed budget decrease/refill/drop times, and cumulative counter deltas.
- Error logging for timeouts, missing runtime fields, parser failures, and CLI error indicators.

### Changed

- `config/experiment_config.yaml` now includes additive monitoring paths and defaults while retaining every Phase 1–3 key.
- The project status, data dictionary, limitations, and reproducibility checklist now distinguish external polling observation from packet-internal enforcement latency.
- `VERSION` advanced to `2.0.0-phase4`.

### Scientific interpretation

- A drop-counter increment establishes that rejection occurred before the counter read; it does not reveal exact per-packet enforcement latency.
- A budget increase is described as post-gap refill observed on packet arrival, consistent with lazy refill.
- Counter values are cumulative within a switch process and must be reset before each trial by Phase 5 automation.

All notable changes to the SemantiGuard experiment package are recorded here.

## 2.0.0-phase3 — 2026-08-01

### Phase 3 — Reproducible traffic generation

- Added `traffic/salr_attack.py`, derived conceptually from the preserved Phase III generator but rewritten around named arguments, central YAML configuration, structured validation and machine-readable logs.
- Retained a compatibility adapter for the original positional standard, burst and pulse command forms; named arguments are authoritative for v2 automation.
- Added standard, burst, pulse and rate-controlled SALR modes without changing the Phase 1 host/address interface or the Phase 2 protocol-253 header format.
- Added strict validation for the unsigned 16-bit declared-complexity field, counts, timing parameters, host identities, addresses, MAC addresses, payload length and output collisions.
- Added deterministic JSON execution logs and JSON Lines event logs with script/configuration checksums, wall-clock and monotonic timing, requested/submitted packet counts and explicit interpretation boundaries.
- Added `traffic/legitimate_traffic.py` for controlled ICMP, UDP and raw TCP-SYN forwarding/counter checks from h3 to h2. It is explicitly not used as a TCP throughput benchmark.
- Added `traffic/traffic_profiles.yaml` covering the expanded R sweep, threshold-focused tests, dynamic burst and pulse profiles, controlled benign checks, and the iperf3/ping profiles reserved for Phase 5 automation.
- Updated `config/experiment_config.yaml` additively with traffic paths and logging rules; all Phase 1 topology keys and Phase 2 P4 runtime-object names remain stable.
- Updated the experiment matrix to show that traffic definitions are ready while telemetry and automation remain pending.

### Validation status

- Both Python generators pass syntax compilation and `--help` execution without Scapy installed.
- Dry-run validation passes for representative SALR standard, burst, pulse and rate-controlled profiles and for ICMP, UDP and TCP-SYN controlled benign profiles.
- Profile/configuration cross-checks pass, including the R=99/R=100 boundary and h1/h3 source-role separation.
- Live packet transmission remains a VMware/Mininet integration task because the construction environment does not contain Scapy or Mininet interfaces.

## 2.0.0-phase2 — 2026-08-01

### Phase 2 — Corrected P4 implementation

- Added `p4/main_guarded.p4`, derived from the preserved original P4 program.
- Corrected rejection semantics so an over-budget packet preserves the available capped balance rather than forcing the register to zero.
- Corrected the boundary interpretation: `R=99` is the maximum value potentially admissible from a full bucket; `R=100` is the minimum value always rejected.
- Retained the Phase 1 runtime interface (`MyIngress.ipv4_lpm` and `MyIngress.check_reflex_budget`) so the existing forwarding rule file remains valid.
- Added per-source-index counters for IPv4, SALR, TCP, UDP, ICMP, admissions, drops, standard admissions, SALR admissions, SALR rejections and route misses.
- Added IPv4 checksum verification while retaining checksum recomputation and the existing fixed IPv4/SALR parser structure.
- Documented the actual guarded state transaction as four register reads and three writes and enclosed it in an `@atomic` block for target validation.
- Added `p4/main_vanilla.p4`, which retains the parser, forwarding table/action interface, checksum handling and counters but omits token-bucket enforcement.
- Added Phase 2 runtime-object documentation to `DATA_DICTIONARY.md`, compiler and register checks to `REPRODUCIBILITY_CHECKLIST.md`, and implementation boundaries to `LIMITATIONS.md`.
- Updated `config/experiment_config.yaml` additively; no Phase 1 configuration key was removed or renamed.

### Validation status

- Static interface, constant, brace-balance and configuration checks pass in the construction environment.
- The Phase 1 topology validator continues to pass.
- `p4c-bm2-ss` is not installed in the construction environment; guarded and vanilla compilation remains a required VMware validation step.

## 2.0.0-phase1 — 2026-08-01

### Phase 0 — Original project preservation

- Preserved the uploaded project as `original_backup/semantiguard_project_original.zip`.
- Added a source snapshot of the files that Phase 1 depends on.
- Added SHA-256 checksums and a preservation manifest.
- No original file was overwritten.

### Phase 1 — Topology and configuration standardisation

- Replaced conflicting two-host address plans with one authoritative three-host topology:
  - `h1` — SALR source — `10.0.1.1/24` — switch port 1 — register index 257.
  - `h2` — destination/server — `10.0.2.2/24` — switch port 2 — register index 514.
  - `h3` — legitimate source — `10.0.3.3/24` — switch port 3 — register index 771.
- Added `config/experiment_config.yaml` as the single source of topology constants.
- Added `config/host_map.csv` for machine-readable host, port, MAC, and index mapping.
- Replaced inconsistent forwarding command files with `config/forwarding_rules.txt`, which is compatible with the current `MyIngress.ipv4_lpm` / `MyIngress.check_reflex_budget` implementation.
- Added a self-contained `topology/topology.py` runner with configuration validation, static routes, static neighbour entries, fixed switch ports, optional CLI-rule loading, and non-interactive mode.
- Added checks that recompute `srcAddr & 1023`, reject incorrect or colliding configured indices, and detect duplicate IP, MAC, and switch-port assignments.
- Added a planned experiment matrix consistent with the revised declared-cost paradigm and the corrected `R=99` / `R=100` boundary.

### Scientific scope fixed for v2

- The current system is treated as a P4 data-plane mechanism for budgeting a packet-declared processing-cost class.
- Phase 1 does not claim direct measurement of ALU cycles, true pipeline residency, ASIC line-rate performance, or live implementation of external comparator systems.

### Deferred to later phases

- P4 budget and counter corrections: Phase 2.
- Traffic generation: Phase 3.
- Telemetry and counter collection: Phase 4.
- Trial automation: Phase 5.
- Analysis and figures: Phase 6.
- Full documentation: Phase 7.
- Integration and final data collection: Phases 8–9.
