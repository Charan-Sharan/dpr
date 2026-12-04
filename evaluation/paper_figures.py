"""Additional paper figures from completed trials and independent annotations only."""
import json
from collections import defaultdict
from statistics import mean
from evaluation.statistics import compare

def generate(rows,records,reviews,plt,save):
    complete=[r for r in rows if r['completed']]
    metrics=['HR','HI','CY','RG','ED']
    modes=['single','independent','round_robin','dpr']
    if any(r.get('RG') is not None for r in complete):
        fig,axs=plt.subplots(1,5,figsize=(12,3.2))
        for ax,metric in zip(axs,metrics):
            for i,m in enumerate(modes):
                v=[r[metric] for r in complete if r['mode']==m and r.get(metric) is not None and not r.get('fault')]
                if v: ax.bar(i,mean(v),color='#176b87');ax.scatter([i]*len(v),v,s=9,color='#263238')
            ax.set_title(metric);ax.set_xticks(range(4),['Single','Indep.','RR','DPR'],rotation=45);ax.grid(axis='y',alpha=.2)
        save(fig,'paper_comparison','Annotated reasoning metrics')
        effects=[]
        for mode in ['no_aging','no_quota','no_priority','generic_roles']:
            for x in compare(complete,'RG',mode):
                if x['bootstrap_95'] and not x['fault']:effects.append((mode,x))
        if effects:
            fig,ax=plt.subplots(figsize=(7,3.5))
            for i,(m,x) in enumerate(effects):
                lo,hi=x['bootstrap_95'];ax.plot([lo,hi],[i,i],color='#176b87');ax.scatter(x['mean_difference'],i,color='#176b87')
            ax.set_yticks(range(len(effects)),[f'{m} / {x.get("provider") or "unspecified"} (n={x["paired_tasks"]})' for m,x in effects]);ax.axvline(0,color='gray',ls='--');ax.set_xlabel('DPR minus comparator: reasoning gain');save(fig,'paper_ablation','Paired task bootstrap intervals')
        fig,ax=plt.subplots(figsize=(6,4));shown=False
        for m in modes:
            v=[r for r in complete if r['mode']==m and r.get('final_quality') is not None and r.get('reported_tokens') is not None and r.get('usage_coverage')==1]
            if v:ax.scatter([r['reported_tokens'] for r in v],[r['final_quality'] for r in v],label=m);shown=True
        if shown:ax.set(xlabel='Reported tokens (complete coverage)',ylabel='Independently rated final quality');ax.legend();save(fig,'paper_efficiency','Quality versus token cost')
        else:plt.close(fig)
    series=defaultdict(list)
    for r in complete:
        for point in reviews.get(r['id'],{}).get('iteration_quality',[]):
            if isinstance(point.get('quality'),(int,float)) and 0<=point['quality']<=10:series[r['mode'],int(point['iteration'])].append(point['quality'])
    if series:
        fig,ax=plt.subplots(figsize=(6,4))
        for m in sorted({k[0] for k in series}):
            xs=sorted(k[1] for k in series if k[0]==m);ax.plot(xs,[mean(series[m,x]) for x in xs],marker='o',label=m)
        ax.set(xlabel='Contribution index',ylabel='Independently rated quality');ax.legend();save(fig,'paper_iterations','Reasoning quality over contributions')
    if any(r.get('fault') for r in rows):
        fig,ax=plt.subplots(figsize=(6,4));labels=[];values=[]
        for m in modes:
            for fault in (False,True):
                v=[r for r in rows if r['mode']==m and r.get('fault')==fault]
                if v:labels.append(m+(' / fault' if fault else ' / clean'));values.append(mean(r['completed'] for r in v))
        ax.barh(labels,values,color='#176b87');ax.set(xlim=(0,1),xlabel='Completion fraction');save(fig,'paper_robustness','Completion under controlled transport failure')
    # Independently annotated error episodes; never equate protocol resolution with truth.
    fig,axs=plt.subplots(1,2,figsize=(9,3.8)); shown=False
    for i,m in enumerate(modes):
        ids=[r['id'] for r in complete if r['mode']==m and not r.get('fault') and reviews.get(r['id'],{}).get('review_complete')]
        errors=[e for rid in ids for e in reviews[rid].get('introduced_errors',[])]
        if ids:
            corrected=sum(e.get('corrected') is True for e in errors);remaining=len(errors)-corrected
            axs[0].bar(i,corrected,color='#397b78');axs[0].bar(i,remaining,bottom=corrected,color='#bd8052');shown=True
        matching=[r for r in complete if r['mode']==m and not r.get('fault')]
        if matching:
            total=sum(r['objections'] for r in matching);resolved=sum(round(r['objections']*(r.get('objection_resolution') or 0)) for r in matching)
            axs[1].bar(i,resolved,color='#397b78');axs[1].bar(i,total-resolved,bottom=resolved,color='#bd8052')
    from matplotlib.patches import Patch
    for ax,title in zip(axs,['Independently annotated errors','Protocol-recorded objections']):
        ax.set_xticks(range(4),['Single','Indep.','RR','DPR']);ax.set_ylabel('Episode count');ax.set_title(title);ax.grid(axis='y',alpha=.2)
    axs[0].legend(handles=[Patch(color='#397b78',label='Corrected'),Patch(color='#bd8052',label='Not corrected')],fontsize=8)
    axs[1].legend(handles=[Patch(color='#397b78',label='Resolved'),Patch(color='#bd8052',label='Not resolved')],fontsize=8)
    if shown:save(fig,'paper_correction','Error correction and objection resolution (distinct measures)')
    else:plt.close(fig)
    # Fixed benchmark order: one completed DPR trace per case, no invented nodes.
    from textwrap import shorten
    seen=set()
    for record in sorted(records,key=lambda r:(r['case'],r['repeat'])):
        s=record['session'];g=s.get('reasoning',{});case=record['case']
        if record['mode']!='dpr' or record.get('fault') or s.get('status')!='completed' or case in seen:continue
        seen.add(case); turns=s.get('turns',[]); claims=g.get('claims',{});issues=g.get('objections',{})
        if not turns:continue
        fig,ax=plt.subplots(figsize=(max(8,len(turns)*.8),5));pos={};labels={};colors={}
        for i,t in enumerate(turns):
            pos[t['id']]=(i,2);labels[t['id']]=f"T{i+1}\n{t.get('message_type','?')}";colors[t['id']]='#dce8f4'
        for items,y,prefix,color in [(claims,1,'C','#e1eee2'),(issues,0,'O','#f5dfcb')]:
            offsets=defaultdict(int)
            for j,(k,item) in enumerate(items.items()):
                parent=item.get('message_id');x=pos.get(parent,(j,2))[0];offset=offsets[x];offsets[x]+=1
                pos[k]=(x+offset*.23,y-offset*.15);labels[k]=f'{prefix}{j+1}';colors[k]=color
        edges=list(g.get('edges',[]))
        for k,o in issues.items():
            for t in o.get('responses',[]):edges.append(dict(source=t,target=k,relationship='response'))
            for t in o.get('reviews',[]):edges.append(dict(source=t.get('message_id'),target=k,relationship='review'))
        for e in edges:
            a,b=e.get('source'),e.get('target')
            if a in pos and b in pos:
                rel=e.get('relationship');ax.annotate('',xy=pos[b],xytext=pos[a],arrowprops=dict(arrowstyle='->',color='#ad563b' if rel in ('challenges','contradicts') else '#397b78' if rel in ('revises','resolves','response','review') else '#89939e',alpha=.65,lw=.8,shrinkA=12,shrinkB=12,connectionstyle='arc3,rad=.12'))
        for k,(x,y) in pos.items():ax.text(x,y,labels[k],ha='center',va='center',fontsize=7,bbox=dict(boxstyle='round,pad=.25',fc=colors[k],ec='#65727c',lw=.7))
        ax.set(xlim=(-.7,max(x for x,y in pos.values())+.7),ylim=(min(y for x,y in pos.values())-.5,2.5));ax.axis('off');ax.set_title(f'{case}: recorded reasoning network | {len(claims)} claims, {len(issues)} objections');save(fig,'paper_network_'+case,'Recorded reasoning network: '+case)
