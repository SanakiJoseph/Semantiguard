#!/usr/bin/env python3
"""Execute an isolated, resumable Phase 9 pilot or production campaign."""
from __future__ import annotations
import argparse, csv, json, os, shutil, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import yaml
ROOT=Path(__file__).resolve().parents[1]

def load_yaml(p:Path)->dict[str,Any]:
    with p.open(encoding="utf-8") as h:return yaml.safe_load(h)

def check_phase8(cfg:dict[str,Any])->None:
    p=ROOT/cfg["campaign"]["phase8_summary"]
    if not p.is_file(): raise SystemExit(f"Phase 8 summary missing: {p}")
    data=json.loads(p.read_text(encoding="utf-8"))
    if data.get("phase8_pass") is not True or data.get("phase9_authorized") is not True or data.get("status_counts")!={"PASS":16}: raise SystemExit("Phase 8 gate is not satisfied")

def approved_calibration(path:Path)->bool:
    return path.is_file() and load_yaml(path).get("approved") is True

def archive_failed(path:Path,failed_root:Path)->Path:
    failed_root.mkdir(parents=True,exist_ok=True); n=1
    while True:
        target=failed_root/f"{path.name}_ATTEMPT{n:02d}"
        if not target.exists(): shutil.move(str(path),str(target)); return target
        n+=1

def main()->int:
    ap=argparse.ArgumentParser(); ap.add_argument("--stage",choices=["pilot","production"],required=True); ap.add_argument("--suite",default="all"); ap.add_argument("--config",type=Path,default=ROOT/"phase9/phase9_config.yaml"); ap.add_argument("--matrix",type=Path,default=None); ap.add_argument("--resume",action="store_true"); ap.add_argument("--dry-run",action="store_true"); ap.add_argument("--continue-on-failure",action="store_true"); ap.add_argument("--compile-every-trial",action="store_true"); ap.add_argument("--start-repetition",type=int,default=1); ap.add_argument("--end-repetition",type=int,default=10**9); ap.add_argument("--max-trials",type=int,default=0); args=ap.parse_args()
    cfg=load_yaml(args.config); check_phase8(cfg); paths=cfg["paths"]
    calibration=ROOT/paths["calibration_file"]
    if args.stage=="production" and not approved_calibration(calibration): raise SystemExit(f"Production requires approved calibration: {calibration}")
    matrix=args.matrix or ROOT/(paths["pilot_matrix"] if args.stage=="pilot" else paths["production_matrix"])
    if not matrix.is_file():
        cmd=[sys.executable,str(ROOT/"phase9/generate_phase9_matrix.py"),"--stage",args.stage,"--config",str(args.config),"--output",str(matrix)]
        if args.stage=="production": cmd += ["--calibration",str(calibration)]
        subprocess.run(cmd,cwd=ROOT,check=True)
    rows=list(csv.DictReader(matrix.open(encoding="utf-8")))
    suites={r["suite"] for r in rows}
    if args.suite!="all" and args.suite not in suites: raise SystemExit(f"Unknown suite {args.suite}; choose from {sorted(suites)}")
    rows=[r for r in rows if (args.suite=="all" or r["suite"]==args.suite) and args.start_repetition<=int(r["repetition"])<=args.end_repetition]
    if args.max_trials>0: rows=rows[:args.max_trials]
    if not args.dry_run and os.geteuid()!=0: raise SystemExit("Run live Phase 9 with sudo -E; dry-run does not require root")
    outroot=ROOT/(paths["pilot_trials"] if args.stage=="pilot" else paths["production_trials"]); failed=ROOT/paths["failed_trials"]; logs=ROOT/paths["campaign_logs"]; outroot.mkdir(parents=True,exist_ok=True); logs.mkdir(parents=True,exist_ok=True)
    if args.stage=="production" and not args.dry_run:
        free=shutil.disk_usage(ROOT).free/(1024**3); required=float(cfg["campaign"]["minimum_free_disk_gib_production"])
        if free<required: raise SystemExit(f"Insufficient free disk: {free:.1f} GiB; require {required:.1f} GiB")
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'); log=logs/f"{args.stage}_{args.suite}_{stamp}.csv"
    fields=["sequence","trial_id","suite","variant","R","refill_regime","r_rate","repetition","status","exit_code","output_directory","started_utc","ended_utc","archived_failure"]
    compiled:set[str]=set(); failures=0; executed=0
    with log.open('w',newline='',encoding='utf-8') as h:
        w=csv.DictWriter(h,fieldnames=fields); w.writeheader(); h.flush()
        for current_index,r in enumerate(rows,1):
            trial_id=r['trial_id']; out=outroot/trial_id
            if out.exists() and (out/'COMPLETE').is_file() and args.resume:
                w.writerow({**{k:r.get(k,'') for k in fields},'status':'SKIPPED_COMPLETE','exit_code':0,'output_directory':out}); h.flush(); continue
            if out.exists():
                if args.resume and (out/'FAILED').exists(): archived=archive_failed(out,failed)
                else: raise SystemExit(f"Trial directory exists; use --resume after inspection: {out}")
            else: archived=''
            cmd=[str(ROOT/'phase9/run_trial_phase9.sh'),'--trial-id',trial_id,'--variant',r['variant'],'--traffic',r['traffic'],'--complexity',str(r['R'] or 0),'--refill-rate',str(r['r_rate'] or 0),'--legitimate-refill-rate',str(r['legitimate_r_rate'] or 0),'--count',str(r['count'] or 1),'--duration',str(r['duration_seconds'] or 0),'--interval',str(r['interval_seconds'] or 0),'--salr-mode',r['salr_mode'] or 'standard','--burst-size',str(r['burst_size'] or 50),'--gap-seconds',str(r['gap_seconds'] or 0.5),'--udp-bandwidth',r['udp_bandwidth'] or '10M','--repetition',str(r['repetition']),'--warmup-seconds',str(r['warmup_seconds']),'--tail-seconds',str(r['tail_seconds']),'--attack-delay',str(r['attack_delay_seconds'] or 0),'--telemetry-interval',str(r['telemetry_interval_seconds']),'--telemetry-duration',str(r['telemetry_duration_seconds'] or 10),'--output',str(out)]
            if r.get('rate_pps'): cmd += ['--rate-pps',str(r['rate_pps'])]
            if not args.compile_every_trial and r['variant'] in compiled: cmd.append('--skip-compile')
            if args.dry_run: cmd.append('--dry-run')
            started=datetime.now(timezone.utc).isoformat(); print(f"[{current_index}/{len(rows)} | matrix sequence {r['sequence']}] {' '.join(cmd)}",flush=True)
            rc=subprocess.run(cmd,cwd=ROOT).returncode; ended=datetime.now(timezone.utc).isoformat(); status='PASS' if rc==0 else 'FAIL'
            if rc==0: compiled.add(r['variant'])
            else:
                failures+=1
                if out.exists(): archived=archive_failed(out,failed)
            w.writerow({'sequence':r['sequence'],'trial_id':trial_id,'suite':r['suite'],'variant':r['variant'],'R':r['R'],'refill_regime':r['refill_regime'],'r_rate':r['r_rate'],'repetition':r['repetition'],'status':status,'exit_code':rc,'output_directory':out,'started_utc':started,'ended_utc':ended,'archived_failure':archived}); h.flush(); executed+=1
            if rc!=0 and not args.continue_on_failure: break
    summary={'schema_version':1,'stage':args.stage,'suite':args.suite,'matrix':str(matrix),'campaign_log':str(log),'selected_trials':len(rows),'executed':executed,'failures':failures,'completed_utc':datetime.now(timezone.utc).isoformat()}
    log.with_suffix('.summary.json').write_text(json.dumps(summary,indent=2,sort_keys=True)+'\n',encoding='utf-8'); print(json.dumps(summary,indent=2)); return 0 if failures==0 else 1
if __name__=='__main__': raise SystemExit(main())
