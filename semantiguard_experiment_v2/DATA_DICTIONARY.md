# Data dictionary — Phase 1

This document will expand as telemetry and analysis are implemented.

## `config/host_map.csv`

| Field | Meaning |
|---|---|
| `host` | Mininet host name. |
| `role` | Experimental role assigned to the host. |
| `ip` | IPv4 address without prefix. |
| `prefix_length` | Host interface IPv4 prefix length. |
| `mac` | Fixed host-interface MAC address. |
| `switch` | Connected BMv2 switch. |
| `switch_port` | Fixed BMv2 port number. |
| `host_interface` | Host-side Mininet interface name. |
| `switch_interface` | Switch-side interface name. |
| `register_index` | Expected current-prototype source index. |
| `index_expression` | Expression used to derive the index. |
| `notes` | Human-readable experimental context. |

## `config/experiment_config.yaml`

- `project.paradigm`: the scientific scope used throughout v2.
- `switch.register_size`: size of the current per-source-index arrays.
- `network.experiment_supernet`: on-link route installed in each host namespace.
- `hosts.*.register_index`: asserted against the derived lower-bit index.
- `semantiguard.maximum_potentially_admissible_r`: largest declared R whose single-packet cost equals or falls below a full bucket.
- `semantiguard.minimum_always_rejected_r`: smallest declared R whose single-packet cost exceeds a full bucket.

## Phase 2 P4 runtime objects

All counters are indexed using the same per-source expression `ipv4.srcAddr & 1023`.

| Runtime object | Variant | Meaning |
|---|---|---|
| `MyIngress.b_curr` | Guarded | Current token balance for a source index |
| `MyIngress.t_last` | Guarded | Timestamp of the last admitted packet for a source index |
| `MyIngress.r_rate` | Guarded | Configured refill units per BMv2 timestamp unit |
| `MyIngress.initialized` | Guarded | First-packet initialization flag |
| `MyIngress.ipv4_packets` | Both | Routed-path IPv4 packets observed at ingress |
| `MyIngress.salr_packets` | Both | Protocol-253 packets observed |
| `MyIngress.tcp_packets` | Both | Protocol-6 packets observed |
| `MyIngress.udp_packets` | Both | Protocol-17 packets observed |
| `MyIngress.icmp_packets` | Both | Protocol-1 packets observed |
| `MyIngress.admitted_packets` | Both | Packets assigned a valid forwarding action and not rejected |
| `MyIngress.dropped_packets` | Both | Guard rejection or route-miss drops |
| `MyIngress.standard_admitted_packets` | Both | Admitted non-SALR IPv4 packets |
| `MyIngress.salr_admitted_packets` | Both | Admitted SALR packets |
| `MyIngress.salr_dropped_packets` | Both | SALR packets rejected by the guarded budget |
| `MyIngress.route_miss_packets` | Both | IPv4 packets with no forwarding-table match |

Counter values are packet counts, not byte counts. Phase 4 will define the CSV telemetry schema used to poll these objects.

## Phase 3 SALR generator log — `salr_generator.json`

| Field | Meaning |
|---|---|
| `schema_version` | Version of the JSON log schema. |
| `generator_version` | Software phase that produced the log. |
| `scientific_scope` | Explicit declaration that R is a packet-declared cost class. |
| `trial_id` | Unique identifier supplied by the researcher. |
| `status` | `DRY_RUN_VALIDATED`, `RUNNING`, `COMPLETE`, `INTERRUPTED`, or `FAILED`. |
| `configuration` | Resolved source/destination, mode, R, count, timing, payload, and declared cost. |
| `provenance.script_sha256` | SHA-256 of the exact generator source. |
| `provenance.experiment_config_sha256` | SHA-256 of the central YAML configuration. |
| `timing.*` | UTC and monotonic timestamps for the generator process. |
| `results.packets_requested` | Packets requested by the command. |
| `results.packets_submitted` | Packets whose Scapy send call completed; not independently verified ingress. |
| `results.generator_elapsed_seconds` | Userspace send-operation duration. |
| `results.generator_submission_rate_pps` | Submitted count divided by generator duration. |
| `results.estimated_mean_submission_interval_us` | Generator duration divided by submitted count; not a switch timestamp measurement. |
| `error` | Failure or interruption description. |

## Phase 3 SALR event log — `salr_events.jsonl`

Each line is an independent JSON object. Pulse mode records `burst_complete` and `configured_gap_start` events. Other modes record a `transmission_complete` event. These events describe generator activity only.

## Phase 3 controlled benign-profile log — `legitimate_generator.json`

The schema mirrors the principal SALR log but records ICMP, UDP, or TCP-SYN profile parameters. TCP-SYN mode is a raw packet/counter check and must not be interpreted as connected TCP performance.

## `traffic/traffic_profiles.yaml`

- `salr_profiles.cost_sweep`: one-packet R values used to verify declared-cost linearity.
- `salr_profiles.threshold_sweep`: concentrated R=95..102 boundary values.
- `salr_profiles.extended_rejection_checks`: selected high values above the bucket capacity.
- `salr_profiles.burst_*`: representative dynamic-complexity profiles.
- `salr_profiles.pulse_*`: burst/gap profiles; refill is observed only when a subsequent packet causes the lazy update.
- `controlled_benign_profiles`: Scapy-based protocol/counter checks.
- `performance_profiles_for_phase5`: iperf3 and ping definitions reserved for automation.
- `mixed_profiles_for_phase5`: guarded/vanilla concurrent legitimate-plus-SALR definitions.

## Phase 4 telemetry dataset

The authoritative machine-readable schema is `monitoring/telemetry_schema.json`. The CSV uses long format: each sampling cycle produces one row for every watched source. The composite key is:

```text
trial_id + sample_id + source_host
```

### Timing and identity fields

| Field | Meaning |
|---|---|
| `sample_id` | Zero-based sampling-cycle identifier. |
| `wallclock_timestamp_utc` | ISO-8601 UTC timestamp for traceability. |
| `monotonic_ns` | Local monotonic clock value used for ordering. |
| `elapsed_seconds` | Time since the analyzer started. |
| `requested_poll_interval_seconds` | Intended sampling interval. |
| `actual_poll_interval_seconds` | Measured interval between cycle starts; empty for the first cycle. |
| `cli_roundtrip_seconds` | Duration of the batched runtime read. |
| `variant` | `guarded` or `vanilla`. |
| `source_host`, `source_role`, `source_ip`, `register_index` | Watched source identity and derived state index. |

### Guarded register fields

These columns are empty for the vanilla comparator.

| Field | P4 object | Meaning |
|---|---|---|
| `budget` | `MyIngress.b_curr` | Current token balance after the latest processed packet. |
| `last_admitted_timestamp` | `MyIngress.t_last` | Ingress timestamp of the most recently admitted packet. |
| `refill_rate` | `MyIngress.r_rate` | Configured refill rate read from the switch. |
| `initialization_flag` | `MyIngress.initialized` | Whether the source index has been initialized. |

`previous_budget`, `budget_delta`, and `previous_last_admitted_timestamp` are derived from the previous successfully parsed sample for the same source.

### Cumulative packet counters

The following fields are read from both P4 variants:

```text
ipv4_packets
salr_packets
tcp_packets
udp_packets
icmp_packets
admitted_packets
dropped_packets
standard_admitted_packets
salr_admitted_packets
salr_dropped_packets
route_miss_packets
```

Every counter also has a `<counter>_delta` column. Deltas compare the current value with the previous successfully parsed sample for the same source. A decrease sets `counter_reset_detected=true` and must be investigated; counters should not be reset while a trial is running.

### Observation labels

| Label | Interpretation |
|---|---|
| `FULL` | Guarded balance equals the configured cap and no higher-priority event was observed. |
| `BUDGET_DECREASED` | The current balance is below the previous successfully read balance. |
| `POST_GAP_REFILL_OBSERVED` | A later packet caused lazy refill to be applied, producing a positive balance delta. |
| `PACKET_REJECTION_OBSERVED` | The cumulative drop counter increased between polls. |
| `ZERO_BALANCE` | The guarded balance is zero. This may follow an admitted `R=99` packet and does not by itself mean the next packet was rejected. |
| `STABLE` | No higher-priority state transition was observed. |
| `READ_ERROR` | One or more required runtime fields were not parsed or the CLI reported an error. |

`event_flags` can contain several simultaneous observations. `sample_status` is only the primary label.

### Interpretation boundary

The telemetry collector is external to the P4 pipeline. `first_drop_observation_time` is bounded by the achieved polling interval and CLI overhead. It must not be reported as exact detection, mitigation, or enforcement latency.


## Phase 5 trial bundle

Each `results/trials/<trial-id>/` directory contains:

| Artifact | Meaning |
|---|---|
| `trial_plan.json` | Requested variant, traffic, R, refill rate, duration, repetition, timing, and capture plan. |
| `metadata.json` | Completion time, scientific interpretation notes, source hashes, and artifact hashes. |
| `environment/environment_summary.json` | Machine-readable environment and software availability record. |
| `state/reset_cli_output.txt` | Raw evidence from counter reset and guarded register initialization. |
| `state/reset_verification.json` | Parsed verification of guarded starting state. |
| `state/initial_state_raw.txt` | Raw forwarding, register, and counter state before traffic. |
| `state/final_state_raw.txt` | Raw forwarding, register, and counter state after traffic. |
| `telemetry.csv` | Phase 4 long-format externally polled telemetry. |
| `telemetry_summary.json` | Polling cadence, source summaries, and first externally observed changes. |
| `telemetry_validation.json` | Structural and semantic validation result. |
| `traffic/*.json` | Generator or iperf3 output. |
| `pcap/s1-ethN.pcap` | Independent switch-interface packet capture. |
| `COMPLETE` | Created only after successful traffic, state export, and telemetry validation. |
| `FAILED` | Created if the runner exits before successful completion. |

`iperf3_client.json` reports virtual end-to-end throughput, retransmissions, jitter, or loss depending on mode. It must not be relabelled as switch pipeline latency.


## Phase 6 processed datasets

### `results/processed/trial_manifest.csv`

One row per discovered trial, combining trial parameters, completion state, telemetry quality, P4 counter deltas, guarded register summaries, generator counts, `iperf3`, ping, PCAP file sizes, and optional `tshark` flow counts.

### `results/processed/validated_trial_manifest.csv`

The manifest after scientific validation. `validation_status` is one of `VALID`, `VALID_WITH_WARNING`, `INVALID`, or `INCOMPLETE`. `eligible_for_analysis` is true only for accepted statuses.

### `results/processed/reference_model_packet_results.csv`

One row per modelled SALR packet and model semantics. Important fields include `arrival_seconds`, `delta_ticks`, `declared_cost`, `refill_credit`, `available_budget`, `predicted_decision`, `predicted_budget_after`, and `timing_source`.

### `results/processed/reference_model_trial_results.csv`

Trial-level predictions for the canonical and `implemented_phase2` models.

## Phase 6 tables

- `model_validation_by_trial.csv`: predicted and observed admissions, rejections, final budgets, and errors.
- `model_validation_summary.csv`: exact-match rates and absolute errors by model semantics.
- `trial_summary.csv`: descriptive statistics by trial group, variant, R, refill rate, and mode.
- `threshold_summary.csv`: R=95–102 boundary summaries.
- `refill_summary.csv` and `pulse_summary.csv`: budget and decision summaries under refill/pulse conditions.
- `tcp_baseline_summary.csv`, `udp_baseline_summary.csv`, `icmp_baseline_summary.csv`: legitimate performance summaries.
- `benign_counter_summary.csv`: protocol counters and legitimate drop evidence.
- `mixed_tcp_summary.csv`: throughput retention and guarded-versus-vanilla difference.
- `mixed_trial_packet_accounting.csv`: per-trial attack and legitimate packet accounting.

## Phase 6 reports and figures

- `trial_validation_report.csv/json`: all errors and warnings, including excluded trials.
- `figure_index.csv`: generation status, source table, output paths, and interpretation notes for figures A–H.

Synthetic files under `tests/` are validation fixtures only and are not empirical results.


## Phase 7 documentation and timestamp semantics

### `MyIngress.t_last`

Current meaning:

> Ingress timestamp of the most recently processed packet for the indexed
> source state.

The value advances after admitted and rejected packets. The runtime name is
retained for backward compatibility.

### `docs/PHASE8_TEST_RECORD.csv`

| Field | Meaning |
|---|---|
| `test_id` | Stable Phase 8 acceptance-test identifier. |
| `status` | `NOT_RUN`, `PASS`, or `FAIL`; never pre-populated as passed. |
| `observed_result` | Direct observation from the VM execution. |
| `corrective_action` | Documented response to a failed test. |
| `executed_by` | Researcher performing the test. |
| `executed_utc` | UTC execution timestamp. |

## Phase 8 execution artifacts

| Artifact | Meaning |
|---|---|
| `results/phase8/PHASE8_TEST_RECORD.csv` | Live copy of the 16-test acceptance record. |
| `results/phase8/phase8_summary.json` | Counts of PASS/FAIL/NOT_RUN and Phase 9 authorization status. |
| `results/phase8/PHASE8_PASS` | Exists only when all 16 tests pass. |
| `results/phase8/PHASE8_NOT_PASSED` | Indicates that at least one mandatory test is not passed. |
| `results/phase8/evidence/timestamp_accounting.json` | Canonical and historical model comparison based on ingress PCAP timing. |
