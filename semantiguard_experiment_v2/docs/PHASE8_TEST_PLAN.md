# Phase 8 integration test plan

## Acceptance rule

A mandatory test passes only when the command succeeds and the specified
evidence exists. A verbal observation is not sufficient.

| ID | Test | Required result | Evidence |
|---|---|---|---|
| PH8-001 | Environment capture | Exact versions recorded | `results/environment/phase8_host/` |
| PH8-002 | Configuration validation | h1/h2/h3 mapping and R boundary valid | command output |
| PH8-003 | Guarded compilation | valid JSON, no compiler error | guarded compile log |
| PH8-004 | Vanilla compilation | valid JSON, no compiler error | vanilla compile log |
| PH8-005 | Forwarding | h1→h2 and h3→h2 succeed | CLI transcript/PCAP |
| PH8-006 | Register reset | all four guarded values match expected state | `reset_verification.json` |
| PH8-007 | Protocol counters | TCP, UDP, ICMP, and SALR counters increment correctly | state exports |
| PH8-008 | R=99 boundary | one SALR admit; final attack budget 0 | counters/state/PCAP |
| PH8-009 | R=100 boundary | one SALR reject; final attack budget 100000 | counters/state/PCAP |
| PH8-010 | Timestamp correction | no repeated refill credit after rejection | canonical comparison |
| PH8-011 | Telemetry | schema valid; usable polling; no unresolved read failure | telemetry validation |
| PH8-012 | PCAP capture | required switch-interface PCAPs are nonempty | PCAP files |
| PH8-013 | Vanilla comparator | SALR routed without token-bucket registers | vanilla trial bundle |
| PH8-014 | Mixed trial | TCP, SALR, telemetry, counters, PCAPs all present | complete bundle |
| PH8-015 | Analysis integration | Phase 6 pipeline processes accepted trials | tables/reports |
| PH8-016 | Cleanup | no stale Mininet/BMv2 trial process | cleanup record |

## Boundary expectations

### R=99

```text
declared cost = 100000
admitted = 1
rejected = 0
final balance = 0
```

### R=100

```text
declared cost = 101000
admitted = 0
rejected = 1
final balance = 100000
```

## Timestamp-correction expectation

For repeated rejected packets, the stored timestamp must advance on every
packet. The canonical model must match:

- admissions;
- rejections;
- final budget.

The historical `implemented_phase2` model must not be selected as the final
expected model.

## Failure handling

1. Preserve the failed bundle and logs.
2. Mark the test `FAIL` in `PHASE8_TEST_RECORD.csv`.
3. Record the suspected cause.
4. Apply one documented corrective change.
5. Re-run static validation.
6. Re-run all tests affected by that change.
