#!/usr/bin/env python3
"""PCAP-timed canonical and historical token-bucket reference models for Phase 9."""
from __future__ import annotations
import argparse, csv, json, subprocess
from pathlib import Path
from typing import Any
import pandas as pd
import yaml
ROOT=Path(__file__).resolve().parents[1]

def times(pcap:Path,src:str,dst:str)->list[float]:
    p=subprocess.run(['tcpdump','-tt','-n','-r',str(pcap),f'ip proto 253 and src host {src} and dst host {dst}'],text=True,capture_output=True)
    if p.returncode not in (0,): return []
    vals=[]
    for line in p.stdout.splitlines():
        try: vals.append(float(line.split()[0]))
        except (ValueError,IndexError): pass
    if not vals:return []
    base=vals[0]; return [x-base for x in vals]

def simulate(arrivals:list[float],R:int,rate:int,semantics:str,cap:int=100000,base:int=1000)->dict[str,Any]:
    cost=base*(R+1); budget=cap; ts=0; initialized=False; admitted=rejected=0; first=None
    for i,a in enumerate(arrivals,1):
        now=round(a*1_000_000)
        if not initialized: ts=now; initialized=True
        avail=min(cap,budget+max(now-ts,0)*rate)
        if avail>=cost: budget=avail-cost; admitted+=1; ts=now
        else: budget=avail; rejected+=1; first=first or i; ts=ts if semantics=='implemented_phase2' else now
    return {'predicted_admitted':admitted,'predicted_rejected':rejected,'predicted_final_budget':budget,'first_rejection_packet':first}

def main()->int:
    ap=argparse.ArgumentParser(); ap.add_argument('--manifest',type=Path,required=True); ap.add_argument('--output-dir',type=Path,required=True); ap.add_argument('--config',type=Path,default=ROOT/'phase9/phase9_config.yaml'); args=ap.parse_args()
    cfg=yaml.safe_load(args.config.read_text()); tol_us=float(cfg['fixed_parameters']['budget_clock_tolerance_microseconds']); src='10.0.1.1'; dst='10.0.2.2'; rows=[]
    manifest=pd.read_csv(args.manifest)
    eligible=manifest[manifest['eligible_for_analysis'].astype(str).str.lower().isin(['true','1','yes'])]
    for _,r in eligible.iterrows():
        if r.get('variant')!='guarded' or r.get('traffic_type') not in ('salr','mixed') or pd.isna(r.get('R')): continue
        trial=Path(str(r['trial_directory'])); arrivals=times(trial/'pcap/s1-eth1.pcap',src,dst)
        if not arrivals: continue
        R=int(r['R']); rate=int(r.get('refill_rate') or 0); obs_a=int(r.get('attack_salr_admitted') or 0); obs_d=int(r.get('attack_salr_dropped') or 0); obs_b=int(r.get('attack_final_budget') or 0)
        for semantics in ('canonical','implemented_phase2'):
            pred=simulate(arrivals,R,rate,semantics); err=obs_b-pred['predicted_final_budget']; equiv=None if rate==0 else abs(err)/rate
            count_match=(obs_a==pred['predicted_admitted'] and obs_d==pred['predicted_rejected']); budget_match=(err==0 if rate==0 else equiv<=tol_us)
            rows.append({'trial_id':r['trial_id'],'model_semantics':semantics,'R':R,'refill_rate':rate,'packets_from_pcap':len(arrivals),**pred,'observed_admitted':obs_a,'observed_rejected':obs_d,'observed_final_budget':obs_b,'admission_error':obs_a-pred['predicted_admitted'],'rejection_error':obs_d-pred['predicted_rejected'],'final_budget_error':err,'final_budget_absolute_error':abs(err),'budget_error_equivalent_microseconds':equiv,'count_exact_match':count_match,'budget_within_clock_tolerance':budget_match,'model_match':count_match and budget_match,'timing_source':'ingress_pcap'})
    args.output_dir.mkdir(parents=True,exist_ok=True); out=args.output_dir/'phase9_model_validation_by_trial.csv'; pd.DataFrame(rows).to_csv(out,index=False)
    frame=pd.DataFrame(rows); summary=[]
    if not frame.empty:
        for model,g in frame.groupby('model_semantics'):
            summary.append({'model_semantics':model,'trials':g['trial_id'].nunique(),'count_exact_rate':float(g['count_exact_match'].mean()),'model_match_rate':float(g['model_match'].mean()),'median_absolute_budget_error':float(g['final_budget_absolute_error'].median()),'median_budget_error_equivalent_microseconds':float(g['budget_error_equivalent_microseconds'].dropna().median()) if g['budget_error_equivalent_microseconds'].notna().any() else None})
    (args.output_dir/'phase9_model_validation_summary.json').write_text(json.dumps({'schema_version':1,'budget_clock_tolerance_microseconds':tol_us,'rows':summary},indent=2,sort_keys=True)+'\n')
    print(f'Phase 9 PCAP reference rows={len(rows)}'); return 0
if __name__=='__main__': raise SystemExit(main())
