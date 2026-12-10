"""Additive HR-only replacement-round previews. Never modifies peer work or results."""
from collections import Counter
from datetime import date
import hashlib
import json
import math
import random
import secrets
from bson import ObjectId
from utils import performance_v3 as process, performance_workflows as flow
from utils.employee_integrity import employee_key


def eligible(person):
    return process.enabled(person) and (process.fte(person) or process.md(person) or process.ed(person))


def distribution(people, reviews, seed, cap=None):
    """Pure deterministic planner; counts assignments, never individual responses."""
    if not isinstance(seed,str) or not seed or len(seed)>100:flow.fail('Invalid preview seed')
    if cap is not None and (type(cap) is not int or not 1<=cap<=10000):flow.fail('Cross-functional cap must be a whole number from 1 to 10,000')
    roster={};aliases={};issues=[];warnings=[]
    for person in sorted(people,key=lambda p:employee_key(p)):
        key=employee_key(person)
        if key in roster:flow.fail('Employee identity is ambiguous. Ask HR to correct it.',409)
        roster[key]=person
        for alias in process.reference_ids(person):
            if alias in aliases and aliases[alias]!=key:flow.fail('Employee identity is ambiguous. Ask HR to correct it.',409)
            aliases[alias]=key
    reviewers={key:person for key,person in roster.items() if eligible(person)}
    if len(reviewers)>100:flow.fail('This preview supports up to 100 active employees. Contact the administrator.',409)
    reviewees={}
    for review in sorted(reviews,key=lambda r:r['id']):
        key=aliases.get(str(review.get('employee_id')))
        if key not in reviewers or review.get('workflow_version')!=3 or review.get('status') in {'Archived','Cancelled'}:continue
        if key in reviewees:flow.fail('An employee has multiple eligible reviews in this cycle. Resolve this before previewing.',409)
        reviewees[key]=review['id']
    parents={}
    for key,person in reviewers.items():
        raw=str(person.get('line_manager_id') or '')
        parent=aliases.get(raw)
        root=process.md(person) or process.ed(person) or person.get('reports_to_board') is True
        if not raw and root:parents[key]=None
        elif not parent or parent not in reviewers or parent==key:
            issues.append({'employee_id':key,'employee_name':person.get('full_name'),'message':'Missing, inactive or invalid saved line manager.'})
            parents[key]=None
        else:parents[key]=parent
    for key in reviewers:
        seen=set();node=key
        while node:
            if node in seen:
                issues.append({'employee_id':key,'employee_name':reviewers[key].get('full_name'),'message':'Reporting-line cycle needs correction.'});break
            seen.add(node);node=parents.get(node)
    rng=random.Random(seed);received=Counter({key:0 for key in reviewees});assignments=[];chosen={key:set() for key in reviewers};rl={}
    def add(reviewer,subject,relationship):
        chosen[reviewer].add(subject);received[subject]+=1
        assignments.append({'reviewer_employee_id':reviewer,'employee_id':subject,'review_id':reviewees[subject],'relationship':relationship})
    for reviewer in sorted(reviewers):
        parent=parents[reviewer]
        mandatory={}
        if parent in reviewees:mandatory[parent]='Upward'
        for subject in sorted(reviewees):
            if subject==reviewer:continue
            if parents.get(subject)==reviewer:mandatory[subject]='Downward'
            elif parent and parents.get(subject)==parent:mandatory[subject]='Peer'
        for subject,relationship in sorted(mandatory.items()):add(reviewer,subject,relationship)
        rl[reviewer]=len(mandatory)
    requested={r:max(5,rl[r]+math.ceil(.25*rl[r])) for r in reviewers}
    extras={r:requested[r]-rl[r] for r in reviewers}
    proposed_cap=cap if cap is not None else math.ceil((sum(received.values())+sum(extras.values()))/len(reviewees))+2 if reviewees else 0
    effective_cap=proposed_cap
    order=sorted(reviewers);rng.shuffle(order)
    # Round-robin slots avoid giving early reviewers every low-load colleague.
    for slot in range(max(extras.values(),default=0)):
        for reviewer in order:
            if slot>=extras[reviewer]:continue
            candidates=sorted(set(reviewees)-{reviewer}-chosen[reviewer])
            if not candidates:continue
            allowed=[c for c in candidates if received[c]<effective_cap]
            if not allowed:
                effective_cap=max(effective_cap,min(received[c] for c in candidates)+1)
                allowed=[c for c in candidates if received[c]<effective_cap]
            lowest=min(received[c] for c in allowed)
            subject=rng.choice([c for c in allowed if received[c]==lowest])
            add(reviewer,subject,'Cross_Functional')
    for key,person in reviewers.items():
        if key not in reviewees:
            warnings.append({'employee_id':key,'employee_name':person.get('full_name'),'message':'Reviewer only: no eligible review in this cycle. No reviewee assignment will be created. Board-led director assessments are not changed.'})
    if not reviewees:issues.append({'message':'No eligible reviewees exist in this cycle.'})
    counts=list(received.values());cross=sum(a['relationship']=='Cross_Functional' for a in assignments)
    rows=[{'employee_id':key,'employee_name':p.get('full_name'),'role_title':p.get('role_title'),'reporting_line_count':rl[key],'assigned_count':len(chosen[key]),'requested_count':requested[key],
           'shortfall':max(0,requested[key]-len(chosen[key])),'received_count':received.get(key,0),'eligible_reviewee':key in reviewees,
           'reviewees':[{'employee_id':a['employee_id'],'employee_name':reviewers[a['employee_id']].get('full_name'),'relationship':a['relationship']} for a in assignments if a['reviewer_employee_id']==key]} for key,p in sorted(reviewers.items())]
    return {'seed':seed,'assignments':assignments,'employees':rows,'issues':issues,'warnings':warnings,'can_activate':False,
            'activation_available':False,'assignment_mode':'automatic','summary':{'reviewers':len(reviewers),'reviewees':len(reviewees),'assignments':len(assignments),'minimum_received':min(counts,default=0),
            'maximum_received':max(counts,default=0),'average_received':round(sum(counts)/len(counts),2) if counts else 0,'cross_functional_count':cross,
            'cross_functional_percent':round(cross/len(assignments)*100,2) if assignments else 0,'proposed_cap':proposed_cap,'effective_cap':effective_cap,
            'below_three':[key for key in reviewees if received[key]<3],'above_cap':[key for key in reviewees if received[key]>effective_cap],
            'shortfalls':sum(row['shortfall'] for row in rows)}}


def fingerprint(people,reviews,tasks,responses):
    state={'people':[(employee_key(p),str(p['_id']),p.get('line_manager_id'),p.get('lifecycle_state'),p.get('status'),p.get('role_title'),p.get('employment_type'),p.get('reports_to_board')) for p in sorted(people,key=employee_key)],
           'reviews':[(r['id'],r.get('version'),r.get('status')) for r in sorted(reviews,key=lambda r:r['id'])],
           'tasks':[(t['id'],t.get('status')) for t in sorted(tasks,key=lambda t:t['id'])], 'responses':sorted(str(r['_id']) for r in responses)}
    return hashlib.sha256(json.dumps(state,sort_keys=True,default=str).encode()).hexdigest()


async def preview(db,user,reference,body):
    flow.require_hr(user)
    process.fields(body,{'starts_on','due_on','cap','seed'})
    cycle=await process.cycle(db,user,reference)
    if cycle.get('workflow_version')!=3 or cycle.get('status') in {'Archived','Cancelled'}:flow.fail('Choose an existing active V3 review cycle.',409)
    if cycle.get('peer_round_id'):flow.fail('Full regeneration is locked for this cycle. Use the active replacement-round controls.',409)
    try:
        start=date.fromisoformat(body.get('starts_on',''));due=date.fromisoformat(body.get('due_on',''))
        if start<process.today() or due<start:raise ValueError()
    except (TypeError,ValueError):flow.fail('Choose a start date today or later and a deadline on or after the start date.')
    people=await db.employees.find(process.tenant_query(process.tenant_of(user))).to_list(None)
    reviews=await db.performance_reviews.find(process.scoped(user,{'cycle_id':cycle['id'],'workflow_version':3})).to_list(None)
    tasks=await db.performance_peer_tasks.find(process.scoped(user,{'cycle_id':cycle['id']})).to_list(None)
    responses=await db.performance_peer_responses.find(process.scoped(user,{'cycle_id':cycle['id']}),{'_id':1}).to_list(None)
    plan=distribution(people,reviews,body.get('seed') or secrets.token_hex(16),body.get('cap'))
    plan.update(cycle_id=cycle['id'],requested_cap=body.get('cap'),starts_on=start.isoformat(),due_on=due.isoformat(),created_at=flow.now(),
                preserved={'assignments':len(tasks),'submitted_assignments':sum(t.get('status')=='Submitted' for t in tasks),'draft_assignments':sum(bool(t.get('draft')) for t in tasks),
                           'responses':len(responses),'finalized_reviews':sum(bool(r.get('peer_summary') or r.get('released_at')) for r in reviews)})
    plan['source_fingerprint']=fingerprint(people,reviews,tasks,responses)
    identity=ObjectId();plan['id']=str(identity)
    await db.system_settings.insert_one({'_id':identity,'tenant_id':process.tenant_of(user),'category':'performance_peer_round_preview','cycle_id':cycle['id'],'created_by':user['id'],'created_at':plan['created_at'],'plan':plan})
    await flow.audit(db,user,'performance.v3.peer_round.previewed',{'id':str(identity)},cycle_id=cycle['id'],seed=plan['seed'],assignment_count=len(plan['assignments']))
    return plan
