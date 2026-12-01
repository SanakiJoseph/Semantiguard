#include <core.p4>
#include <v1model.p4>

/*
 * SemantiGuard Experiment v2 — Guarded data plane
 *
 * Scientific scope
 * ----------------
 * The program enforces a per-source-index token bucket over a packet-declared
 * processing-cost class.  The SALR header's recirc_count field is a declared
 * cost label in this implementation; it is not a measurement of ALU cycles or
 * actual recirculation.
 *
 * Phase 1 interface retained
 * --------------------------
 * Table:  MyIngress.ipv4_lpm
 * Action: MyIngress.check_reflex_budget(bit<9> port)
 */

/* ---------- Research constants ---------- */
const bit<32> BUDGET_CAP        = 100000;
const bit<32> SALR_BASE_COST    = 1000;
const bit<32> ORDINARY_COST     = 50;
const bit<32> IPV4_OPTIONS_COST = 500;
const bit<32> REG_SIZE          = 1024;
const bit<32> INDEX_MASK        = 1023;

const bit<8> PROTO_ICMP = 1;
const bit<8> PROTO_TCP  = 6;
const bit<8> PROTO_UDP  = 17;
const bit<8> PROTO_SALR = 253;

/* ---------- Packet headers ---------- */
header ethernet_t {
    bit<48> dstAddr;
    bit<48> srcAddr;
    bit<16> etherType;
}

header ipv4_t {
    bit<4>  version;
    bit<4>  ihl;
    bit<8>  diffserv;
    bit<16> totalLen;
    bit<16> identification;
    bit<3>  flags;
    bit<13> fragOffset;
    bit<8>  ttl;
    bit<8>  protocol;
    bit<16> hdrChecksum;
    bit<32> srcAddr;
    bit<32> dstAddr;
}

header salr_t {
    /* Packet-declared processing-cost class used by the experiment. */
    bit<16> recirc_count;
}

struct headers {
    ethernet_t ethernet;
    ipv4_t     ipv4;
    salr_t     salr;
}

struct metadata {
    bit<1>  drop_flag;
    bit<32> src_index;
    bit<48> delta_t;
    bit<32> cost_p;
    bit<32> balance_before;
    bit<32> balance_after;
}

/* ---------- Parser ---------- */
parser MyParser(
    packet_in packet,
    out headers hdr,
    inout metadata meta,
    inout standard_metadata_t std_meta
) {
    state start {
        packet.extract(hdr.ethernet);
        transition select(hdr.ethernet.etherType) {
            0x0800: parse_ipv4;
            default: accept;
        }
    }

    state parse_ipv4 {
        packet.extract(hdr.ipv4);
        transition select(hdr.ipv4.protocol) {
            PROTO_SALR: parse_salr;
            default: accept;
        }
    }

    state parse_salr {
        packet.extract(hdr.salr);
        transition accept;
    }
}

/* ---------- IPv4 checksum verification ---------- */
control MyVerifyChecksum(inout headers hdr, inout metadata meta) {
    apply {
        verify_checksum(
            hdr.ipv4.isValid(),
            {
                hdr.ipv4.version,
                hdr.ipv4.ihl,
                hdr.ipv4.diffserv,
                hdr.ipv4.totalLen,
                hdr.ipv4.identification,
                hdr.ipv4.flags,
                hdr.ipv4.fragOffset,
                hdr.ipv4.ttl,
                hdr.ipv4.protocol,
                hdr.ipv4.srcAddr,
                hdr.ipv4.dstAddr
            },
            hdr.ipv4.hdrChecksum,
            HashAlgorithm.csum16
        );
    }
}

/* ---------- Guarded ingress pipeline ---------- */
control MyIngress(
    inout headers hdr,
    inout metadata meta,
    inout standard_metadata_t std_meta
) {
    /* Persistent per-source-index token-bucket state. */
    register<bit<32>>(REG_SIZE) b_curr;
    register<bit<48>>(REG_SIZE) t_last;
    register<bit<32>>(REG_SIZE) initialized;
    register<bit<32>>(REG_SIZE) r_rate;

    /*
     * Per-source-index packet counters.  These counters make admission and
     * protocol outcomes directly observable without inferring packet loss from
     * the budget register alone.
     */
    counter(REG_SIZE, CounterType.packets) ipv4_packets;
    counter(REG_SIZE, CounterType.packets) salr_packets;
    counter(REG_SIZE, CounterType.packets) tcp_packets;
    counter(REG_SIZE, CounterType.packets) udp_packets;
    counter(REG_SIZE, CounterType.packets) icmp_packets;
    counter(REG_SIZE, CounterType.packets) admitted_packets;
    counter(REG_SIZE, CounterType.packets) dropped_packets;
    counter(REG_SIZE, CounterType.packets) standard_admitted_packets;
    counter(REG_SIZE, CounterType.packets) salr_admitted_packets;
    counter(REG_SIZE, CounterType.packets) salr_dropped_packets;
    counter(REG_SIZE, CounterType.packets) route_miss_packets;

    /*
     * Guarded forwarding action.
     *
     * Register operations: four reads and three writes per routed IPv4 packet.
     * The @atomic block expresses the required read-modify-write transaction.
     * A hardware target that cannot implement this transaction atomically must
     * reject or remap the program rather than silently weakening the invariant.
     */
    action check_reflex_budget(bit<9> port) {
        bit<32> is_init;
        bit<48> last_time_reg;
        bit<32> balance;
        bit<32> current_r_rate;

        bit<48> now;
        bit<32> init_mask;
        bit<32> start_balance;
        bit<48> start_time;
        bit<64> refill;
        bit<64> potential;
        bit<64> capped;
        bit<1>  is_bankrupt;
        bit<32> admitted_balance;
        bit<32> next_balance;

        now = std_meta.ingress_global_timestamp;

        @atomic {
            /* Four state reads. */
            initialized.read(is_init, meta.src_index);
            t_last.read(last_time_reg, meta.src_index);
            b_curr.read(balance, meta.src_index);
            r_rate.read(current_r_rate, meta.src_index);

            /* First packet receives a full bucket at the current timestamp. */
            init_mask = (is_init == 32w0) ? 32w1 : 32w0;
            start_balance = (init_mask == 32w1) ? BUDGET_CAP : balance;
            start_time = (init_mask == 32w1) ? now : last_time_reg;

            /* Lazy refill: elapsed credit is applied when a packet arrives. */
            meta.delta_t = now - start_time;
            refill = (bit<64>)meta.delta_t * (bit<64>)current_r_rate;
            potential = (bit<64>)start_balance + refill;
            capped = (potential > (bit<64>)BUDGET_CAP)
                ? (bit<64>)BUDGET_CAP
                : potential;

            /*
             * Declared-cost function:
             *   SALR: 1000 * (R + 1)
             *   Ordinary IPv4: 50, or 500 when IHL indicates options.
             */
            meta.cost_p = hdr.salr.isValid()
                ? (SALR_BASE_COST * ((bit<32>)hdr.salr.recirc_count + 32w1))
                : ((hdr.ipv4.ihl > 4w5) ? IPV4_OPTIONS_COST : ORDINARY_COST);

            meta.balance_before = (bit<32>)capped;
            is_bankrupt = (capped < (bit<64>)meta.cost_p) ? 1w1 : 1w0;
            meta.drop_flag = is_bankrupt;

            /*
             * Correct rejection semantics:
             * - admitted packet: debit the declared cost;
             * - rejected packet: preserve the fully refilled current balance.
             *
             * This also makes the R=99/R=100 boundary observable correctly:
             * R=99 can consume a full 100000-unit bucket; R=100 is rejected
             * while the 100000-unit balance remains available.
             */
            admitted_balance = (bit<32>)(capped - (bit<64>)meta.cost_p);
            next_balance = (is_bankrupt == 1w1)
                ? (bit<32>)capped
                : admitted_balance;
            meta.balance_after = next_balance;

            /*
             * Advance the accounting timestamp after every processed packet.
             * This prevents elapsed refill credit from being counted again
             * after a rejected packet whose refilled balance was stored.
             *
             * Runtime object name `t_last` is preserved for compatibility;
             * its corrected meaning is "last accounted packet timestamp".
             */
            /* Three state writes. */
            b_curr.write(meta.src_index, next_balance);
            initialized.write(meta.src_index, 32w1);
            t_last.write(meta.src_index, now);
        }

        /* The control block calls mark_to_drop after the table returns. */
        std_meta.egress_spec = port;
    }

    table ipv4_lpm {
        key = {
            hdr.ipv4.dstAddr : lpm;
        }
        actions = {
            check_reflex_budget;
            NoAction;
        }
        size = 1024;
        default_action = NoAction();
    }

    apply {
        meta.drop_flag = 1w0;
        meta.src_index = 32w0;
        meta.delta_t = 48w0;
        meta.cost_p = 32w0;
        meta.balance_before = 32w0;
        meta.balance_after = 32w0;

        if (hdr.ipv4.isValid()) {
            meta.src_index = (bit<32>)hdr.ipv4.srcAddr & INDEX_MASK;
            ipv4_packets.count(meta.src_index);

            if (hdr.salr.isValid()) {
                salr_packets.count(meta.src_index);
            } else if (hdr.ipv4.protocol == PROTO_TCP) {
                tcp_packets.count(meta.src_index);
            } else if (hdr.ipv4.protocol == PROTO_UDP) {
                udp_packets.count(meta.src_index);
            } else if (hdr.ipv4.protocol == PROTO_ICMP) {
                icmp_packets.count(meta.src_index);
            }

            if (ipv4_lpm.apply().hit) {
                if (meta.drop_flag == 1w1) {
                    dropped_packets.count(meta.src_index);
                    if (hdr.salr.isValid()) {
                        salr_dropped_packets.count(meta.src_index);
                    }
                    mark_to_drop(std_meta);
                } else {
                    admitted_packets.count(meta.src_index);
                    if (hdr.salr.isValid()) {
                        salr_admitted_packets.count(meta.src_index);
                    } else {
                        standard_admitted_packets.count(meta.src_index);
                    }
                }
            } else {
                route_miss_packets.count(meta.src_index);
                dropped_packets.count(meta.src_index);
                mark_to_drop(std_meta);
            }
        } else {
            /* The Phase 1 experiment uses static neighbours; non-IPv4 is out of scope. */
            mark_to_drop(std_meta);
        }
    }
}

control MyEgress(
    inout headers hdr,
    inout metadata meta,
    inout standard_metadata_t std_meta
) {
    apply { }
}

/* ---------- IPv4 checksum recomputation ---------- */
control MyComputeChecksum(inout headers hdr, inout metadata meta) {
    apply {
        update_checksum(
            hdr.ipv4.isValid(),
            {
                hdr.ipv4.version,
                hdr.ipv4.ihl,
                hdr.ipv4.diffserv,
                hdr.ipv4.totalLen,
                hdr.ipv4.identification,
                hdr.ipv4.flags,
                hdr.ipv4.fragOffset,
                hdr.ipv4.ttl,
                hdr.ipv4.protocol,
                hdr.ipv4.srcAddr,
                hdr.ipv4.dstAddr
            },
            hdr.ipv4.hdrChecksum,
            HashAlgorithm.csum16
        );
    }
}

control MyDeparser(packet_out packet, in headers hdr) {
    apply {
        packet.emit(hdr.ethernet);
        packet.emit(hdr.ipv4);
        packet.emit(hdr.salr);
    }
}

V1Switch(
    MyParser(),
    MyVerifyChecksum(),
    MyIngress(),
    MyEgress(),
    MyComputeChecksum(),
    MyDeparser()
) main;
