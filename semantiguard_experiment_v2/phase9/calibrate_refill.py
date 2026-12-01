#!/usr/bin/env python3
"""Derive target-specific SemantiGuard refill rates from Phase 9 pilot runs."""
from __future__ import annotations
import argparse, json, math, statistics, subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import yaml
ROOT=Path(__file__).resolve().parents[1]

def load(path:Path)->dict[str,Any]:
    with path.open(encoding="utf-8") as h: return yaml.safe_load(h)

def pcap_rate(path:Path)->float|None:
    if not path.is_file() or path.stat().st_size<=24: return None
    proc=subprocess.run(['tcpdump','-tt','-n','-r',str(path),'ip proto 253 and src host 10.0.1.1 and dst host 10.0.2.2'],text=True,capture_output=True)
    if proc.returncode!=0: return None
    values=[]
    for line in proc.stdout.splitlines():
        try: values.append(float(line.split()[0]))
        except (ValueError,IndexError): pass
    if len(values)<2 or values[-1]<=values[0]: return None
    return (len(values)-1)/(values[-1]-values[0])

def main()->int:
    ap=argparse.ArgumentParser(); ap.add_argument("--pilot-dir",type=Path,default=ROOT/"results/phase9/pilot"); ap.add_argument("--config",type=Path,default=ROOT/"phase9/phase9_config.yaml"); ap.add_argument("--output",type=Path,default=ROOT/"results/phase9/calibration/refill_overrides.yaml"); args=ap.parse_args()
    cfg=load(args.config); c=cfg["refill_design"]["calibration"]; target=float(cfg["fixed_parameters"]["target_attack_rate_pps"]); base=int(cfg["fixed_parameters"]["salr_base_cost"])
    required=[int(x) for x in c["require_all_complexities"]]; expected=int(c["repetitions"]); details={}; all_ok=True
    for r in required:
        rates=[]; trials=[]
        for d in sorted(args.pilot_dir.glob(f"CALIB_*_R{r:03d}_REP*")):
            if not (d/"COMPLETE").is_file(): continue
            logs=list((d/"traffic").glob("*salr*_generator.json")) or list((d/"traffic").glob("*_generator.json"))
            if not logs: continue
            payload=json.loads(logs[0].read_text(encoding="utf-8")); generator_rate=payload.get("results",{}).get("generator_submission_rate_pps")
            observed=pcap_rate(d/"pcap/s1-eth1.pcap")
            rate=observed if observed is not None else generator_rate
            if rate is not None and float(rate)>0: rates.append(float(rate)); trials.append(d.name)
        if len(rates)<expected:
            all_ok=False; details[str(r)]={"approved":False,"reason":f"Expected {expected} complete calibration trials; found {len(rates)}","trials":trials}; continue
        median=statistics.median(rates); mean=statistics.mean(rates); sd=statistics.stdev(rates) if len(rates)>1 else 0.0; cv=sd/mean*100 if mean else math.inf; error=abs(median-target)/target*100
        cost=base*(r+1); near=max(1,int(round(cost*median/1_000_000))); recommended={"zero":0,"low":max(1,int(math.floor(near*0.5))),"near":near,"high":max(near+1,int(round(near*2.0)))}
        ok=error<=float(c["maximum_rate_error_percent"]) and cv<=float(c["maximum_cv_percent"])
        all_ok &= ok
        details[str(r)]={"approved":ok,"trials":trials,"rates_pps":rates,"achieved_median_pps":median,"achieved_mean_pps":mean,"achieved_sd_pps":sd,"coefficient_of_variation_percent":cv,"target_error_percent":error,"declared_cost_per_packet":cost,"recommended_r_rate":recommended}
    payload={"schema_version":1,"generated_utc":datetime.now(timezone.utc).isoformat(),"approved":bool(all_ok),"target_rate_pps":target,"criteria":{"minimum_complete_trials_per_R":expected,"maximum_rate_error_percent":c["maximum_rate_error_percent"],"maximum_cv_percent":c["maximum_cv_percent"]},"formula":"r_rate = declared_cost_per_packet * achieved_median_ingress_pps / 1,000,000","timing_preference":"s1-eth1 ingress PCAP; generator rate only as fallback","complexities":details}
    args.output.parent.mkdir(parents=True,exist_ok=True); args.output.write_text(yaml.safe_dump(payload,sort_keys=False),encoding="utf-8")
    md=args.output.with_suffix('.md'); lines=["# Phase 9 Refill Calibration","",f"Approved: **{payload['approved']}**",f"Target rate: {target:.1f} packets/s","","| R | Median pps | CV % | Rate error % | zero | low | near | high | Approved |","|---:|---:|---:|---:|---:|---:|---:|---:|:---:|"]
    for r in required:
        x=details[str(r)]; rec=x.get('recommended_r_rate',{}); lines.append(f"| {r} | {x.get('achieved_median_pps','')} | {x.get('coefficient_of_variation_percent','')} | {x.get('target_error_percent','')} | {rec.get('zero','')} | {rec.get('low','')} | {rec.get('near','')} | {rec.get('high','')} | {x.get('approved',False)} |")
    md.write_text("\n".join(lines)+"\n",encoding="utf-8")
    print(yaml.safe_dump(payload,sort_keys=False)); return 0 if all_ok else 2
if __name__=="__main__": raise SystemExit(main())
