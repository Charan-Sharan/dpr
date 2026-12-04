"""Trace metrics and independently annotated scientific metrics. Missing is None."""
from collections import Counter
from statistics import mean

def ratio(a,b): return a/b if b else None

def trace(session):
    turns=[t for t in session.get('turns',[]) if t.get('agent_id')!='scholar']; events=session.get('activity',[])
    peer=[t for t in turns if t.get('stage')!='synthesis']; counts=Counter(t['agent_id'] for t in peer)
    schedules=[e for e in events if e['kind']=='inquiry_schedule' and e.get('governance')]; waits=[]; selected_wait=[]; quota_errors=[]; times=[]
    for e in schedules:
        g=e['governance']; requests=g['requests']; waits.extend(r['wait'] for r in requests)
        chosen=[r for r in requests if r['key']==g.get('selected_key')]
        if not chosen: chosen=[r for r in requests if r['agent']==g['selected']]
        if len(chosen)==1: selected_wait.append(chosen[0]['wait'])
        if 'eligible_keys' in g: quota_errors.append(int(g['selected_key'] not in g['eligible_keys']))
        if 'scheduler_seconds' in g: times.append(g['scheduler_seconds'])
    lease=None; violations=0; releases=0
    for e in events:
        if e['kind']=='inquiry_schedule' and 'holder' in e:
            violations+=int(lease is not None or e['holder']!=e['agent_id']);lease=e['holder']
        elif e['kind']=='inquiry_release':
            releases+=1;violations+=int(lease!=e['agent_id']);lease=None
    graph=session.get('reasoning',{}); issues=list(graph.get('objections',{}).values()); claims=list(graph.get('claims',{}).values()); conv=session.get('inquiry',{}).get('convergence',{}); m=session.get('metrics',{})
    roles=set(counts)|set(session.get('evaluation',{}).get('roles',[])); n=len(roles)
    return dict(turns=len(turns), peer_turns=len(peer), schedules=len(schedules), fairness=ratio(sum(counts.values())**2,n*sum(v*v for v in counts.values())), dominance=ratio(max(counts.values(),default=0),len(peer)), mean_selected_wait=mean(selected_wait) if selected_wait else None,max_request_wait=max(waits,default=None), scheduler_ms=1000*sum(times) if times else None, eligibility_violations=sum(quota_errors) if quota_errors else None, token_violations=violations+int(lease is not None) if releases else None, objections=len(issues), objection_resolution=ratio(sum(o['status']=='RESOLVED' for o in issues),len(issues)), claim_revisions=sum(len(c.get('revisions',[])) for c in claims), alternatives_logged=len(graph.get('alternatives',{})), outcome=conv.get('outcome'), critical_unresolved=sum(o['status']!='RESOLVED' and o['severity']=='critical' for o in issues), attempts=m.get('attempts'), failures=m.get('failures'), reported_tokens=(m['reported_input_tokens']+m['reported_output_tokens']) if m.get('reported_input_tokens') is not None and m.get('reported_output_tokens') is not None else None, usage_coverage=ratio(m.get('calls_with_reported_usage',0),m.get('attempts') or 0), reported_cost=m.get('reported_cost'), provider_seconds=m.get('provider_seconds'), completed=session.get('status')=='completed')

def scientific(annotation):
    # Reviewers must enumerate ALL final atomic claims and all introduced error episodes.
    if not annotation.get('review_complete'): return {}
    claims=annotation['final_claims']; errors=annotation['introduced_errors']; bad=[c for c in claims if c['verdict'] in ('incorrect','unsupported')]
    if any(c['verdict'] not in ('supported','incorrect','unsupported') for c in claims): raise ValueError('Unresolved claim verdict')
    if any(c.get('impact') not in (1,2,3) for c in bad): raise ValueError('Impact must be 1–3')
    initial,final=annotation['initial_quality'],annotation['final_quality']
    if not 0<=initial<=10 or not 0<=final<=10: raise ValueError('Quality range 0–10')
    return dict(HR=ratio(len(bad),len(claims)), HI=mean(c['impact'] for c in bad) if bad else (0 if claims else None), CY=ratio(sum(e['corrected'] is True for e in errors),len(errors)), RG=final-initial, ED=len(set(annotation['distinct_relevant_approaches'])), initial_quality=initial,final_quality=final, speaker_relevance=annotation.get('speaker_relevance'), redundant_rate=annotation.get('redundant_rate'), premature_convergence=annotation.get('premature_convergence'), false_consensus=annotation.get('false_consensus'))
