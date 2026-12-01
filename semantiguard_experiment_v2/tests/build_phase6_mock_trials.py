#!/usr/bin/env python3
"""Create clearly labelled synthetic trial bundles for Phase 6 self-validation."""
from __future__ import annotations

import csv
import json
import shutil
import struct
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_ROOT = PROJECT_ROOT / "tests" / "fixtures" / "phase6_mock_trials"
CONFIG = yaml.safe_load((PROJECT_ROOT / "config" / "experiment_config.yaml").read_text(encoding="utf-8"))
SCHEMA = json.loads((PROJECT_ROOT / "monitoring" / "telemetry_schema.json").read_text(encoding="utf-8"))
FIELDS = [item["name"] for item in SCHEMA["fields"]]
COUNTERS = [name.split(".")[-1] for name in CONFIG["p4_interface"]["per_source_counters"]]


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def empty_counters() -> Dict[str, int]:
    return {name: 0 for name in COUNTERS}


def counter_set(**values: int) -> Dict[str, int]:
    counters = empty_counters()
    counters.update(values)
    return counters


def state(variant: str, refill_rate: int, final_by_host: Mapping[str, Mapping[str, Any]], label: str) -> Dict[str, Any]:
    hosts = {}
    for host, host_cfg in CONFIG["hosts"].items():
        final = final_by_host.get(host, {})
        registers = {}
        if variant == "guarded":
            registers = {
                "budget": 100000 if label == "initial" else final.get("budget", 100000),
                "last_admitted_timestamp": 0 if label == "initial" else final.get("last_admitted_timestamp", 0),
                "refill_rate": refill_rate,
                "initialization_flag": 0 if label == "initial" else final.get("initialization_flag", 1),
            }
        hosts[host] = {
            "ip": host_cfg["ip"],
            "index": host_cfg["register_index"],
            "registers": registers,
            "counters": empty_counters() if label == "initial" else dict(final.get("counters", empty_counters())),
        }
    return {
        "schema_version": 1,
        "captured_utc": datetime.now(timezone.utc).isoformat(),
        "variant": variant,
        "label": label,
        "hosts": hosts,
    }


def telemetry_rows(trial_id: str, variant: str, refill_rate: int, final_by_host: Mapping[str, Mapping[str, Any]], watched: List[str]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for sample_id in (0, 1):
        for host in watched:
            host_cfg = CONFIG["hosts"][host]
            final = final_by_host.get(host, {})
            final_counters = dict(final.get("counters", empty_counters()))
            counters = empty_counters() if sample_id == 0 else final_counters
            budget = None if variant == "vanilla" else (100000 if sample_id == 0 else final.get("budget", 100000))
            previous_budget = None if sample_id == 0 or variant == "vanilla" else 100000
            budget_delta = None if sample_id == 0 or variant == "vanilla" else budget - 100000
            dropped_delta = counters["dropped_packets"] if sample_id == 1 else 0
            if sample_id == 0:
                status = "FULL" if variant == "guarded" else "STABLE"
            elif dropped_delta > 0:
                status = "PACKET_REJECTION_OBSERVED"
            elif variant == "guarded" and budget == 0:
                status = "ZERO_BALANCE"
            elif variant == "guarded" and budget_delta is not None and budget_delta < 0:
                status = "BUDGET_DECREASED"
            else:
                status = "STABLE"
            row: Dict[str, Any] = {field: "" for field in FIELDS}
            row.update({
                "schema_version": 1,
                "trial_id": trial_id,
                "sample_id": sample_id,
                "wallclock_timestamp_utc": f"2026-08-01T12:00:0{sample_id}.000+00:00",
                "monotonic_ns": 1000000000 + sample_id * 50000000,
                "elapsed_seconds": sample_id * 0.05,
                "requested_poll_interval_seconds": 0.05,
                "actual_poll_interval_seconds": "" if sample_id == 0 else 0.05,
                "cli_roundtrip_seconds": 0.01,
                "variant": variant,
                "source_host": host,
                "source_role": host_cfg["role"],
                "source_ip": host_cfg["ip"],
                "register_index": host_cfg["register_index"],
                "expected_refill_rate": refill_rate,
                "budget": "" if budget is None else budget,
                "previous_budget": "" if previous_budget is None else previous_budget,
                "budget_delta": "" if budget_delta is None else budget_delta,
                "last_admitted_timestamp": "" if variant == "vanilla" else (0 if sample_id == 0 else final.get("last_admitted_timestamp", 1000)),
                "previous_last_admitted_timestamp": "" if sample_id == 0 or variant == "vanilla" else 0,
                "refill_rate": "" if variant == "vanilla" else refill_rate,
                "initialization_flag": "" if variant == "vanilla" else (0 if sample_id == 0 else 1),
                "counter_reset_detected": False,
                "sample_status": status,
                "event_flags": "DROP_OBSERVED" if dropped_delta else ("ADMISSION_OBSERVED" if sample_id == 1 and counters["admitted_packets"] else ""),
                "read_success": True,
                "missing_fields": "",
                "error_message": "",
            })
            for counter in COUNTERS:
                row[counter] = counters[counter]
                row[f"{counter}_delta"] = "" if sample_id == 0 else counters[counter]
            rows.append(row)
    return rows


def telemetry_summary(trial_id: str, variant: str, refill_rate: int, final_by_host: Mapping[str, Mapping[str, Any]], watched: List[str]) -> Dict[str, Any]:
    sources = {}
    for host in watched:
        final = final_by_host.get(host, {})
        counters = dict(final.get("counters", empty_counters()))
        budget = None if variant == "vanilla" else final.get("budget", 100000)
        sources[host] = {
            "source_host": host,
            "source_role": CONFIG["hosts"][host]["role"],
            "source_ip": CONFIG["hosts"][host]["ip"],
            "register_index": CONFIG["hosts"][host]["register_index"],
            "rows": 2,
            "successful_rows": 2,
            "failed_rows": 0,
            "initial_budget": None if variant == "vanilla" else 100000,
            "minimum_budget": budget,
            "maximum_budget": None if variant == "vanilla" else 100000,
            "final_budget": budget,
            "first_budget_decrease_seconds": 0.05 if variant == "guarded" and budget is not None and budget < 100000 else None,
            "first_post_gap_refill_seconds": None,
            "first_drop_observation_seconds": 0.05 if counters["dropped_packets"] else None,
            "counter_reset_detected": False,
            "initial_counters": empty_counters(),
            "final_counters": counters,
            "counter_deltas": counters,
        }
    return {
        "schema_version": 1,
        "trial_id": trial_id,
        "variant": variant,
        "scientific_scope": "Synthetic Phase 6 fixture; not empirical data.",
        "sample_cycles_attempted": 2,
        "source_rows_written": 2 * len(watched),
        "successful_source_rows": 2 * len(watched),
        "failed_source_rows": 0,
        "source_row_success_rate": 1.0,
        "requested_poll_interval_seconds": 0.05,
        "poll_interval_statistics_seconds": {
            "count": 1,
            "minimum": 0.05,
            "maximum": 0.05,
            "mean": 0.05,
            "median": 0.05,
            "p95": 0.05,
            "effective_polling_rate_hz": 20.0,
        },
        "sources": sources,
    }


def make_pcap(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Classic pcap global header plus one zero-length packet record.  It is a
    # nonempty fixture only; it is not used as packet evidence.
    path.write_bytes(struct.pack("<IHHIIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1) + struct.pack("<IIII", 0, 0, 0, 0))


def make_iperf(path: Path, protocol: str, receiver_bps: float, retransmits: int = 0, jitter_ms: float = 0.0, loss_percent: float = 0.0) -> None:
    if protocol == "UDP":
        payload = {
            "start": {"test_start": {"protocol": "UDP"}},
            "end": {"sum": {"bits_per_second": receiver_bps, "jitter_ms": jitter_ms, "lost_packets": 1 if loss_percent else 0, "packets": 100, "lost_percent": loss_percent, "seconds": 20.0}},
        }
    else:
        payload = {
            "start": {"test_start": {"protocol": "TCP"}},
            "end": {
                "sum_sent": {"bits_per_second": receiver_bps * 1.01, "retransmits": retransmits, "seconds": 20.0},
                "sum_received": {"bits_per_second": receiver_bps, "seconds": 20.0},
            },
        }
    write_json(path, payload)


def create_trial(spec: Mapping[str, Any]) -> None:
    trial_id = spec["trial_id"]
    trial_dir = OUTPUT_ROOT / trial_id
    trial_dir.mkdir(parents=True, exist_ok=True)
    if spec.get("incomplete"):
        write_json(trial_dir / "trial_plan.json", spec["plan"])
        (trial_dir / "FAILED").touch()
        return

    variant = spec["plan"]["variant"]
    refill_rate = spec["plan"]["refill_rate"]
    final_by_host = spec["final_by_host"]
    watched = spec["watched"]
    write_json(trial_dir / "trial_plan.json", spec["plan"])
    write_json(trial_dir / "state" / "initial_state.json", state(variant, refill_rate, final_by_host, "initial"))
    write_json(trial_dir / "state" / "final_state.json", state(variant, refill_rate, final_by_host, "final"))
    (trial_dir / "state" / "initial_state_raw.txt").write_text("synthetic initial state\n", encoding="utf-8")
    (trial_dir / "state" / "final_state_raw.txt").write_text("synthetic final state\n", encoding="utf-8")
    rows = telemetry_rows(trial_id, variant, refill_rate, final_by_host, watched)
    with (trial_dir / "telemetry.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    write_json(trial_dir / "telemetry_summary.json", telemetry_summary(trial_id, variant, refill_rate, final_by_host, watched))
    telemetry_valid = not spec.get("telemetry_invalid", False)
    write_json(trial_dir / "telemetry_validation.json", {
        "schema_version": 1,
        "telemetry_csv": str(trial_dir / "telemetry.csv"),
        "rows": len(rows),
        "source_groups": len(watched),
        "errors": 0 if telemetry_valid else 1,
        "warnings": 0,
        "valid": telemetry_valid,
        "issues": [] if telemetry_valid else [{"severity": "error", "code": "SYNTHETIC_FAILURE"}],
    })
    write_json(trial_dir / "environment" / "environment_summary.json", {"schema_version": 1, "synthetic_fixture": True})
    for port in (1, 2, 3):
        make_pcap(trial_dir / "pcap" / f"s1-eth{port}.pcap")
    (trial_dir / "logs").mkdir(parents=True, exist_ok=True)
    (trial_dir / "pids").mkdir(parents=True, exist_ok=True)
    traffic_dir = trial_dir / "traffic"
    traffic_dir.mkdir(parents=True, exist_ok=True)

    if spec["plan"]["traffic"] in {"salr", "mixed"}:
        cost = 1000 * (spec["plan"]["complexity"] + 1)
        write_json(traffic_dir / ("mixed_salr_generator.json" if spec["plan"]["traffic"] == "mixed" else "salr_generator.json"), {
            "schema_version": 1,
            "status": "COMPLETE",
            "configuration": {"declared_cost_per_packet": cost},
            "timing": {"start_utc": "2026-08-01T12:00:00+00:00", "end_utc": "2026-08-01T12:00:01+00:00"},
            "results": {
                "packets_requested": spec["plan"]["count"],
                "packets_submitted": spec["plan"]["count"],
                "generator_elapsed_seconds": 1.0,
                "generator_submission_rate_pps": spec["plan"]["count"],
            },
        })
        (traffic_dir / ("mixed_salr_events.jsonl" if spec["plan"]["traffic"] == "mixed" else "salr_events.jsonl")).write_text(
            json.dumps({"event": "transmission_complete", "packets_submitted": spec["plan"]["count"]}) + "\n",
            encoding="utf-8",
        )
    if spec["plan"]["traffic"] in {"tcp_iperf", "mixed"}:
        make_iperf(traffic_dir / "iperf3_client.json", "TCP", spec.get("receiver_bps", 100_000_000), spec.get("retransmits", 0))
    if spec["plan"]["traffic"] == "udp_iperf":
        make_iperf(traffic_dir / "iperf3_client.json", "UDP", spec.get("receiver_bps", 9_500_000), jitter_ms=0.2, loss_percent=1.0)
    if spec["plan"]["traffic"] == "ping":
        (traffic_dir / "ping.txt").write_text(
            "10 packets transmitted, 10 received, 0% packet loss, time 900ms\n"
            "rtt min/avg/max/mdev = 0.100/0.200/0.300/0.050 ms\n",
            encoding="utf-8",
        )

    write_json(trial_dir / "metadata.json", {
        "schema_version": 1,
        "trial_id": trial_id,
        "variant": variant,
        "traffic": spec["plan"]["traffic"],
        "repetition": spec["plan"]["repetition"],
        "status": "COMPLETE",
        "completed_utc": datetime.now(timezone.utc).isoformat(),
        "artifact_manifest": {"synthetic": {"bytes": 1, "sha256": "fixture"}},
    })
    (trial_dir / "COMPLETE").touch()


def plan(trial_id: str, variant: str, traffic: str, complexity: int = 0, refill_rate: int = 0, count: int = 1, interval: float = 0.0, salr_mode: str = "standard", repetition: int = 1) -> Dict[str, Any]:
    return {
        "trial_id": trial_id,
        "variant": variant,
        "traffic": traffic,
        "complexity": complexity,
        "refill_rate": refill_rate,
        "count": count,
        "duration_seconds": 20.0,
        "interval_seconds": interval,
        "rate_pps": None,
        "salr_mode": salr_mode,
        "burst_size": 4,
        "gap_seconds": 0.5,
        "udp_bandwidth": "10M",
        "repetition": repetition,
        "warmup_seconds": 2.0,
        "tail_seconds": 3.0,
        "attack_delay_seconds": 5.0,
        "telemetry_interval_seconds": 0.05,
        "telemetry_duration_seconds": 25.0,
        "output_directory": str(OUTPUT_ROOT / trial_id),
        "pcap_disabled": 0,
    }


def main() -> int:
    shutil.rmtree(OUTPUT_ROOT, ignore_errors=True)
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    zero = empty_counters()
    trials = [
        {
            "trial_id": "COST_R099_REP1",
            "plan": plan("COST_R099_REP1", "guarded", "salr", 99, 0, 1),
            "watched": ["h1"],
            "final_by_host": {"h1": {"budget": 0, "last_admitted_timestamp": 1000, "counters": counter_set(ipv4_packets=1, salr_packets=1, admitted_packets=1, salr_admitted_packets=1)}},
        },
        {
            "trial_id": "THRESHOLD_R100_REP1",
            "plan": plan("THRESHOLD_R100_REP1", "guarded", "salr", 100, 0, 1),
            "watched": ["h1"],
            "final_by_host": {"h1": {"budget": 100000, "last_admitted_timestamp": 0, "counters": counter_set(ipv4_packets=1, salr_packets=1, dropped_packets=1, salr_dropped_packets=1)}},
        },
        {
            "trial_id": "BURST_R020_DIAGNOSTIC_REP1",
            "plan": plan("BURST_R020_DIAGNOSTIC_REP1", "guarded", "salr", 20, 1, 8, 0.0005, "standard"),
            "watched": ["h1"],
            "final_by_host": {"h1": {"budget": 1500, "last_admitted_timestamp": 3500, "counters": counter_set(ipv4_packets=8, salr_packets=8, admitted_packets=5, dropped_packets=3, salr_admitted_packets=5, salr_dropped_packets=3)}},
        },
        {
            "trial_id": "TCP_GUARDED_REP1",
            "plan": plan("TCP_GUARDED_REP1", "guarded", "tcp_iperf", refill_rate=250),
            "watched": ["h3"],
            "final_by_host": {"h3": {"budget": 95000, "last_admitted_timestamp": 1000, "counters": counter_set(ipv4_packets=100, tcp_packets=100, admitted_packets=100, standard_admitted_packets=100)}},
            "receiver_bps": 100_000_000,
            "retransmits": 1,
        },
        {
            "trial_id": "TCP_VANILLA_REP1",
            "plan": plan("TCP_VANILLA_REP1", "vanilla", "tcp_iperf"),
            "watched": ["h3"],
            "final_by_host": {"h3": {"counters": counter_set(ipv4_packets=100, tcp_packets=100, admitted_packets=100, standard_admitted_packets=100)}},
            "receiver_bps": 102_000_000,
            "retransmits": 0,
        },
        {
            "trial_id": "MIX_TCP_SALR_GUARDED_REP1",
            "plan": plan("MIX_TCP_SALR_GUARDED_REP1", "guarded", "mixed", 50, 0, 3, 0.0, "burst"),
            "watched": ["h1", "h3"],
            "final_by_host": {
                "h1": {"budget": 49000, "last_admitted_timestamp": 1000, "counters": counter_set(ipv4_packets=3, salr_packets=3, admitted_packets=1, dropped_packets=2, salr_admitted_packets=1, salr_dropped_packets=2)},
                "h3": {"budget": 95000, "last_admitted_timestamp": 1000, "counters": counter_set(ipv4_packets=100, tcp_packets=100, admitted_packets=100, standard_admitted_packets=100)},
            },
            "receiver_bps": 90_000_000,
            "retransmits": 2,
        },
        {
            "trial_id": "MIX_TCP_SALR_VANILLA_REP1",
            "plan": plan("MIX_TCP_SALR_VANILLA_REP1", "vanilla", "mixed", 50, 0, 3, 0.0, "burst"),
            "watched": ["h1", "h3"],
            "final_by_host": {
                "h1": {"counters": counter_set(ipv4_packets=3, salr_packets=3, admitted_packets=3, salr_admitted_packets=3)},
                "h3": {"counters": counter_set(ipv4_packets=100, tcp_packets=100, admitted_packets=100, standard_admitted_packets=100)},
            },
            "receiver_bps": 50_000_000,
            "retransmits": 10,
        },
        {
            "trial_id": "UDP_GUARDED_REP1",
            "plan": plan("UDP_GUARDED_REP1", "guarded", "udp_iperf", refill_rate=250),
            "watched": ["h3"],
            "final_by_host": {"h3": {"budget": 95000, "last_admitted_timestamp": 1000, "counters": counter_set(ipv4_packets=100, udp_packets=100, admitted_packets=100, standard_admitted_packets=100)}},
            "receiver_bps": 9_500_000,
        },
        {
            "trial_id": "PING_GUARDED_REP1",
            "plan": plan("PING_GUARDED_REP1", "guarded", "ping", refill_rate=250, count=10, interval=0.1),
            "watched": ["h3"],
            "final_by_host": {"h3": {"budget": 99500, "last_admitted_timestamp": 1000, "counters": counter_set(ipv4_packets=10, icmp_packets=10, admitted_packets=10, standard_admitted_packets=10)}},
        },
        {
            "trial_id": "INVALID_TELEMETRY_REP1",
            "plan": plan("INVALID_TELEMETRY_REP1", "guarded", "salr", 20, 0, 1),
            "watched": ["h1"],
            "final_by_host": {"h1": {"budget": 79000, "last_admitted_timestamp": 1000, "counters": counter_set(ipv4_packets=1, salr_packets=1, admitted_packets=1, salr_admitted_packets=1)}},
            "telemetry_invalid": True,
        },
        {
            "trial_id": "INCOMPLETE_REP1",
            "plan": plan("INCOMPLETE_REP1", "guarded", "salr", 20, 0, 1),
            "incomplete": True,
        },
    ]
    for spec in trials:
        create_trial(spec)
    (OUTPUT_ROOT / "README_SYNTHETIC.md").write_text(
        "# Synthetic Phase 6 fixtures\n\nThese bundles are generated solely to test the analysis pipeline. They are not experimental evidence and must never be included in the thesis or manuscript.\n",
        encoding="utf-8",
    )
    print(f"Created {len(trials)} synthetic trial bundles under {OUTPUT_ROOT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
