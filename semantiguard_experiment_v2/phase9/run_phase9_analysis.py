#!/usr/bin/env python3
"""Run isolated Phase 9 validation, summaries, PCAP model comparison, and statistics."""
from __future__ import annotations
import argparse, csv, subprocess, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; A=ROOT/'analysis'; P=ROOT/'phase9'

def run(script:Path,*args:str)->None:
    cmd=[sys.executable,str(script),*args]; print('$',' '.join(cmd)); subprocess.run(cmd,cwd=ROOT,check=True)

def main()->int:
    ap=argparse.ArgumentParser(); ap.add_argument('--stage',choices=['pilot','production'],default='production'); ap.add_argument('--skip-pcap-counts',action='store_true'); ap.add_argument('--allow-invalid',action='store_true'); args=ap.parse_args()
    trials=ROOT/f"results/phase9/{'pilot' if args.stage=='pilot' else 'trials'}"; out=ROOT/f"results/phase9/analysis/{args.stage}"; processed=out/'processed'; tables=out/'tables'; figures=out/'figures'; reports=out/'analysis_reports'
    for d in [processed,tables,figures,reports]:d.mkdir(parents=True,exist_ok=True)
    cfg=str(P/'analysis_config_phase9.yaml'); common=['--trials-dir',str(trials),'--output-dir',str(processed),'--analysis-config',cfg,'--include-incomplete'];
    if args.skip_pcap_counts:common.append('--skip-pcap-counts')
    run(A/'build_trial_manifest.py',*common)
    val=['--trials-dir',str(trials),'--processed-dir',str(processed),'--reports-dir',str(reports),'--analysis-config',cfg];
    if args.skip_pcap_counts:val.append('--skip-pcap-counts')
    run(P/'validate_phase9_results.py',*val)
    if not args.allow_invalid:
        rows=list(csv.DictReader((reports/'trial_validation_report.csv').open())); bad=[r['trial_id'] for r in rows if r['validation_status'] not in ('VALID','VALID_WITH_WARNING')]
        if bad: raise SystemExit('Invalid/incomplete Phase 9 trials: '+', '.join(bad[:20]))
        serious=[]
        for r in rows:
            warning_text=str(r.get('warnings',''))
            if any(code in warning_text for code in ('GENERATOR_COUNTER_DIFFERENCE','ATTACK_ACCOUNTING_MISMATCH','ATTACK_ROUTE_MISS')):
                serious.append(r['trial_id'])
        if serious: raise SystemExit('Publication-critical reconciliation warnings: '+', '.join(serious[:20]))
    manifest=str(processed/'validated_trial_manifest.csv')
    run(A/'summarize_trials.py','--manifest',manifest,'--tables-dir',str(tables),'--analysis-config',cfg)
    run(A/'analyze_baselines.py','--manifest',manifest,'--tables-dir',str(tables),'--analysis-config',cfg)
    run(A/'analyze_mixed_traffic.py','--manifest',manifest,'--tables-dir',str(tables),'--analysis-config',cfg)
    run(A/'generate_figures.py','--manifest',manifest,'--tables-dir',str(tables),'--figures-dir',str(figures),'--analysis-config',cfg)
    run(P/'phase9_reference_model.py','--manifest',manifest,'--output-dir',str(tables))
    run(P/'phase9_statistics.py','--manifest',manifest,'--tables-dir',str(tables))
    if args.stage=='production' and not args.allow_invalid:
        import json
        ready=json.loads((tables/'phase9_publication_readiness.json').read_text())
        if ready.get('publication_ready') is not True:
            raise SystemExit('Phase 9 production dataset is not publication-complete: '+json.dumps(ready,sort_keys=True))
    print(f'Phase 9 analysis complete: {out}'); return 0
if __name__=='__main__':raise SystemExit(main())
