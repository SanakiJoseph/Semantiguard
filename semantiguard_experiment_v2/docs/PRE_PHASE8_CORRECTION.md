# Pre-Phase 8 correctness correction

## Reason for the correction

Phase 6 identified a state-accounting defect in the Phase 2 guarded P4 program.
After a rejected packet, the program stored the refilled balance but preserved
the previous admitted-packet timestamp. A later packet could therefore receive
credit for elapsed time that had already contributed to the stored balance.

The affected pattern was:

```text
store refilled balance after rejection
retain older timestamp
calculate later refill from that older timestamp
```

This could over-credit repeated rejected packets whenever the refill rate was
nonzero. Single-packet cost and R=99/R=100 boundary trials were not affected,
but refill, burst, pulse, and mixed-traffic trials could be affected.

## Applied correction

`p4/main_guarded.p4` now advances `MyIngress.t_last` after **every processed
packet**, whether admitted or rejected:

```text
available_budget = min(B_MAX, old_budget + refill_rate × elapsed_time)

if available_budget >= packet_cost:
    next_budget = available_budget - packet_cost
    admit
else:
    next_budget = available_budget
    reject

b_curr[index] = next_budget
t_last[index] = current_timestamp
initialized[index] = 1
```

The runtime register name `t_last` is retained so that the Phase 1–6 runtime
interface remains stable. Its corrected semantic meaning is:

> last accounted packet timestamp

not “last admitted packet timestamp.”

## Scientific consequence

The canonical Phase 6 reference model is now the intended implementation model.
The `implemented_phase2` model remains available only for historical diagnosis
of older Phase 2–6 trial bundles.

## Required Phase 8 verification

A repeated-rejection test with a nonzero refill rate must demonstrate that:

1. each packet receives refill only for the time since the immediately preceding
   processed packet;
2. rejected packets preserve the correctly refilled balance;
3. the timestamp advances on rejection;
4. the canonical model agrees with observed counters and final budget.

No Phase 9 burst, refill, pulse, or mixed result is acceptable until this test
passes.
