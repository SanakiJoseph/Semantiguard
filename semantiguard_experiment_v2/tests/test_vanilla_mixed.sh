#!/usr/bin/env bash
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/phase8_common.sh"
DRY_RUN=0
[[ "${1:-}" == "--dry-run" ]] && DRY_RUN=1
phase8_init

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "Would run vanilla SALR and guarded mixed TCP+SALR integration trials."
  exit 0
fi

phase8_require_root
phase8_ensure_json guarded
phase8_ensure_json vanilla

phase8_run_trial --trial-id PHASE8_VANILLA_SALR --variant vanilla \
  --traffic salr --complexity 100 --refill-rate 0 --count 10
python3 "${SCRIPT_DIR}/phase8_assert.py" complete \
  --trial-dir "$(phase8_trial_dir PHASE8_VANILLA_SALR)"
python3 "${SCRIPT_DIR}/phase8_assert.py" counter \
  --trial-dir "$(phase8_trial_dir PHASE8_VANILLA_SALR)" \
  --host h1 --counter salr_admitted_packets --minimum 10
phase8_pass PH8-013 \
  "Vanilla P4 forwarded protocol-253 traffic and exposed the shared counter interface without guarded registers." \
  "results/trials/PHASE8_VANILLA_SALR"

phase8_run_trial --trial-id PHASE8_MIXED_GUARDED --variant guarded \
  --traffic mixed --complexity "$(phase8_cfg mixed.complexity)" \
  --refill-rate "$(phase8_cfg mixed.refill_rate)" \
  --salr-mode burst --count "$(phase8_cfg mixed.packet_count)" \
  --duration "$(phase8_cfg mixed.duration_seconds)" \
  --attack-delay "$(phase8_cfg mixed.attack_delay_seconds)"
MIXED="$(phase8_trial_dir PHASE8_MIXED_GUARDED)"
python3 "${SCRIPT_DIR}/phase8_assert.py" complete --trial-dir "$MIXED"
python3 "${SCRIPT_DIR}/phase8_assert.py" telemetry --trial-dir "$MIXED"
python3 "${SCRIPT_DIR}/phase8_assert.py" pcap --trial-dir "$MIXED"
phase8_nonempty "${MIXED}/traffic/iperf3_client.json"
phase8_nonempty "${MIXED}/traffic/mixed_salr_generator.json"

phase8_pass PH8-014 \
  "Guarded mixed trial produced complete TCP, SALR, telemetry, switch-state, and PCAP evidence." \
  "results/trials/PHASE8_MIXED_GUARDED"
