#!/usr/bin/env python3
"""Publication-oriented Phase 9 summaries, paired effects, and bootstrap intervals."""
from __future__ import annotations
import argparse, json, re
from pathlib import Path
import numpy as np
import pandas as pd
import yaml
ROOT=Path(__file__).resolve().parents[1]

def boot(values:pd.Series,seed:int,n:int=5000)->tuple[float|None,float|None,float|None]:
    x=pd.to_numeric(values,errors='coerce').dropna().to_numpy(float)
    if len(x)==0:return None,None,None
    med=float(np.median(x))
    if len(x)<5:return med,None,None
    rng=np.random.default_rng(seed); sims=np.median(rng.choice(x,size=(n,len(x)),replace=True),axis=1)
    return med,float(np.quantile(sims,.025)),float(np.quantile(sims,.975))

def regimen(trial_id:str)->str:
    m=re.search(r'_(ZERO|LOW|NEAR|HIGH|VANILLA)_',trial_id.upper()); return m.group(1).lower() if m else ('benign' if any(x in trial_id for x in ['TCP_','UDP_','PING_']) else '')

def suite(trial_id:str)->str:
    u=trial_id.upper()
    return next((name for prefix,name in [('COST_','cost_sweep'),('THRESHOLD_','threshold'),('BURST_','dynamic_refill'),('PULSE_','pulse_recovery'),('MIX_','mixed'),('TCP_','baseline_tcp'),('UDP_','baseline_udp'),('PING_','baseline_ping')] if u.startswith(prefix)),'other')

def main()->int:
    ap=argparse.ArgumentParser(); ap.add_argument('--manifest',type=Path,required=True); ap.add_argument('--tables-dir',type=Path,required=True); ap.add_argument('--config',type=Path,default=ROOT/'phase9/phase9_config.yaml'); args=ap.parse_args()
    cfg=yaml.safe_load(args.config.read_text()); seed=int(cfg['campaign']['randomization_seed']); data=pd.read_csv(args.manifest); data=data[data['eligible_for_analysis'].astype(str).str.lower().isin(['true','1','yes'])].copy(); data['phase9_suite']=data['trial_id'].map(suite); data['refill_regime']=data['trial_id'].map(regimen)
    data['salr_total']=pd.to_numeric(data['attack_salr_admitted'],errors='coerce')+pd.to_numeric(data['attack_salr_dropped'],errors='coerce'); data['salr_rejection_proportion']=pd.to_numeric(data['attack_salr_dropped'],errors='coerce')/data['salr_total'].replace(0,np.nan)
    args.tables_dir.mkdir(parents=True,exist_ok=True); data.to_csv(args.tables_dir/'phase9_eligible_trials.csv',index=False)
    condition=[]
    groupcols=['phase9_suite','variant','R','refill_regime','refill_rate','traffic_type']
    for keys,g in data.groupby(groupcols,dropna=False):
        rec=dict(zip(groupcols,keys)); rec['valid_trials']=g['trial_id'].nunique()
        for metric in ['salr_rejection_proportion','iperf_receiver_bps','iperf_retransmits','iperf_loss_percent','iperf_jitter_ms','ping_loss_percent','ping_rtt_avg_ms','legitimate_dropped']:
            med,lo,hi=boot(g[metric],seed+len(condition)); rec[f'{metric}_median']=med; rec[f'{metric}_ci95_low']=lo; rec[f'{metric}_ci95_high']=hi
        condition.append(rec)
    pd.DataFrame(condition).to_csv(args.tables_dir/'phase9_condition_summary.csv',index=False)
    # Baseline paired differences.
    pairs=[]
    for traffic in ['tcp_iperf','udp_iperf','ping']:
        sub=data[data['traffic_type'].eq(traffic)]
        for rep,g in sub.groupby('repetition'):
            gd=g[g['variant'].eq('guarded')]; va=g[g['variant'].eq('vanilla')]
            if gd.empty or va.empty:continue
            metric='iperf_receiver_bps' if traffic!='ping' else 'ping_rtt_avg_ms'
            gv=pd.to_numeric(gd[metric],errors='coerce').iloc[0]; vv=pd.to_numeric(va[metric],errors='coerce').iloc[0]
            pairs.append({'traffic_type':traffic,'repetition':rep,'metric':metric,'guarded':gv,'vanilla':vv,'guarded_minus_vanilla':gv-vv,'guarded_over_vanilla_percent':gv/vv*100 if vv else None})
    pd.DataFrame(pairs).to_csv(args.tables_dir/'phase9_baseline_paired_effects.csv',index=False)
    # Mixed: each guarded regimen paired to the same R/repetition vanilla.
    mix=data[data['traffic_type'].eq('mixed')]; mixed=[]
    for (R,rep),g in mix.groupby(['R','repetition']):
        v=g[g['variant'].eq('vanilla')]
        if v.empty:continue
        vb=float(pd.to_numeric(v['iperf_receiver_bps'],errors='coerce').iloc[0])
        for _,q in g[g['variant'].eq('guarded')].iterrows():
            gb=float(q['iperf_receiver_bps']); mixed.append({'R':R,'repetition':rep,'refill_regime':q['refill_regime'],'r_rate':q['refill_rate'],'guarded_receiver_bps':gb,'vanilla_receiver_bps':vb,'guarded_minus_vanilla_bps':gb-vb,'guarded_over_vanilla_percent':gb/vb*100 if vb else None,'guarded_salr_rejection_proportion':q['salr_rejection_proportion'],'guarded_legitimate_dropped':q['legitimate_dropped']})
    mdf=pd.DataFrame(mixed); mdf.to_csv(args.tables_dir/'phase9_mixed_paired_effects.csv',index=False)
    msum=[]
    if not mdf.empty:
        for keys,g in mdf.groupby(['R','refill_regime','r_rate']):
            rec={'R':keys[0],'refill_regime':keys[1],'r_rate':keys[2],'paired_repetitions':len(g)}
            for metric in ['guarded_minus_vanilla_bps','guarded_over_vanilla_percent','guarded_salr_rejection_proportion']:
                med,lo,hi=boot(g[metric],seed+len(msum)+500); rec[f'{metric}_median']=med; rec[f'{metric}_ci95_low']=lo; rec[f'{metric}_ci95_high']=hi
            msum.append(rec)
    pd.DataFrame(msum).to_csv(args.tables_dir/'phase9_mixed_paired_summary.csv',index=False)
    suite_counts=data.groupby('phase9_suite')['trial_id'].nunique().to_dict()
    expected={'cost_sweep':57,'threshold':40,'baselines':60,'dynamic_refill':120,'pulse_recovery':15,'mixed':90}
    eligible_trials=int(data['trial_id'].nunique())
    publication_ready=(eligible_trials==382 and suite_counts==expected and len(pairs)==30 and len(mixed)==60)
    readiness={'schema_version':1,'eligible_trials':eligible_trials,'expected_eligible_trials':382,'suite_counts':suite_counts,'expected_suite_counts':expected,'minimum_repetitions_for_ci':cfg['publication_rules']['minimum_repetitions_for_confidence_intervals'],'baseline_pairs':len(pairs),'expected_baseline_pairs':30,'mixed_pairs':len(mixed),'expected_mixed_pairs':60,'publication_ready':publication_ready,'interpretation':'Bootstrap intervals are descriptive for repeated BMv2/Mininet trials. Paired effects use the same repetition index and alternating execution order.'}
    (args.tables_dir/'phase9_publication_readiness.json').write_text(json.dumps(readiness,indent=2,sort_keys=True)+'\n'); print(json.dumps(readiness,indent=2)); return 0
if __name__=='__main__':raise SystemExit(main())
