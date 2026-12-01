#include <core.p4>
#include <v1model.p4>

/*
 * SemantiGuard Experiment v2 — Vanilla forwarding comparator
 *
 * This program retains the Phase 1 table/action interface and the same parser,
 * checksum handling, forwarding rules, and protocol counters as the guarded
 * program.  It deliberately omits token-bucket state and admission enforcement.
 * Protocol-253 packets are therefore forwarded like other routed IPv4 packets.
 */

const bit<32> REG_SIZE   = 1024;
const bit<32> INDEX_MASK = 1023;

const bit<8> PROTO_ICMP = 1;
const bit<8> PROTO_TCP  = 6;
const bit<8> PROTO_UDP  = 17;
const bit<8> PROTO_SALR = 253;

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
    bit<16> recirc_count;
}

struct headers {
    ethernet_t ethernet;
    ipv4_t     ipv4;
    salr_t     salr;
}

/* Keep the metadata interface aligned with main_guarded.p4. */
struct metadata {
    bit<1>  drop_flag;
    bit<32> src_index;
    bit<48> delta_t;
    bit<32> cost_p;
    bit<32> balance_before;
    bit<32> balance_after;
}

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

control MyIngress(
    inout headers hdr,
    inout metadata meta,
    inout standard_metadata_t std_meta
) {
    /* The comparator exposes the same observable packet counters. */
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

    /* Phase 1 action name and parameter retained for rule-file compatibility. */
    action check_reflex_budget(bit<9> port) {
        meta.drop_flag = 1w0;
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
                admitted_packets.count(meta.src_index);
                if (hdr.salr.isValid()) {
                    salr_admitted_packets.count(meta.src_index);
                } else {
                    standard_admitted_packets.count(meta.src_index);
                }
            } else {
                route_miss_packets.count(meta.src_index);
                dropped_packets.count(meta.src_index);
                mark_to_drop(std_meta);
            }
        } else {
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
