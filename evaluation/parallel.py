"""Process-isolated research trials, with a shared rate gate per provider."""
import argparse, concurrent.futures as cf, hashlib, json, multiprocessing as mp, time
from pathlib import Path
import providers
from evaluation.run import run_case, MODES
from evaluation.throttle import SharedThrottle

def worker(task, gate):
    providers.load_env()
    path=Path(task['path']); c=task['case']
    record=run_case(c,task['mode'],task['repeat'],task['budget'],task['agents'],False,gate,path.with_suffix('.checkpoint'),provider=task['provider'],context_limit=task['context'],contribution_limit=task['contributions'],output_scale=task['output_scale'])
    record.update(benchmark_sha256=task['benchmark_sha256'],profile=task['profile'])
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(record,indent=2),encoding='utf-8');tmp.replace(path)
    return str(path),record['session']['status']

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',required=True);p.add_argument('--live',action='store_true');p.add_argument('--cases',nargs='+');p.add_argument('--modes',nargs='+',choices=MODES,default=MODES);p.add_argument('--repeats',type=int,default=1);p.add_argument('--agents',type=int,choices=range(2,6),default=4);p.add_argument('--budget',type=int,default=30);p.add_argument('--contributions',type=int,default=13);p.add_argument('--context',type=int,default=9000);p.add_argument('--output-scale',type=float,default=.8);p.add_argument('--workers',type=int,default=2);p.add_argument('--groq-tpm',type=int,default=8000);p.add_argument('--openrouter-tpm',type=int,default=8000);p.add_argument('--rpm',type=int,default=20);p.add_argument('--providers',nargs='+',choices=['groq','openrouter']);a=p.parse_args()
    providers.load_env(); available=a.providers or providers.provider_order()
    if not available: p.error('Configure provider credentials in .env')
    if any(not providers.api_key(x) for x in available):p.error('Selected provider lacks credentials')
    if len({providers.model_for(x) for x in available})!=1:p.error('Use the same model ID across providers for this comparison')
    if min(a.workers,a.repeats,a.groq_tpm,a.openrouter_tpm,a.rpm)<1 or a.contributions<a.agents+1 or a.budget<a.contributions or not .5<=a.output_scale<=1 or a.context<6000:p.error('Invalid evaluation limits')
    raw=Path(__file__).with_name('benchmark.json').read_bytes();cases=[c for c in json.loads(raw) if not a.cases or c['id'] in a.cases];digest=hashlib.sha256(raw).hexdigest()
    if not cases:p.error('No matching cases')
    out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    profile=dict(context=a.context,contributions=a.contributions,output_scale=a.output_scale,budget=a.budget,agents=a.agents,model=providers.model_for(available[0]),providers=available,benchmark_sha256=digest)
    manifest=out/'manifest.json'
    if manifest.exists() and json.loads(manifest.read_text())!=profile:p.error('Profile changed; use a new output directory')
    manifest.write_text(json.dumps(profile,indent=2));tasks=[]; skipped=0
    for i,c in enumerate(cases):
        for r in range(a.repeats):
            provider=available[(i+r)%len(available)]
            for m in a.modes:
                path=out/f"{c['id']}-{m}-{r}-{a.agents}-0.json"
                if path.exists():
                    old=json.loads(path.read_text())
                    if old.get('profile')!=profile or old.get('provider')!=provider:p.error('Existing result incompatible with profile')
                    if old['session']['status']=='completed' or old['session'].get('calls',0)>=a.budget:skipped+=1;continue
                tasks.append(dict(case=c,mode=m,repeat=r,provider=provider,path=str(path),budget=a.budget,agents=a.agents,context=a.context,contributions=a.contributions,output_scale=a.output_scale,benchmark_sha256=digest,profile=profile))
    print(f'{len(tasks)} pending trials; {skipped} skipped; {a.workers} workers per provider',flush=True)
    if not a.live:return
    with mp.Manager() as manager:
        gates={x:SharedThrottle(manager.list(),manager.RLock(),manager.Value('d',0),getattr(a,x+'_tpm'),a.rpm) for x in available}
        pools={x:cf.ProcessPoolExecutor(max_workers=a.workers) for x in available}
        try:
            futures={pools[t['provider']].submit(worker,t,gates[t['provider']]):t for t in tasks}
            for i,f in enumerate(cf.as_completed(futures),1):
                try: print(f'{i}/{len(tasks)}',*f.result(),flush=True)
                except Exception as e: print(f'{i}/{len(tasks)} FAILED {futures[f]["path"]}: {providers.redact(e)}',flush=True)
        finally:
            for pool in pools.values():pool.shutdown()
if __name__=='__main__':main()
