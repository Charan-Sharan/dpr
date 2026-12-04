"""Isolated live experiments using the actual inquiry engine. No mock scores."""
import argparse, json, tempfile, time, hashlib
from pathlib import Path
from unittest.mock import patch
import core, scholarship, inquiry, providers
from evaluation.throttle import Throttle


MODES = ['single','independent','round_robin','dpr','no_aging','no_quota','no_priority','generic_roles']

def run_case(case, mode, repeat, budget, n, fault=False, throttle=None, checkpoint_path=None, provider=None, context_limit=12000, contribution_limit=None, output_scale=1):
    roles=list(inquiry.INTELLECTUAL_ROLES)[:n]
    if mode=='single': roles=roles[:1]
    policy={'mode':mode,'roles':roles, 'configured_agents':n, mode:True}
    with tempfile.TemporaryDirectory() as tmp, patch.object(core,'DB',Path(tmp)/'trial.sqlite3'):
        job=scholarship.create(case['prompt'],'discuss',distributed=True)
        job['evaluation']=policy
        job['call_limit']=budget
        job['contribution_limit']=min(contribution_limit or 30,budget)
        job['evaluation_output_scale']=output_scale
        job['timeout_seconds']=86400
        job['context_limit']=context_limit
        if checkpoint_path and checkpoint_path.exists():
            saved=json.loads(checkpoint_path.read_text())
            if saved.get("budget")!=budget: raise ValueError("Checkpoint budget mismatch")
            job=saved["job"]; job["status"]="queued"
            job["cooldowns"]={}
            if job["calls"]>=budget: raise ValueError("Attempt budget exhausted; use a new output directory and larger budget")
            inquiry.retry_failed_turns(job) if job.get("inquiry",{}).get("plan") else None
        job['excluded_agents']=[]
        # Same configured provider/model for all roles, including synthesis.
        provider=provider or providers.provider_order()[0]
        model=providers.model_for(provider)
        for a in job['agents'].values(): a.update(provider=provider,model=model)
        core.put('job',job)
        start=time.perf_counter()
        original=providers.complete
        injected=[]
        def transport(*args,**kwargs):
            if fault and not injected and not (checkpoint_path and checkpoint_path.exists()):
                injected.append(True)
                raise providers.ProviderError('Controlled evaluation failure',status=503)
            return throttle(original,*args,**kwargs) if throttle else original(*args,**kwargs)
        original_put=core.put
        def persist(kind,item,*args,**kwargs):
            value=original_put(kind,item,*args,**kwargs)
            if checkpoint_path and kind=="job" and item.get("id")==job["id"]:
                temp=checkpoint_path.with_suffix(".tmp");temp.write_text(json.dumps({"budget":budget,"job":item}));temp.replace(checkpoint_path)
            return value
        with patch.object(core,"put",side_effect=persist), patch.object(providers,'complete',side_effect=transport), patch.object(providers,'provider_order',return_value=[provider]):
            scholarship.execute(job['id'])
        if checkpoint_path:
            raw=core.get("job",job["id"]); tmpfile=checkpoint_path.with_suffix(".tmp");tmpfile.write_text(json.dumps({"budget":budget,"job":raw}));tmpfile.replace(checkpoint_path)
        result=scholarship.get(job['id'])
        result['metrics']=scholarship.execution_metrics(result['activity'])
        return {'case':case['id'],'mode':mode,'repeat':repeat,'agents':n,'active_opening_roles':len(roles),'budget':budget,'fault':fault,'injected':bool(injected),'wall_seconds':time.perf_counter()-start,'model':model,'provider':provider,'session':result}

def main():
    providers.load_env()
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True);p.add_argument('--modes',nargs='+',choices=MODES,default=['single','independent','round_robin','dpr']);p.add_argument('--repeats',type=int,default=1);p.add_argument('--budget',type=int,default=40);p.add_argument('--agents',type=int,choices=range(2,6),default=4);p.add_argument('--cases',nargs='+');p.add_argument('--fault',action='store_true');p.add_argument('--live',action='store_true');p.add_argument('--tpm',type=int,default=8000);p.add_argument('--rpm',type=int,default=30);a=p.parse_args()
    cases=json.loads(Path(__file__).with_name('benchmark.json').read_text());cases=[c for c in cases if not a.cases or c['id'] in a.cases]
    if not cases or a.repeats<1 or a.budget<a.agents+1: p.error('Invalid cases, repeats or budget')
    print(f'{len(cases)*len(a.modes)*a.repeats} trials; up to {len(cases)*len(a.modes)*a.repeats*a.budget} provider attempts')
    if not a.live: return
    if not providers.provider_order(): p.error('Configure provider credentials')
    throttle=Throttle(a.tpm,a.rpm)
    out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    for c in cases:
        for r in range(a.repeats):
            for m in a.modes:
                path=out/f"{c['id']}-{m}-{r}-{a.agents}-{int(a.fault)}.json"
                if path.exists():
                    previous=json.loads(path.read_text())
                    if previous['budget']!=a.budget: raise ValueError('Existing trial has a different budget; use a new output directory')
                    if previous["session"]["status"]=="completed": continue
                    if previous["session"].get("calls",0)>=a.budget:
                        print(path,"budget exhausted; use a new output directory",flush=True);continue
                record=run_case(c,m,r,a.budget,a.agents,a.fault,throttle,path.with_suffix(".checkpoint"))
                record['benchmark_sha256']=hashlib.sha256(Path(__file__).with_name('benchmark.json').read_bytes()).hexdigest()
                temp=path.with_suffix('.tmp');temp.write_text(json.dumps(record,indent=2));temp.replace(path);print(path,record['session']['status'],flush=True)
if __name__=='__main__': main()
