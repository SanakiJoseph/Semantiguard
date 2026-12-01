#!/usr/bin/env bash
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/../scripts/common.sh"
load_runtime_config
HOST=""
RATE=""
OUTPUT=""
usage(){ echo "Usage: $0 --host h1|h2|h3 --refill-rate N --output FILE"; }
while [[ $# -gt 0 ]]; do
  case "$1" in
    --host) HOST="$2"; shift 2 ;;
    --refill-rate) RATE="$2"; shift 2 ;;
    --output) OUTPUT="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) die "Unknown argument: $1" ;;
  esac
done
case "$HOST" in h1) IDX="$SG_H1_INDEX";; h2) IDX="$SG_H2_INDEX";; h3) IDX="$SG_H3_INDEX";; *) die "--host must be h1, h2, or h3";; esac
[[ "$RATE" =~ ^[0-9]+$ ]] || die "--refill-rate must be non-negative"
[[ -n "$OUTPUT" ]] || die "--output is required"
require_root
mkdir -p "$(dirname "$OUTPUT")"
COMMANDS="${OUTPUT%.json}.commands.txt"
RAW="${OUTPUT%.json}.raw.txt"
printf 'register_write %s %s %s\nregister_read %s %s\n' "$SG_REG_RATE" "$IDX" "$RATE" "$SG_REG_RATE" "$IDX" > "$COMMANDS"
cli_batch "$COMMANDS" "$RAW" "$(cli_executable)" "$(thrift_port)"
python3 - "$HOST" "$IDX" "$RATE" "$SG_REG_RATE" "$RAW" "$OUTPUT" <<'PY'
import json,re,sys
from datetime import datetime,timezone
from pathlib import Path
host,idx,rate,name,raw_path,out_path=sys.argv[1:]
raw=Path(raw_path).read_text(encoding='utf-8',errors='replace')
match=re.search(rf"{re.escape(name)}\s*\[\s*{idx}\s*\]\s*=\s*(\d+)",raw,re.I)
observed=int(match.group(1)) if match else None
result={'schema_version':1,'checked_utc':datetime.now(timezone.utc).isoformat(),'host':host,'register_index':int(idx),'runtime_register':name,'requested_refill_rate':int(rate),'observed_refill_rate':observed,'status':'PASS' if observed==int(rate) else 'FAIL'}
Path(out_path).write_text(json.dumps(result,indent=2,sort_keys=True)+'\n',encoding='utf-8')
if result['status']!='PASS': raise SystemExit(f"Refill override verification failed: expected {rate}, observed {observed}")
PY
echo "Phase 9 source refill override complete: $OUTPUT"
