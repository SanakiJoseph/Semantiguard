# Phase 2 P4 implementation

Phase 2 supplies two P4-16/v1model programs while preserving the Phase 1 runtime interface:

```text
Table:  MyIngress.ipv4_lpm
Action: MyIngress.check_reflex_budget(bit<9> port)
```

The unchanged `config/forwarding_rules.txt` can therefore be loaded against either build.

## Files

### `main_guarded.p4`

Implements per-source-index token-bucket enforcement over a packet-declared processing-cost class.

The cost function is:

```text
SALR packet:       1000 × (R + 1)
Ordinary IPv4:     50
IPv4 with IHL > 5: 500
```

`R` is the 16-bit `recirc_count` value carried in the protocol-253 experimental header. In this implementation it is a declared cost label; the code does not invoke `recirculate()` and does not measure ALU cycles.

The guarded action performs four state reads:

```text
MyIngress.initialized
MyIngress.t_last
MyIngress.b_curr
MyIngress.r_rate
```

and three state writes:

```text
MyIngress.b_curr
MyIngress.initialized
MyIngress.t_last
```

The transaction is enclosed in an `@atomic` block. The target compiler must confirm whether the complete transaction can be supported.

### Corrected rejection semantics

The original project wrote a zero balance when a packet could not pay its cost. Phase 2 corrects that behaviour:

```text
admitted packet -> debit declared cost
rejected packet -> preserve currently available capped balance
```

Consequently:

- `R = 99` costs 100000 and may be admitted from a full bucket, leaving balance 0;
- `R = 100` costs 101000 and is rejected, leaving a full balance of 100000 unchanged.

### `main_vanilla.p4`

Provides the forwarding-only comparator. It retains:

- the same Ethernet, IPv4 and SALR parsers;
- the same IPv4 checksum controls;
- the same forwarding table and action interface;
- the same protocol and admission counters;
- the same Phase 1 host and rule configuration.

It omits all token-bucket registers and enforcement. A routed protocol-253 packet is therefore admitted like any other IPv4 packet.

## Per-source counters

Both variants expose the following packet counters, indexed by `ipv4.srcAddr & 1023`:

```text
MyIngress.ipv4_packets
MyIngress.salr_packets
MyIngress.tcp_packets
MyIngress.udp_packets
MyIngress.icmp_packets
MyIngress.admitted_packets
MyIngress.dropped_packets
MyIngress.standard_admitted_packets
MyIngress.salr_admitted_packets
MyIngress.salr_dropped_packets
MyIngress.route_miss_packets
```

The guarded variant increments `salr_dropped_packets` only for budget-based SALR rejection. A route miss increments `route_miss_packets` and `dropped_packets`.

## Compile on the VMware P4 environment

From the project root:

```bash
mkdir -p build

p4c-bm2-ss --p4v 16 \
  --p4runtime-files build/main_guarded.p4info.txtpb \
  p4/main_guarded.p4 \
  -o build/main_guarded.json

p4c-bm2-ss --p4v 16 \
  --p4runtime-files build/main_vanilla.p4info.txtpb \
  p4/main_vanilla.p4 \
  -o build/main_vanilla.json
```

Do not ignore compiler diagnostics. In particular, preserve any message concerning `@atomic`, register access, counter mapping, arithmetic widths or target resource constraints.

## Start either variant with the stable Phase 1 topology

Guarded:

```bash
sudo python3 topology/topology.py \
  --json build/main_guarded.json \
  --pcap
```

Vanilla:

```bash
sudo python3 topology/topology.py \
  --json build/main_vanilla.json \
  --pcap
```

The topology runner loads `config/forwarding_rules.txt` automatically unless disabled by command-line option.

## Initial guarded register state

Phase 5 automation will perform this reset before every trial. For manual checking, the intended initial values are:

```text
b_curr[index]      = 100000 or 0 with initialized[index] = 0
 t_last[index]      = 0
 r_rate[index]      = trial-specific value
 initialized[index] = 0
```

With `initialized = 0`, the first routed IPv4 packet receives a full logical bucket inside the guarded action. The final Phase 5 runner will nevertheless write and verify all four values explicitly to prevent stale state.

## Manual CLI inspection

Example for the SALR source index 257:

```text
register_read MyIngress.b_curr 257
register_read MyIngress.t_last 257
register_read MyIngress.r_rate 257
register_read MyIngress.initialized 257

counter_read MyIngress.ipv4_packets 257
counter_read MyIngress.salr_packets 257
counter_read MyIngress.admitted_packets 257
counter_read MyIngress.dropped_packets 257
counter_read MyIngress.salr_admitted_packets 257
counter_read MyIngress.salr_dropped_packets 257
```

The exact CLI output format depends on the BMv2 version and will be normalized by the Phase 4 analyzer.

## Scientific interpretation

The guarded-versus-vanilla comparison isolates the effect of the budget mechanism while holding the parser, route table, checksum handling and packet counters substantially constant. It does not establish ASIC throughput, hardware ALU occupancy or true computational residency.


## Phase 3 traffic compatibility

Both P4 variants retain the protocol-253 SALR header expected by `traffic/salr_attack.py`. Ordinary ICMP (protocol 1), TCP (6), and UDP (17) packets generated by `traffic/legitimate_traffic.py` follow the non-SALR IPv4 cost path in the guarded variant and the ordinary forwarding path in the vanilla variant. Live counter verification remains a Phase 8 integration test.

## Phase 4 runtime probe

After loading either JSON program and the unchanged forwarding rules, verify the runtime names before collecting data:

```bash
simple_switch_CLI --thrift-port 9090 <<'EOF'
register_read MyIngress.b_curr 257
register_read MyIngress.t_last 257
register_read MyIngress.r_rate 257
register_read MyIngress.initialized 257
counter_read MyIngress.ipv4_packets 257
counter_read MyIngress.salr_packets 257
counter_read MyIngress.tcp_packets 257
counter_read MyIngress.udp_packets 257
counter_read MyIngress.icmp_packets 257
counter_read MyIngress.admitted_packets 257
counter_read MyIngress.dropped_packets 257
counter_read MyIngress.standard_admitted_packets 257
counter_read MyIngress.salr_admitted_packets 257
counter_read MyIngress.salr_dropped_packets 257
counter_read MyIngress.route_miss_packets 257
EOF
```

The four register commands apply only to `main_guarded.p4`. Both variants expose the eleven counters. Preserve the exact CLI output in the Phase 4 validation record because BMv2 text formatting varies by toolchain version.



## Phase 5 runtime reset and export

Phase 5 uses the exact runtime object names documented above. Before every trial it:

1. resets all eleven counter arrays;
2. initializes all guarded registers at indices 257, 514, and 771;
3. reads guarded state back and rejects the trial if the expected values are not observed;
4. exports raw initial and final state through `simple_switch_CLI`.

The raw CLI output is retained because it is the authoritative evidence if a particular BMv2 version formats register or counter output differently from the best-effort JSON parser.


## Phase 7 accounting-timestamp correction

Phase 6 diagnosed a repeated-refill issue in the prior guarded implementation.
The corrected guarded action stores the current ingress timestamp after every
processed packet:

```p4
t_last.write(meta.src_index, now);
```

A rejected packet still preserves the correctly refilled budget. Only the
accounting timestamp changes. The runtime name `MyIngress.t_last` is preserved,
but its semantic meaning is now `last_accounted_packet_timestamp`.

The Phase 8 acceptance test must compare a repeated-rejection trial with the
canonical model before burst, refill, pulse, or mixed experiments are accepted.
