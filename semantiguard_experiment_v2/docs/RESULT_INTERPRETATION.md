# Result interpretation boundaries

## Supported meanings

| Evidence | Supported interpretation |
|---|---|
| `salr_admitted_packets` | SALR packets admitted by the implemented policy |
| `salr_dropped_packets` | SALR packets rejected by the implemented policy |
| `b_curr` | stored declared-cost balance for one source index |
| `t_last` | last accounted packet timestamp after the Phase 7 correction |
| telemetry timestamp | external BMv2 observation time |
| PCAP timestamp | packet observation at a virtual interface |
| iperf3 throughput | end-to-end throughput through the virtual testbed |
| ping RTT | end-to-end virtual-network RTT |
| generator count | packets submitted by userspace |
| declared cost | experimental processing-cost units |

## Unsupported claims

The experiment does not directly measure:

- ASIC ALU cycles;
- physical pipeline residency;
- hardware line rate;
- actual recirculation work;
- production-switch resource occupancy;
- universal false-positive rate;
- controller-independent global identity;
- cryptographically trustworthy packet declarations.

## Model wording

Use:

> SemantiGuard enforces a per-source-index token bucket over a packet-declared
> processing-cost class.

Do not use:

> SemantiGuard directly measures computational residency or ALU consumption.

## Timing wording

Use:

> The first drop was externally observed by the polling process at time t.

Do not use:

> The mitigation latency was exactly t.

## Benign traffic wording

Use:

> No legitimate drops were observed under the evaluated profiles.

Do not use:

> SemantiGuard has zero false positives under all legitimate traffic.

## BMv2 wording

Use:

> The prototype was functionally evaluated on the BMv2 software switch in a
> VMware-hosted Mininet environment.

Do not generalize the result to ASIC line rate without hardware validation.
