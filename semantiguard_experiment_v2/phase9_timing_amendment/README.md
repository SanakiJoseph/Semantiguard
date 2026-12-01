# SemantiGuard Phase 9 Timing-Model Amendment

This amendment responds to the preplanned dynamic-refill repetition-1 checkpoint.
All 12 trials had exact PCAP/switch packet totals. Three near-threshold trials
showed small canonical PCAP-model admission differences of 4, 9 and 62 packets
out of 5,000. Exact Decimal timestamp conversion did not remove them, confirming
that Linux interface-PCAP timestamps are not exact observations of BMv2's
internal ingress timestamp clock.

The amendment:

1. preserves and hashes all 12 checkpoint bundles;
2. moves them to `results/phase9/model_checkpoint_dynamic_rep1/` so they are not
   silently mixed into confirmatory effectiveness estimates;
3. creates `phase9_production_matrix_1350_v2.csv` with dynamic repetitions 2-11,
   retaining 10 confirmatory repetitions per condition and 382 primary trials;
4. installs `phase9/phase9_model_sensitivity.py`;
5. freezes a documented validation rule before confirmatory dynamic data are run.

No P4 source, switch logic, packet generator, Phase 8 evidence, or completed
trial artifact is modified.

Run from the SemantiGuard project root:

```bash
python3 phase9_timing_amendment/apply_phase9_timing_model_amendment.py
```

Then validate the generated matrix and use it for all remaining production runs.
