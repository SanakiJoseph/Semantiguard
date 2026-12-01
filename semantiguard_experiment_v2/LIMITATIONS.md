# Current limitations

## Scientific scope

The v2 experiment is presently scoped as a P4 data-plane mechanism that budgets a packet-declared processing-cost class. The current artifacts do not directly measure ALU cycles, switch-internal pipeline residency, or actual recirculation work.

## Phase 1 limitations

- Phase 1 standardises topology and configuration; it does not change the original P4 logic.
- `config/forwarding_rules.txt` is intentionally compatible with the current original action name and may change in Phase 2.
- The topology is a single BMv2 switch with three Mininet hosts inside a virtualised environment.
- The source-index rule `srcAddr & 1023` can collide for arbitrary addresses. The three selected Phase 1 addresses do not collide.
- Static routes and static neighbour entries are used because the current P4 program does not implement ARP flooding or routing control protocols.
- The link is unshaped in Phase 1; throughput is therefore limited by the VMware guest, Mininet, BMv2, and host scheduling rather than by a configured link capacity.
- BMv2 functional results must not be generalised to ASIC line rate or hardware-stage resource consumption.

## Phase 2 implementation limitations

- The SALR `recirc_count` field remains a packet-declared cost label. Neither P4 variant invokes a recirculation primitive or independently measures ALU cycles.
- `main_guarded.p4` expresses the four-read/three-write state transaction using `@atomic`. Compilation and target mapping must be confirmed on the VMware P4 toolchain; BMv2 validation does not establish that an ASIC can map the same transaction.
- The guarded program uses lazy refill: elapsed credit is applied when a packet arrives. The stored balance does not increase autonomously during silence.
- A rejected packet preserves the currently available, capped balance. This corrects the original implementation, which wrote zero after rejection. Results from the original implementation are therefore not directly interchangeable with Phase 2 boundary results.
- Per-source packet counters increase the state footprint of both variants. Their target-specific storage and update cost must be reported separately from the four token-bucket registers.
- IPv4 options are priced using the IHL field, but the current fixed IPv4 header representation does not provide a full typed options parser. IPv4-options experiments remain out of scope unless the parser is extended.
- Non-IPv4 traffic is dropped because the Phase 1 topology uses static neighbour entries and the study evaluates IPv4 protocols only.

## Phase 3 traffic-generation limitations

- `recirc_count` remains an attacker-supplied declared-cost field. Generating a larger R value does not itself create genuine switch recirculation or prove greater ALU work.
- A completed generator log establishes userspace submission, not switch ingress, admission, egress receipt, victim impact, or enforcement latency. Phase 2 counters and PCAPs are required for those observations.
- Generator submission rate is measured around the Scapy send operation and is influenced by Python, Scapy, VMware scheduling, Mininet, and the guest kernel. It is not an ASIC line-rate metric.
- Pulse gaps describe configured silence at the generator. Because the guarded implementation uses lazy refill, a stored budget increase is observable only when a later packet triggers the update.
- `legitimate_traffic.py` TCP mode emits raw TCP-SYN probes. It does not establish a TCP connection and must not be used for throughput or retransmission claims; iperf3 is reserved for Phase 5.
- Raw Scapy packets may be affected by host offloading, namespace configuration, kernel responses, and software scheduling. The Phase 1 topology disables relevant offloads where supported, but PCAP verification remains mandatory.
- Default destination MAC values assume the stable Phase 1 static three-host topology. Any topology change must be made in the central YAML configuration rather than hard-coded into the generators.

## Phase 4 telemetry limitations

- Telemetry is collected through an external `simple_switch_CLI` process. Each sampling cycle includes process startup, Thrift communication, parsing, and Python scheduling overhead.
- The requested polling interval is not assumed to have been achieved. The analyzer records the actual interval and CLI round-trip duration for every cycle.
- Counter changes can aggregate several packets between polls. They establish that an event occurred before the read, not the exact time of the individual packet decision.
- `first_drop_observation_seconds` is an external observation bound and must not be reported as switch-internal detection, mitigation, or enforcement latency.
- Budget increases are only observed when a later packet triggers the guarded program's lazy refill calculation. Silence alone does not write a larger value into `b_curr`.
- Monitoring several source indices increases the number of runtime commands per cycle and may reduce the achievable polling frequency.
- Counter values are cumulative within the active BMv2 process. A clean reset or switch restart is required before every trial; Phase 4 does not reset state.
- A counter decrease during collection is flagged as a possible reset and invalidates straightforward delta interpretation.
- The vanilla comparator does not expose guarded registers, so budget, timestamp, refill-rate, and initialization columns are intentionally empty.
- Runtime output parsing is designed for common BMv2 `simple_switch_CLI` formats. The live VMware toolchain must be probed because output text can vary by version.
- Telemetry does not replace PCAP verification, generator logs, `iperf3` results, or receiver-side counts.



## Phase 5 automation limitations

- Mininet host commands are entered through `mnexec` and therefore depend on the standard Mininet host-shell process naming convention.
- BMv2 CLI reset/read-back parsing is verified statically but must be confirmed against the installed VMware toolchain.
- Packet captures observe switch interfaces and can contain both directions of a flow; Phase 6 must apply protocol, address, and direction filters before calculating ingress/egress counts.
- `iperf3` and `ping` measure the whole virtual path, including Linux namespaces, scheduling, virtual interfaces, and BMv2. They do not isolate P4 action latency.
- The suite's default burst refill values are placeholders inherited from earlier calibration. Final values must be derived from the rerun environment.
- Counter reset support depends on the installed `simple_switch_CLI`; a failed reset must invalidate the trial.


## Phase 6 analysis limitations

- The current Phase 3 event log does not record one timestamp per packet. Multi-packet reference schedules therefore use configured intervals or pulse gaps unless future packet-level events or PCAP-derived timestamps are available.
- `timestamp_ticks_per_second` is configurable and defaults to 1,000,000 for BMv2-oriented analysis. It must be verified against the installed target before final experiments.
- Optional PCAP packet counts require `tshark`. Missing `tshark` counts are reported as unavailable rather than replaced with generator counts.
- Small repetition counts are summarized primarily with medians, quartiles, minima, and maxima. Confidence intervals should not be emphasized without sufficient valid repetitions.
- The current Phase 2 rejection timestamp semantics can over-credit refill after repeated rejections. Phase 6 detects the divergence but does not alter the P4 program.
- Synthetic validation outputs demonstrate software behaviour only and have no evidential value for the thesis or manuscript.


## Phase 7 limitations

- The timestamp correction is statically validated but still requires P4
  compilation and live repeated-rejection testing in Phase 8.
- Documentation commands are aligned with the packaged interfaces, but
  environment-specific BMv2 CLI output may require a documented parser update.
- The Phase 7 package does not contain final empirical results.
- The `implemented_phase2` analysis model is retained only for historical trial
  diagnosis and must not be selected as the expected model for new Phase 8/9
  results.

## Phase 8 limitations

- This generated package contains the live integration harness, not fabricated
  live results.
- BMv2 compiler and CLI behavior must be verified in the research VM.
- The timestamp-accounting test can be inconclusive if the chosen timing does
  not make the canonical and historical models diverge; recalibration is then
  required.
- PCAP timestamps approximate ingress timing but are not ASIC pipeline timing.
- Root execution is required for Mininet namespaces, Scapy transmission, and
  interface capture.
