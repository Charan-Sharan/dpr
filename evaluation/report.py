"""Generate CSV, blinded review packets, SVG/PNG/PDF figures and local HTML report."""
import argparse,csv,json,hashlib,html,random
from pathlib import Path
from collections import defaultdict,Counter
from statistics import mean
from evaluation.metrics import trace,scientific

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('input');p.add_argument('--out',required=True);p.add_argument('--reviews');a=p.parse_args();out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    inp=Path(a.input);records=[]
    for f in sorted(inp.glob('*.json')) if inp.is_dir() else [inp]:
        x=json.loads(f.read_text())
        if 'sessions' in x: records.extend(dict(case='observed-'+str(i+1),mode='observed audit',repeat=0,agents=None,session=s) for i,s in enumerate(x['sessions']) if s.get('inquiry') and s.get('turns'))
        elif 'session' in x: records.append(x)
    if not records: p.error('No inquiry records')
    reviews=json.loads(Path(a.reviews).read_text()) if a.reviews else {};rows=[];packets=[];interactions=Counter();types=Counter();waiting=[];mapping={}
    for r in records:
        s=r['session']; rid=hashlib.sha256(s['id'].encode()).hexdigest()[:12];m=trace(s);m.update(scientific(reviews.get(rid,{})) if m["completed"] else {});m.update(id=rid,case=r['case'],mode=r['mode'],repeat=r['repeat'],agents=r.get('agents'),fault=r.get('fault'),provider=r.get('provider'),model=r.get('model'),wall_seconds=r.get('wall_seconds'));rows.append(m);mapping[rid]={k:m[k] for k in ('case','mode','repeat','agents','fault')}
        initial=[t['text'] for t in s['turns'] if t.get('stage')=='initial']; final=next((t['text'] for t in reversed(s['turns']) if t.get('stage')=='synthesis'),s.get('checkpoint',{}).get('summary','')); initial=initial or [t['text'] for t in s['turns'][:1]];packets.append(dict(id=rid,prompt=s['prompt'],initial=initial,final=final,review_complete=False,final_claims=[],introduced_errors=[],initial_quality=None,final_quality=None,distinct_relevant_approaches=[],iteration_quality=[]))
        for t in s['turns'] if m["completed"] else []:
            if t.get('recipient_agent_id'): interactions[t['agent_id'],t['recipient_agent_id']]+=1
            types[t.get('message_type','unknown')]+=1
        for e in s['activity']:
            if e.get('governance'):
                for q in e['governance']['requests']: waiting.append((rid,e['seq'],q['agent'],q['wait']))
    keys=list(dict.fromkeys(k for r in rows for k in r));
    with (out/'metrics.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=keys);w.writeheader();w.writerows(rows)
    # Process review is separate: role identities and interaction can reveal conditions.
    (out/'process_review.json').write_text(json.dumps([{'id':hashlib.sha256(r['session']['id'].encode()).hexdigest()[:12],'turns':r['session']['turns'],'reasoning':r['session'].get('reasoning',{})} for r in records],indent=2))
    random.Random(42).shuffle(packets);(out/'review_packets.json').write_text(json.dumps(packets,indent=2));(out/'private_condition_key.json').write_text(json.dumps(mapping,indent=2));(out/'review_template.json').write_text(json.dumps({p['id']:{k:v for k,v in p.items() if k not in ('id','prompt','initial','final')} for p in packets},indent=2))
    import matplotlib;matplotlib.use('Agg');import matplotlib.pyplot as plt;import numpy as np
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':9,'axes.spines.top':False,'axes.spines.right':False,'axes.labelsize':9,'figure.dpi':150,'pdf.fonttype':42,'svg.fonttype':'none'})
    palette=['#176B87','#D17A22','#567A46','#785A9E','#596579']; figs=[]
    def save(fig,name,title):
        fig.tight_layout();
        for ext in ('png','svg','pdf'): fig.savefig(out/f'{name}.{ext}',dpi=300,bbox_inches='tight')
        plt.close(fig);figs.append((name,title))
    for metric in ['HR','HI','CY','RG','ED','fairness','dominance','mean_selected_wait','max_request_wait','scheduler_ms','turns','objection_resolution','claim_revisions','attempts','failures','reported_tokens','reported_cost','wall_seconds','provider_seconds','token_violations','eligibility_violations','speaker_relevance','redundant_rate','premature_convergence','false_consensus']:
        groups=defaultdict(list)
        for r in rows:
            if (r["completed"] or metric in ("attempts","failures","wall_seconds","provider_seconds")) and isinstance(r.get(metric),(int,float)): groups[f"{r['mode']} | n={r['agents']} | fault={r['fault']}"] .append(r[metric])
        if not groups: continue
        fig,ax=plt.subplots(figsize=(6.8,max(2.3,.42*len(groups)+1.3))); labels=list(groups); y=np.arange(len(labels));ax.barh(y,[mean(groups[k]) for k in labels],color=palette[0],alpha=.8);ax.set_yticks(y,labels);ax.invert_yaxis();ax.set_xlabel(metric.replace('_',' '));ax.grid(axis='x',alpha=.18);ax.set_axisbelow(True)
        for i,k in enumerate(labels):
            vals=groups[k];ax.scatter(vals,[i]*len(vals),s=15,color='#172B40',zorder=3);ax.annotate(f'n={len(vals)}',(mean(vals),i),xytext=(4,5),textcoords='offset points',fontsize=7)
        save(fig,metric,metric.replace('_',' ').title())
    if interactions:
        agents=sorted({x for pair in interactions for x in pair});mat=np.array([[interactions[a,b] for b in agents] for a in agents]);fig,ax=plt.subplots(figsize=(6,5));im=ax.imshow(mat,cmap='Blues');ax.set_xticks(range(len(agents)),agents,rotation=45,ha='right');ax.set_yticks(range(len(agents)),agents);ax.set_xlabel('Recipient');ax.set_ylabel('Sender');fig.colorbar(im,ax=ax,label='Directed messages');
        for i in range(len(agents)):
            for j in range(len(agents)): ax.text(j,i,str(mat[i,j]),ha='center',va='center',color='white' if mat[i,j]>mat.max()/2 else '#172B40')
        save(fig,'interaction_matrix','Agent interaction heatmap')
    if waiting:
        fig,ax=plt.subplots(figsize=(6.8,3.2));
        for agent in sorted({w[2] for w in waiting}):
            points=[w for w in waiting if w[2]==agent];ax.scatter([w[1] for w in points],[w[3] for w in points],s=18,label=agent,alpha=.75)
        ax.set(xlabel='Session event sequence (pooled)',ylabel='Request waiting steps');ax.legend(fontsize=7,ncol=2);ax.grid(alpha=.2);save(fig,'waiting_trace','Request waiting trace')
    outcomes=Counter((r['mode'],r['outcome'] or 'not recorded') for r in rows)
    modes=sorted({k[0] for k in outcomes}); states=sorted({k[1] for k in outcomes})
    fig,ax=plt.subplots(figsize=(6.8,3.4));bottom=np.zeros(len(modes))
    for i,state in enumerate(states):
        vals=np.array([outcomes[m,state] for m in modes]);ax.bar(modes,vals,bottom=bottom,label=state,color=palette[i%len(palette)]);bottom+=vals
    ax.set_ylabel('Sessions');ax.tick_params(axis='x',rotation=25);ax.legend(fontsize=7,loc='upper left',bbox_to_anchor=(1,1));save(fig,'convergence_outcomes','Recorded convergence outcomes')
    for metric in ('wall_seconds','reported_tokens','RG','fairness'):
        fig,ax=plt.subplots(figsize=(6.8,3.1));plotted=False
        for i,mode in enumerate(sorted({r['mode'] for r in rows})):
            by=defaultdict(list)
            for r in rows:
                if r["completed"] and r['mode']==mode and r['agents'] is not None and not r['fault'] and isinstance(r.get(metric),(int,float)):by[r['agents']].append(r[metric])
            if len(by)<2:continue
            ns=sorted(by);ax.plot(ns,[mean(by[n]) for n in ns],marker='o',label=mode,color=palette[i%len(palette)]);plotted=True
        if plotted:
            ax.set(xlabel='Configured intellectual roles',ylabel=metric.replace('_',' '));ax.legend(fontsize=7);ax.grid(alpha=.2);save(fig,'scaling_'+metric,'Scaling: '+metric.replace('_',' '))
        else:plt.close(fig)
    from evaluation.paper_figures import generate
    generate(rows,records,reviews,plt,save)
    body=''.join(f'<section><h2>{html.escape(title)}</h2><img src="{name}.svg"><p><a href="{name}.pdf">Vector PDF</a> · <a href="{name}.png">300 dpi PNG</a></p></section>' for name,title in figs)
    (out/'index.html').write_text('<!doctype html><meta charset=utf-8><title>DPR evaluation</title><style>body{font:16px system-ui;background:#f3f6f8;color:#172b40;max-width:1150px;margin:40px auto;padding:20px}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:20px}section{background:white;padding:20px;border:1px solid #dbe3eb;border-radius:10px}img{width:100%}a{color:#176b87}</style><h1>DPR | Experimental evidence</h1><p>Observed trace data; scientific metrics appear only after completed independent annotation. Dots are individual trials, bars are means. Pooled descriptive results, not significance tests.</p><p><a href="metrics.csv">Metrics CSV</a> · <a href="review_packets.json">Review packets</a></p><main>'+body+'</main>')
if __name__=='__main__':main()
