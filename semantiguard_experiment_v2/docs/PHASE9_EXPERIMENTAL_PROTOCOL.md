# Phase 9 Experimental Protocol

## Purpose

Phase 9 supplies the real, publication-eligible evidence for SemantiGuard. Phase
8 established apparatus correctness; it must not be mixed with the Phase 9
performance dataset.

## Research questions

1. Does observed SALR admission follow the declared-cost boundary and canonical token-bucket model?
2. How do R and r_rate affect sustained SALR rejection?
3. What benign-path overhead is introduced by the guarded variant?
4. Under concurrent TCP and SALR traffic, how much legitimate throughput is retained relative to vanilla?

## R values

The broad sweep uses 19 values: 0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 95,
98, 99, 100, 101, 120, 150, 200, and 255. This covers low, medium, high,
near-boundary, and always-rejected costs. A dense threshold sweep uses every
integer from 95 through 102. Sustained and mixed experiments use R=20, 50, and
80 as low-, medium-, and high-cost admissible classes.

## r_rate and refill regimes

The register is measured in budget units per BMv2 microsecond. For an offered
rate lambda and cost C=1000(R+1), the equilibrium value is C×lambda/1,000,000.
The fixed target is 1000 packets/s. Zero, 0.5×, 1×, and 2× equilibrium regimes
are tested. Pilot observations replace nominal values before production.

## Per-source refill separation

In guarded mixed trials, the attack source h1 receives the experimental r_rate,
whereas the legitimate source h3 is fixed at 250 budget units per microsecond.
This prevents a zero or low attack-source refill condition from artificially
starving ordinary TCP traffic at a different source index. The Phase 9 trial
plan and initial-state evidence record both rates. Vanilla has no guarded
registers.

## Repetitions and order

Cost characterization uses three repetitions; the threshold uses five;
baselines, sustained refill, and primary mixed comparisons use ten. Pulse
recovery uses five. Guarded and vanilla conditions are paired by repetition and
run in alternating order. Other condition order is deterministically shuffled
with seed 20260805.

## Primary outcomes

SALR rejection proportion, legitimate TCP throughput retention, paired guarded
minus vanilla throughput, and legitimate false-drop proportion. Confidence
intervals use 5,000 bootstrap resamples for cells with at least five repetitions.

## Eligibility

A trial is eligible only when COMPLETE exists, FAILED is absent, telemetry is
valid with 100% required-row success, state and environment files are present,
all required PCAPs are nonempty, counters reconcile, and the generator completed.
Failed attempts are moved to results/phase9/failed and retained for audit.

## Interpretation limits

R is a declared processing-cost class, not measured ALU occupancy. Telemetry is
external polling. iperf3 and ping measure the EC2/Mininet/BMv2 end-to-end virtual
path, not hardware forwarding latency or ASIC line rate.
