"""Deterministic DPR facilitator for directed peer turns (not parallel openings).

Requests are derived from the reasoning graph, not invented model messages.
Policy constants are local design choices, not specified numerical DPR rules.
"""
from collections import Counter

QUOTA = 3
STARVATION = 3


def choose(state, requests, roles, turns):
    import time
    started = time.perf_counter()
    policy = state.get("evaluation", {})
    if not requests:
        return None
    g = state.setdefault('governance', {'tick': 0, 'cursor': 0, 'waiting': {}, 'holder': None})
    ring = list(dict.fromkeys(roles))
    tick = g['tick']
    waiting = g['waiting']
    for request in requests:
        waiting.setdefault(request['key'], tick)
    active = {r['key'] for r in requests}
    g['waiting'] = waiting = {k: v for k, v in waiting.items() if k in active}
    counts = Counter(t['agent_id'] for t in turns if t.get('stage') not in ('initial', 'synthesis'))
    # Quota applies to discretionary scrutiny, never to a required reply/reassessment.
    eligible = [r for r in requests if policy.get('no_quota') or r['stage'] != 'challenge' or counts[r['agent']] < QUOTA]
    if not eligible:
        return None
    def score(r):
        age = tick - waiting[r['key']]
        distance = (ring.index(r['agent']) - g['cursor']) % len(ring)
        urgent = r['stage'] != 'challenge'
        if policy.get("mode") == "round_robin":
            return (0, 0, 0, -distance, 0)
        if policy.get("no_priority"):
            return (int(age >= STARVATION and not policy.get("no_aging")), 0, 0, -distance, 0)
        return (int(age >= STARVATION and not policy.get("no_aging")), int(urgent), r['priority'] + (0 if policy.get("no_aging") else min(age, 10)*8), -distance, -counts[r['agent']])
    winner = max(eligible, key=score)
    winning_score = list(score(winner))
    g['tick'] += 1
    g['cursor'] = (ring.index(winner['agent']) + 1) % len(ring)
    winner['governance'] = {'requests': [{'agent': r['agent'], 'key': r['key'], 'priority': r['priority'], 'wait': tick-waiting.get(r['key'], tick)} for r in requests], 'selected': winner['agent'], 'quota': QUOTA, 'score': winning_score, 'eligible_keys': [r['key'] for r in eligible], 'selected_key': winner['key'], 'cursor_before': (ring.index(winner['agent']) - (-winning_score[3])) % len(ring), 'scheduler_seconds': time.perf_counter()-started, 'counts': dict(counts)}
    g['waiting'].pop(winner['key'], None)
    return winner


def acquire(state, agent):
    g = state.setdefault('governance', {'tick': 0, 'cursor': 0, 'waiting': {}, 'holder': None})
    if g['holder'] is not None:
        raise RuntimeError('Talking stick already held')
    g['holder'] = agent


def release(state, agent):
    if state['governance']['holder'] != agent:
        raise RuntimeError('Talking stick owner mismatch')
    state['governance']['holder'] = None
