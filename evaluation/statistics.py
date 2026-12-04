"""Paired task-level bootstrap differences; descriptive exploratory intervals."""
import argparse,csv,json,random
from collections import defaultdict
from statistics import mean

def compare(rows,metric,baseline,proposed='dpr',seed=42):
    groups=defaultdict(list)
    for r in rows:
        if r.get(metric) not in ('',None) and r['mode'] in (baseline,proposed):
            groups[(r['case'],r['mode'],r.get('agents'),r.get('fault'),r.get('provider'),r.get('model'))].append(float(r[metric]))
    strata=sorted({k[2:] for k in groups},key=str);result=[]
    for n,f,provider,model in strata:
        cases=sorted({k[0] for k in groups if k[2:]==(n,f,provider,model)});diff=[mean(groups[c,proposed,n,f,provider,model])-mean(groups[c,baseline,n,f,provider,model]) for c in cases if (c,proposed,n,f,provider,model) in groups and (c,baseline,n,f,provider,model) in groups]
        if not diff:continue
        rng=random.Random(seed);samples=sorted(mean(rng.choices(diff,k=len(diff))) for _ in range(5000)) if len(diff)>1 else []
        result.append(dict(metric=metric,baseline=baseline,agents=n,fault=f,provider=provider,model=model,paired_tasks=len(diff),mean_difference=mean(diff),bootstrap_95=[samples[125],samples[4874]] if samples else None))
    return result
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('csv');p.add_argument('--metric',default='RG');p.add_argument('--baseline',default='round_robin');a=p.parse_args();print(json.dumps(compare(list(csv.DictReader(open(a.csv))),a.metric,a.baseline),indent=2))
