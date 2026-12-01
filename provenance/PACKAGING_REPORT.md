# Packaging report

Source: `semantiguard_manuscript_AWS_Platform_FINAL.zip` (SHA-256 `3737aa0feabfdab9f39482550dfb25131e021e1008777bf49eb1fb7924b24af4`). The nested RAR was inspected with libarchive and selected files extracted. The source archive was not modified or embedded.

- 357 retained source files, with per-file origin and SHA-256 in `source_inventory.csv`.
- R3 original checksum review: 35 included entries match; one working Word document deliberately omitted; zero mismatches.
- Original Phase 8 package superseded by the AWS handoff version; original Phase 8 README, changelog and version retained in `phase8/` for context. Phase 9 overlay supersedes these three files in the experiment root.
- Exclusions: private key and infrastructure connection instructions; duplicate nested archives and original backups; raw runtime logs, large switch logs, raw Phase 8 captures, generated validation plots, cache files, redundant R1/R2 drafts and working Word documents. Selected earlier numerical sources and synthetic fixtures remain because they support provenance or tests.
- Credential screening: selected files scanned for common PEM private-key headers, AWS access-key patterns, GitHub tokens, common secret assignments, embedded HTTP credentials and EC2 SSH/SCP endpoint patterns; no matches in retained files. This is a pattern-based screen, not a guarantee that every possible secret or identifying detail is absent.
- Original Python files parsed with Python AST; original shell scripts passed `bash -n`. No original code executed, no switch compiled, no live experiments conducted.
- Complete final analysis code and raw production evidence not confirmed; repository is a release candidate for author review, not a certified complete replication deposit.

## Manuscript consistency note

Use the frozen exact values for contrast confidence intervals. The R20 Near contrast rounds to [-32.61, -30.40] pp, and R50 High rounds to [-31.86, -30.61] pp. The independently summarized retention intervals in `mixed_workload_summary.csv` differ slightly; they are not the frozen contrast intervals. Preserve both original files unchanged.
