#!/usr/bin/env bash
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/phase8_common.sh"
DRY_RUN=0
[[ "${1:-}" == "--dry-run" ]] && DRY_RUN=1
phase8_init

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "Would execute controlled TCP, UDP, ICMP, and SALR trials and assert counter increments."
  exit 0
fi

phase8_require_root
phase8_ensure_json guarded
COUNT="$(phase8_cfg protocol_counter.packet_count)"
INTERVAL="$(phase8_cfg protocol_counter.interval_seconds)"

phase8_run_trial --trial-id PHASE8_TCP_COUNTER --variant guarded \
  --traffic tcp_syn --count "$COUNT" --interval "$INTERVAL" --refill-rate 0
python3 "${SCRIPT_DIR}/phase8_assert.py" counter \
  --trial-dir "$(phase8_trial_dir PHASE8_TCP_COUNTER)" \
  --host h3 --counter tcp_packets --minimum "$COUNT"

phase8_run_trial --trial-id PHASE8_UDP_COUNTER --variant guarded \
  --traffic udp --count "$COUNT" --interval "$INTERVAL" --refill-rate 0
python3 "${SCRIPT_DIR}/phase8_assert.py" counter \
  --trial-dir "$(phase8_trial_dir PHASE8_UDP_COUNTER)" \
  --host h3 --counter udp_packets --minimum "$COUNT"

phase8_run_trial --trial-id PHASE8_ICMP_COUNTER --variant guarded \
  --traffic ping --count "$COUNT" --interval 0.2 --refill-rate 0
python3 "${SCRIPT_DIR}/phase8_assert.py" counter \
  --trial-dir "$(phase8_trial_dir PHASE8_ICMP_COUNTER)" \
  --host h3 --counter icmp_packets --minimum "$COUNT"

phase8_run_trial --trial-id PHASE8_SALR_COUNTER --variant guarded \
  --traffic salr --complexity 20 --count 1 --refill-rate 0
python3 "${SCRIPT_DIR}/phase8_assert.py" counter \
  --trial-dir "$(phase8_trial_dir PHASE8_SALR_COUNTER)" \
  --host h1 --counter salr_packets --minimum 1

phase8_pass PH8-007 \
  "TCP, UDP, ICMP, and SALR traffic incremented their expected per-source counters." \
  "results/trials/PHASE8_TCP_COUNTER; results/trials/PHASE8_UDP_COUNTER; results/trials/PHASE8_ICMP_COUNTER; results/trials/PHASE8_SALR_COUNTER"
