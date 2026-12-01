# Stage 3C4A-FIG-RGB Caption Bank

## Main manuscript
Figure 1. SemantiGuard logical architecture and enforcement workflow. The diagram shows logical processing only and does not imply physical ASIC stage allocation or measured ALU occupancy.

Figure 2. Declared cost across tested complexity values. SALR cost follows C(R)=1000(R+1); the dashed line marks the 100,000-unit full-bucket capacity.

Figure 3. Full-bucket debit and retained budget across tested complexity values. Admitted packets debit their assigned declared cost; packets whose assigned cost exceeds the full bucket are rejected without overdrawing the balance.

Figure 4. Replicated SALR admission boundary across R=95–102. Each threshold level contains five repetitions. Admission was 100% for R=95–99 and 0% for R=100–102. The registered R99−R100 effect was +100 percentage points (95% CI [100,100]; Holm-adjusted p=.0625).

Figure 5. Matched benign TCP receiver throughput under vanilla and guarded forwarding. Lines connect the ten registered matched repetitions. The median guarded−vanilla effect was −17.54 Mbps (95% CI [−17.65,−16.54]; Holm-adjusted p=.0137).

Figures 6–8. Dynamic-refill SALR drop outcomes at R=20, R=50, and R=80, respectively. Individual symbols show ten trials per refill regime and horizontal estimates show medians with frozen R1 confidence intervals. Low, Near, and High versus Zero contrasts are based on the frozen R1 Holm-adjusted inference.

Figure 9. Legitimate TCP throughput retention under mixed workloads. Sixty matched guarded-versus-vanilla comparisons are shown across six guarded conditions; the dashed line denotes 100% matched-vanilla throughput.

Figure 10. Robustness of key percentage-point effects across analysis populations. Primary, generator-clean, and VALID-only estimates are shown where estimable. Filled symbols denote Holm-adjusted p<.05; crosses denote prespecified suppressed contrasts, which are not estimable rather than null.

## Supplementary
Figure S1. Matched benign TCP retransmissions under vanilla and guarded forwarding.
Figure S2. Guarded−vanilla legitimate-drop effects under benign baselines.
Figure S3. Event-aligned pulse-recovery outcomes.
Figure S4. Reference-model sensitivity, reproduced from the certified R1 figure and flattened to strict RGB.
Figure S5. Requested, achieved generator, and switch-accounted SALR rates.
