#!/usr/bin/env python3
"""Static validation of Phase 9 configuration, matrices, isolation, and gate."""
from __future__ import annotations
import csv, json, subprocess, sys, tempfile
from collections import Counter
from pathlib import Path
import yaml
ROOT=Path(__file__).resolve().parents[1]

def main()->int:
    cfg=yaml.safe_load((ROOT/'phase9/phase9_config.yaml').read_text()); summary=json.loads((ROOT/cfg['campaign']['phase8_summary']).read_text()); assert summary['phase8_pass'] and summary['phase9_authorized'] and summary['status_counts']=={'PASS':16}
    assert cfg['paths']['pilot_trials']!=cfg['paths']['production_trials']; assert cfg['paths']['production_trials']!='results/trials'
    with tempfile.TemporaryDirectory() as td:
        p=Path(td); pilot=p/'pilot.csv'; prod=p/'prod.csv'
        subprocess.run([sys.executable,str(ROOT/'phase9/generate_phase9_matrix.py'),'--stage','pilot','--output',str(pilot)],cwd=ROOT,check=True)
        subprocess.run([sys.executable,str(ROOT/'phase9/generate_phase9_matrix.py'),'--stage','production','--output',str(prod),'--allow-nominal'],cwd=ROOT,check=True)
        pr=list(csv.DictReader(pilot.open())); rr=list(csv.DictReader(prod.open())); assert len(pr)==19,len(pr); assert len(rr)==382,len(rr); assert len({r['trial_id'] for r in rr})==382
        counts=Counter(r['suite'] for r in rr); expected={'cost_sweep':57,'threshold':40,'baselines':60,'dynamic_refill':120,'pulse_recovery':15,'mixed':90}; assert dict(counts)==expected,(counts,expected)
        # Ensure all three benign protocols have guarded and vanilla controls.
        for traffic in ('ping','tcp_iperf','udp_iperf'):
            variants={r['variant'] for r in rr if r['suite']=='baselines' and r['traffic']==traffic}; assert variants=={'guarded','vanilla'},(traffic,variants)
        # Verify nominal formula values.
        for R in (20,50,80):
            near=round(1000*(R+1)*1000/1_000_000); assert int(cfg['refill_design']['nominal_values_at_1000_pps'][R]['near'])==near
    report={'schema_version':1,'phase8_gate':True,'pilot_trials':19,'production_trials':382,'suite_counts':expected,'separate_trial_roots':True,'baseline_controls_complete':True,'refill_formula_verified':True,'status':'PASS'}
    out=ROOT/'results/phase9/design/phase9_design_validation.json'; out.parent.mkdir(parents=True,exist_ok=True); out.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n'); print(json.dumps(report,indent=2)); return 0
if __name__=='__main__':raise SystemExit(main())
