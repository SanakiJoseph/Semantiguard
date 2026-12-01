#!/usr/bin/env python3
"""Generate deterministic, randomized-order Phase 9 pilot or production matrices."""
from __future__ import annotations
import argparse, csv, hashlib, json, random
from collections import Counter
from pathlib import Path
from typing import Any
import yaml

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = ROOT / "phase9" / "phase9_config.yaml"
FIELDS = [
    "sequence","stage","campaign_id","suite","trial_id","variant","traffic",
    "R","refill_regime","r_rate","legitimate_r_rate","salr_mode","count","duration_seconds",
    "interval_seconds","rate_pps","burst_size","gap_seconds","udp_bandwidth",
    "repetition","warmup_seconds","tail_seconds","attack_delay_seconds",
    "telemetry_interval_seconds","telemetry_duration_seconds","pair_id","pair_order","primary_outcome","rationale"
]

def load_yaml(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as h:
        return yaml.safe_load(h)

def digest(path: Path) -> str:
    h=hashlib.sha256(); h.update(path.read_bytes()); return h.hexdigest()

def refill_values(cfg: dict[str, Any], calibration: Path|None, allow_nominal: bool) -> tuple[dict[int,dict[str,int]],str]:
    nominal={int(k):{n:int(v) for n,v in vals.items()} for k,vals in cfg["refill_design"]["nominal_values_at_1000_pps"].items()}
    if calibration and calibration.is_file():
        payload=load_yaml(calibration)
        if payload.get("approved") is True:
            values={int(k):{n:int(v) for n,v in item["recommended_r_rate"].items()} for k,item in payload["complexities"].items()}
            return values, f"calibrated:{calibration}:{digest(calibration)}"
    if allow_nominal:
        return nominal, "nominal_preview"
    raise SystemExit("Approved refill calibration is required for a production matrix.")

def row(**kwargs: Any) -> dict[str, Any]:
    result={k:"" for k in FIELDS}; result.update(kwargs); return result

def alternating_pair(rep:int, guarded:dict[str,Any], vanilla:dict[str,Any]) -> list[dict[str,Any]]:
    return [guarded,vanilla] if rep%2 else [vanilla,guarded]

def baseline_rows(cfg:dict[str,Any], stage:str, campaign:str, reps:int) -> list[dict[str,Any]]:
    f=cfg["fixed_parameters"]; p=cfg["trial_parameters"]["baselines"]; rows=[]
    for rep in range(1,reps+1):
        for proto,traffic in [("PING","ping"),("TCP","tcp_iperf"),("UDP","udp_iperf")]:
            pair=f"{stage}:{proto}:REP{rep:02d}"
            common=dict(stage=stage,campaign_id=campaign,suite="baselines",traffic=traffic,
                        R="",refill_regime="benign",salr_mode="standard",repetition=rep,
                        warmup_seconds=f["warmup_seconds"],tail_seconds=f["tail_seconds"],
                        attack_delay_seconds=0,telemetry_interval_seconds=f["telemetry_interval_seconds"],telemetry_duration_seconds="",
                        pair_id=pair,primary_outcome="benign overhead and false drops",
                        rationale="Paired guarded-versus-vanilla benign control")
            if traffic=="ping": common.update(count=p["ping_count"],duration_seconds=float(p["ping_count"])*float(p["ping_interval_seconds"]),telemetry_duration_seconds=float(f["warmup_seconds"])+float(p["ping_count"])*float(p["ping_interval_seconds"])+float(f["tail_seconds"])+2,interval_seconds=p["ping_interval_seconds"],rate_pps="",burst_size=50,gap_seconds=0.5,udp_bandwidth=f["udp_bandwidth"])
            elif traffic=="tcp_iperf": common.update(count=1,duration_seconds=p["tcp_duration_seconds"],telemetry_duration_seconds=float(f["warmup_seconds"])+float(p["tcp_duration_seconds"])+float(f["tail_seconds"])+2,interval_seconds=0,rate_pps="",burst_size=50,gap_seconds=0.5,udp_bandwidth=f["udp_bandwidth"])
            else: common.update(count=1,duration_seconds=p["udp_duration_seconds"],telemetry_duration_seconds=float(f["warmup_seconds"])+float(p["udp_duration_seconds"])+float(f["tail_seconds"])+2,interval_seconds=0,rate_pps="",burst_size=50,gap_seconds=0.5,udp_bandwidth=f["udp_bandwidth"])
            g=row(**common,trial_id=f"{proto}_{campaign}_GUARDED_REP{rep:02d}",variant="guarded",r_rate=f["benign_guarded_refill_rate"],legitimate_r_rate=f["benign_guarded_refill_rate"],pair_order="guarded")
            v=row(**common,trial_id=f"{proto}_{campaign}_VANILLA_REP{rep:02d}",variant="vanilla",r_rate=0,legitimate_r_rate=0,pair_order="vanilla")
            rows.extend(alternating_pair(rep,g,v))
    return rows

def build_pilot(cfg:dict[str,Any]) -> tuple[list[dict[str,Any]],str]:
    campaign=cfg["campaign"]["pilot_id"]; f=cfg["fixed_parameters"]; rows=[]
    # Boundary smoke checks.
    for r in (99,100):
        rows.append(row(stage="pilot",campaign_id=campaign,suite="threshold",trial_id=f"THRESHOLD_{campaign}_R{r:03d}_REP01",variant="guarded",traffic="salr",R=r,refill_regime="zero",r_rate=0,legitimate_r_rate=f["benign_guarded_refill_rate"],salr_mode="standard",count=1,duration_seconds=0,interval_seconds=0,rate_pps="",burst_size=50,gap_seconds=0.5,udp_bandwidth=f["udp_bandwidth"],repetition=1,warmup_seconds=f["warmup_seconds"],tail_seconds=f["tail_seconds"],attack_delay_seconds=0,telemetry_interval_seconds=f["telemetry_interval_seconds"],telemetry_duration_seconds=10,pair_id="",pair_order="",primary_outcome="boundary decision",rationale="Pilot confirms R=99/R=100 after packaging"))
    rows.extend(baseline_rows(cfg,"pilot",campaign,1))
    cal=cfg["refill_design"]["calibration"]
    for rep in range(1,int(cal["repetitions"])+1):
        for r in cal["require_all_complexities"]:
            rows.append(row(stage="pilot",campaign_id=campaign,suite="calibration",trial_id=f"CALIB_{campaign}_R{int(r):03d}_REP{rep:02d}",variant="guarded",traffic="salr",R=int(r),refill_regime="zero",r_rate=0,legitimate_r_rate=f["benign_guarded_refill_rate"],salr_mode="rate-controlled",count=cal["packet_count"],duration_seconds=0,interval_seconds=0,rate_pps=f["target_attack_rate_pps"],burst_size=50,gap_seconds=0.5,udp_bandwidth=f["udp_bandwidth"],repetition=rep,warmup_seconds=f["warmup_seconds"],tail_seconds=f["tail_seconds"],attack_delay_seconds=0,telemetry_interval_seconds=f["telemetry_interval_seconds"],telemetry_duration_seconds=10,pair_id="",pair_order="",primary_outcome="achieved SALR packet rate",rationale="Derive target-specific r_rate from achieved userspace/PCAP rate"))
    # One central paired mixed pilot using nominal near rate; production is blocked until calibrated.
    near=int(cfg["refill_design"]["nominal_values_at_1000_pps"][50]["near"])
    common=dict(stage="pilot",campaign_id=campaign,suite="mixed",traffic="mixed",R=50,salr_mode="rate-controlled",count=cfg["trial_parameters"]["mixed"]["count"],duration_seconds=f["performance_duration_seconds"],interval_seconds=0,rate_pps=f["target_attack_rate_pps"],burst_size=50,gap_seconds=0.5,udp_bandwidth=f["udp_bandwidth"],repetition=1,warmup_seconds=f["warmup_seconds"],tail_seconds=f["tail_seconds"],attack_delay_seconds=f["attack_delay_seconds"],telemetry_interval_seconds=f["telemetry_interval_seconds"],telemetry_duration_seconds=float(f["warmup_seconds"])+float(f["performance_duration_seconds"])+float(f["tail_seconds"])+float(f["attack_delay_seconds"])+2,pair_id="pilot:mixed:R50:REP01",primary_outcome="TCP retention under SALR",rationale="End-to-end pilot of paired comparator")
    v=row(**common,trial_id=f"MIX_{campaign}_R050_VANILLA_REP01",variant="vanilla",refill_regime="vanilla",r_rate=0,legitimate_r_rate=0,pair_order="vanilla")
    g=row(**common,trial_id=f"MIX_{campaign}_R050_NEAR_GUARDED_REP01",variant="guarded",refill_regime="near",r_rate=near,legitimate_r_rate=f["benign_guarded_refill_rate"],pair_order="guarded")
    rows.extend([v,g])
    return rows,"nominal_pilot"

def shuffled(values:list[int],seed:int)->list[int]:
    out=list(values); random.Random(seed).shuffle(out); return out

def build_production(cfg:dict[str,Any], values:dict[int,dict[str,int]], source:str) -> list[dict[str,Any]]:
    campaign=cfg["campaign"]["production_id"]; f=cfg["fixed_parameters"]; p=cfg["trial_parameters"]; reps=cfg["repetitions"]; seed=int(cfg["campaign"]["randomization_seed"]); rows=[]
    common_salr=dict(stage="production",campaign_id=campaign,variant="guarded",traffic="salr",legitimate_r_rate=f["benign_guarded_refill_rate"],duration_seconds=0,udp_bandwidth=f["udp_bandwidth"],warmup_seconds=f["warmup_seconds"],tail_seconds=f["tail_seconds"],attack_delay_seconds=0,telemetry_interval_seconds=f["telemetry_interval_seconds"],pair_id="",pair_order="")
    for rep in range(1,int(reps["cost_sweep"])+1):
        for r in shuffled([int(x) for x in cfg["complexity_values"]["cost_sweep"]],seed+1000+rep):
            rows.append(row(**common_salr,suite="cost_sweep",trial_id=f"COST_{campaign}_R{r:03d}_REP{rep:02d}",R=r,refill_regime="zero",r_rate=0,salr_mode=p["cost_sweep"]["salr_mode"],count=p["cost_sweep"]["count"],interval_seconds=p["cost_sweep"]["interval_seconds"],rate_pps="",burst_size=50,gap_seconds=0.5,repetition=rep,telemetry_duration_seconds=10,primary_outcome="declared-cost response",rationale="Broad deterministic cost characterization"))
    for rep in range(1,int(reps["threshold"])+1):
        for r in shuffled([int(x) for x in cfg["complexity_values"]["threshold"]],seed+2000+rep):
            rows.append(row(**common_salr,suite="threshold",trial_id=f"THRESHOLD_{campaign}_R{r:03d}_REP{rep:02d}",R=r,refill_regime="zero",r_rate=0,salr_mode=p["threshold"]["salr_mode"],count=p["threshold"]["count"],interval_seconds=p["threshold"]["interval_seconds"],rate_pps="",burst_size=50,gap_seconds=0.5,repetition=rep,telemetry_duration_seconds=10,primary_outcome="R=99/R=100 admission boundary",rationale="Dense boundary verification"))
    rows.extend(baseline_rows(cfg,"production",campaign,int(reps["baselines"])))
    for rep in range(1,int(reps["dynamic_refill"])+1):
        combos=[(int(r),reg) for r in cfg["complexity_values"]["dynamic_refill"] for reg in p["dynamic_refill"]["regimes"]]
        random.Random(seed+3000+rep).shuffle(combos)
        for r,reg in combos:
            rows.append(row(**common_salr,suite="dynamic_refill",trial_id=f"BURST_{campaign}_R{r:03d}_{reg.upper()}_REP{rep:02d}",R=r,refill_regime=reg,r_rate=values[r][reg],salr_mode=p["dynamic_refill"]["salr_mode"],count=p["dynamic_refill"]["count"],interval_seconds=0,rate_pps=p["dynamic_refill"]["rate_pps"],burst_size=50,gap_seconds=0.5,repetition=rep,telemetry_duration_seconds=float(f["warmup_seconds"])+float(p["dynamic_refill"]["count"])/float(p["dynamic_refill"]["rate_pps"])+float(f["tail_seconds"])+2,primary_outcome="SALR rejection proportion",rationale="Controlled offered rate crossed with zero/low/near/high refill"))
    r=int(cfg["complexity_values"]["pulse_recovery"]); reg=p["pulse_recovery"]["refill_regime"]
    for rep in range(1,int(reps["pulse_recovery"])+1):
        gaps=[float(x) for x in p["pulse_recovery"]["gap_seconds"]]; random.Random(seed+4000+rep).shuffle(gaps)
        for gap in gaps:
            tag=f"{int(round(gap*1000)):04d}MS"
            rows.append(row(**common_salr,suite="pulse_recovery",trial_id=f"PULSE_{campaign}_R{r:03d}_{reg.upper()}_GAP{tag}_REP{rep:02d}",R=r,refill_regime=reg,r_rate=values[r][reg],salr_mode=p["pulse_recovery"]["salr_mode"],count=p["pulse_recovery"]["count"],interval_seconds=0,rate_pps="",burst_size=p["pulse_recovery"]["burst_size"],gap_seconds=gap,repetition=rep,telemetry_duration_seconds=float(f["warmup_seconds"])+((int(p["pulse_recovery"]["count"])+int(p["pulse_recovery"]["burst_size"])-1)//int(p["pulse_recovery"]["burst_size"])-1)*gap+float(f["tail_seconds"])+3,primary_outcome="post-gap recovery",rationale="Tests lazy refill recovery across short/medium/long gaps"))
    def mixed_set(r:int,guarded_regs:list[str],rep:int)->list[dict[str,Any]]:
        pair=f"production:mixed:R{r}:REP{rep:02d}"; common=dict(stage="production",campaign_id=campaign,suite="mixed",traffic="mixed",R=r,salr_mode=p["mixed"]["salr_mode"],count=p["mixed"]["count"],duration_seconds=p["mixed"]["duration_seconds"],interval_seconds=0,rate_pps=p["mixed"]["rate_pps"],burst_size=50,gap_seconds=0.5,udp_bandwidth=f["udp_bandwidth"],repetition=rep,warmup_seconds=f["warmup_seconds"],tail_seconds=f["tail_seconds"],attack_delay_seconds=p["mixed"]["attack_delay_seconds"],telemetry_interval_seconds=f["telemetry_interval_seconds"],telemetry_duration_seconds=float(f["warmup_seconds"])+float(p["mixed"]["duration_seconds"])+float(f["tail_seconds"])+float(p["mixed"]["attack_delay_seconds"])+2,pair_id=pair,primary_outcome="legitimate TCP throughput retention",rationale="Paired guarded-versus-vanilla mixed traffic")
        items=[]
        if p["mixed"]["include_vanilla"]:
            items.append(row(**common,trial_id=f"MIX_{campaign}_R{r:03d}_VANILLA_REP{rep:02d}",variant="vanilla",refill_regime="vanilla",r_rate=0,legitimate_r_rate=0,pair_order="vanilla"))
        for rg in guarded_regs:
            items.append(row(**common,trial_id=f"MIX_{campaign}_R{r:03d}_{rg.upper()}_GUARDED_REP{rep:02d}",variant="guarded",refill_regime=rg,r_rate=values[r][rg],legitimate_r_rate=f["benign_guarded_refill_rate"],pair_order=f"guarded_{rg}"))
        return items if rep%2 else list(reversed(items))
    for rep in range(1,int(reps["mixed"])+1):
        rows.extend(mixed_set(int(cfg["complexity_values"]["mixed_central"]),list(p["mixed"]["central_guarded_regimes"]),rep))
        for r in cfg["complexity_values"]["mixed_edges"]:
            rows.extend(mixed_set(int(r),list(p["mixed"]["edge_guarded_regimes"]),rep))
    return rows

def main()->int:
    ap=argparse.ArgumentParser(); ap.add_argument("--stage",choices=["pilot","production"],required=True); ap.add_argument("--config",type=Path,default=DEFAULT_CONFIG); ap.add_argument("--output",type=Path,required=True); ap.add_argument("--calibration",type=Path,default=None); ap.add_argument("--allow-nominal",action="store_true"); args=ap.parse_args()
    cfg=load_yaml(args.config)
    if args.stage=="pilot": rows,source=build_pilot(cfg)
    else:
        values,source=refill_values(cfg,args.calibration,args.allow_nominal); rows=build_production(cfg,values,source)
    ids=[r["trial_id"] for r in rows]
    if len(ids)!=len(set(ids)): raise SystemExit("Duplicate trial IDs generated")
    args.output.parent.mkdir(parents=True,exist_ok=True)
    for i,r in enumerate(rows,1): r["sequence"]=i
    with args.output.open("w",newline="",encoding="utf-8") as h:
        w=csv.DictWriter(h,fieldnames=FIELDS); w.writeheader(); w.writerows(rows)
    summary={"schema_version":1,"stage":args.stage,"trials":len(rows),"suite_counts":dict(Counter(r["suite"] for r in rows)),"calibration_source":source,"matrix":str(args.output),"matrix_sha256":digest(args.output),"config_sha256":digest(args.config)}
    args.output.with_suffix(".summary.json").write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps(summary,indent=2,sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
