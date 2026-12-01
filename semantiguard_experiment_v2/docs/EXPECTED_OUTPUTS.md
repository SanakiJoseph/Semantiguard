# Expected outputs

## Successful single trial

```text
results/trials/<trial-id>/
├── COMPLETE
├── trial_plan.json
├── metadata.json
├── telemetry.csv
├── telemetry_summary.json
├── telemetry_validation.json
├── environment/
│   └── environment_summary.json
├── state/
│   ├── reset_commands.txt
│   ├── reset_cli_output.txt
│   ├── reset_verification.json
│   ├── initial_state_raw.txt
│   ├── initial_state.json
│   ├── final_state_raw.txt
│   └── final_state.json
├── traffic/
├── pcap/
│   ├── s1-eth1.pcap
│   ├── s1-eth2.pcap
│   └── s1-eth3.pcap
└── logs/
```

A failed trial contains `FAILED`, not `COMPLETE`.

## Analysis outputs

```text
results/
├── processed/
│   ├── trial_manifest.csv
│   ├── validated_trial_manifest.csv
│   ├── reference_model_packet_results.csv
│   └── reference_model_trial_results.csv
├── analysis_reports/
│   ├── trial_validation_report.csv
│   └── trial_validation_report.json
├── tables/
│   ├── model_validation_by_trial.csv
│   ├── model_validation_summary.csv
│   ├── trial_summary.csv
│   ├── tcp_baseline_summary.csv
│   ├── udp_baseline_summary.csv
│   ├── icmp_baseline_summary.csv
│   └── mixed_tcp_summary.csv
└── figures/
```

Some tables or figures may be empty or skipped when the required valid trials do
not yet exist. A skipped output is preferable to fabricating a value.

## Minimum acceptance evidence

A Phase 9 trial is publishable only when:

- it has a `COMPLETE` marker;
- telemetry validation passes;
- initial and final state exist;
- relevant traffic evidence exists;
- required PCAPs exist and are nonempty;
- the analysis validator marks it eligible;
- the source and configuration hashes are recorded.
