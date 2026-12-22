"""Versioned replacement collections. Call mutations under the integrity lock.

Missing round_id means the original round. Original work and official results
are never deleted or reset. A replacement is activated only by explicit HR action.
"""
from copy import deepcopy
from datetime import date
from bson import ObjectId
from utils import performance_v3 as process, performance_workflows as flow
from utils import peer_round_preview as planner

CATEGORY='performance_peer_round'


async def active(db,user,cycle):
    pointer=cycle.get('peer_round_id')
    if not pointer:return None
    if not isinstance(pointer,str) or not ObjectId.is_valid(pointer):flow.fail('The peer-review round needs administrator recovery.',409)
    row=await db.system_settings.find_one(process.scoped(user,{'_id':ObjectId(pointer),'category':CATEGORY,'id':pointer,'cycle_id':cycle['id']}))
    if not row:flow.fail('The peer-review round needs administrator recovery. No responses have been changed.',409)
    return row


def effective(task,round):
    return task.get('round_id')==round['id'] and task['id'] not in round.get('superseded_task_ids',[])


def response_filter(user,round):
    return {'round_id':round['id'],'_id':{'$nin':[process.key('v3-response',process.tenant_of(user),key) for key in round.get('superseded_task_ids',[])]}}


async def detail(db,user,cycle):
    flow.require_hr(user)
    round=await active(db,user,cycle)
    if not round:return None
    tasks=await db.performance_peer_tasks.find(process.scoped(user,{'round_id':round['id']})).to_list(None)
    people=await db.employees.find(process.tenant_query(process.tenant_of(user))).to_list(None)
    names={alias:person.get('full_name') for person in people for alias in process.reference_ids(person)}
    current=[t for t in tasks if effective(t,round)]
    reviews=await db.performance_reviews.find(process.scoped(user,{'peer_replacement_round_id':round['id']})).to_list(None)
    by_id={r['id']:r for r in reviews}
    review_status=[]
    for row in reviews:
        reason=None
        if user.get('employee_id')==row['employee_id']:reason='Another HR approver must reconcile your review.'
        elif not row.get('peer_reconciliation_required'):reason='Revised results already approved.'
        elif cycle.get('status')!='Open' or round.get('status')!='Active':reason='The replacement round is not active.'
        elif not round.get('collection_closed_at') and not row.get('peer_replacement_frozen') and process.today().isoformat()<=round.get('collection_ends_on',round['due_on']):reason='Wait until the replacement collection deadline has passed.'
        elif row.get('status') not in {'Manager_Submitted','HR_Reviewed','Completed'} or not row.get('manager_assessment') or row.get('section_a_score') is None:reason='Complete the manager assessment first.'
        elif len((row.get('self_assessment') or {}).get('values') or [])!=5:reason='Five self-assessment values are required for comparison.'
        review_status.append({'review_id':row['id'],'employee_name':names.get(row['employee_id'],'Employee'),'version':row['version'],
            'frozen':bool(row.get('peer_replacement_frozen')),'pending':bool(row.get('peer_reconciliation_required')),'can_prepare':reason is None,'blocked_reason':reason})
    return {'id':round['id'],'cycle_id':cycle['id'],'collection_closed_at':round.get('collection_closed_at'),'status':round['status'],'reviews':review_status,'starts_on':round['starts_on'],'due_on':round['due_on'],'collection_ends_on':round.get('collection_ends_on',round['due_on']),
            'assignments':len(current),'submitted':sum(t['status']=='Submitted' for t in current),'superseded_count':len(tasks)-len(current),
            'notifications_queued':round.get('notifications_queued',False),
            'tasks':[{'id':t['id'],'reviewer_name':names.get(t['reviewer_employee_id'],'Employee'),'employee_name':names.get(t['employee_id'],'Employee'),
                      'can_return':not round.get('collection_closed_at') and round.get('status')=='Active' and not by_id.get(t['review_id'],{}).get('peer_replacement_frozen') and bool(by_id.get(t['review_id'],{}).get('peer_reconciliation_required')),'relationship':t['system_relationship'],'status':t['status'],'due_on':t['due_on'],'started':bool(t.get('started_at'))} for t in current]}


async def decorate(db,user,cycle,plan):
    if not plan:return None
    result=deepcopy(plan)
    round=await active(db,user,cycle)
    valid_dates=plan['starts_on']>=process.today().isoformat() and plan['due_on']>=plan['starts_on']
    result.update(activation_available=not round,can_activate=not round and not plan['issues'] and valid_dates and cycle.get('status')=='Open')
    result['active_round']=await detail(db,user,cycle) if round else None
    result['activation_blocked_reason']='A replacement round already exists. Full regeneration is locked.' if round else 'Correct the reporting issues, cycle status or proposed dates before activation.' if not result['can_activate'] else None
    return result


def task_notice(review,task):
    correction=bool(task.get('supersedes_task_id'))
    return process.notice_document({**review,'peer_task_id':task['id']},('peer-correction:' if correction else 'peer-replacement:')+task['id'],'employee',task['reviewer_employee_id'],
                                  'HR returned your peer review for correction' if correction else 'HR requested a replacement 360 peer review')


async def activate(db,user,reference,body):
    flow.require_hr(user);process.fields(body,{'preview_id','reason','confirmed'})
    if body.get('confirmed') is not True:flow.fail('Confirm that the preview and exceptions have been reviewed before activating.')
    reason=flow.text(body.get('reason'),'replacement-round reason',1500)
    if len(reason)<10:flow.fail('Explain the replacement round in at least ten characters.')
    cycle=await process.cycle(db,user,reference)
    existing=await active(db,user,cycle)
    if existing:
        if existing['preview_id']!=body.get('preview_id'):flow.fail('A replacement round is already active. Existing assignments cannot be regenerated.',409)
        return {'status':'Active','round':await detail(db,user,cycle),'already_active':True}
    if cycle.get('status')!='Open' or cycle.get('workflow_version')!=3:flow.fail('The existing V3 cycle must be open.',409)
    reference_id=body.get('preview_id')
    if not isinstance(reference_id,str) or not ObjectId.is_valid(reference_id):flow.fail('Choose a saved assignment preview.')
    source=await db.system_settings.find_one(process.scoped(user,{'_id':ObjectId(reference_id),'category':'performance_peer_round_preview','cycle_id':cycle['id']}))
    if not source:flow.fail('Assignment preview not found.',404)
    plan=source['plan']
    if plan['issues']:flow.fail('Correct reporting-line issues and generate a new preview before activation.',409)
    if plan['starts_on']<process.today().isoformat() or plan['due_on']<plan['starts_on']:flow.fail('Preview dates have passed. Generate a new preview.',409)
    people=await db.employees.find(process.tenant_query(process.tenant_of(user))).to_list(None)
    reviews=await db.performance_reviews.find(process.scoped(user,{'cycle_id':cycle['id'],'workflow_version':3})).to_list(None)
    tasks=await db.performance_peer_tasks.find(process.scoped(user,{'cycle_id':cycle['id']})).to_list(None)
    responses=await db.performance_peer_responses.find(process.scoped(user,{'cycle_id':cycle['id']})).to_list(None)
    if planner.fingerprint(people,reviews,tasks,responses)!=plan['source_fingerprint']:flow.fail('The source records changed since this preview. Generate and check a fresh preview; no work has been reset.',409)
    check=planner.distribution(people,reviews,plan['seed'],plan.get('requested_cap'))
    if check['issues'] or check['assignments']!=plan['assignments']:flow.fail('The assignment preview needs to be regenerated.',409)
    identity=process.key('peer-replacement-round',process.tenant_of(user),source['plan']['id']);now=flow.now()
    round={'_id':identity,'id':str(identity),'tenant_id':process.tenant_of(user),'category':CATEGORY,'cycle_id':cycle['id'],'preview_id':reference_id,
           'starts_on':plan['starts_on'],'due_on':plan['due_on'],'collection_ends_on':plan['due_on'],'status':'Active','seed':plan['seed'],
           'reason':reason,'activated_at':now,'activated_by':user['id'],'superseded_task_ids':[],'notifications_queued':True}
    roster_fields={'_id','id','full_name','line_manager_id','role_title','lifecycle_state','status','employment_type','board_only','is_md','is_ed','reports_to_board'}
    round['roster_snapshot']=[{key:deepcopy(value) for key,value in person.items() if key in roster_fields} for person in people]
    round['requested_cap']=plan.get('requested_cap')
    new_tasks=[]
    for item in plan['assignments']:
        key=process.key('replacement-peer-task',round['id'],item['reviewer_employee_id'],item['employee_id'])
        new_tasks.append({'_id':key,'id':str(key),'tenant_id':process.tenant_of(user),'cycle_id':cycle['id'],'round_id':round['id'],
                          'review_id':item['review_id'],'employee_id':item['employee_id'],'reviewer_employee_id':item['reviewer_employee_id'],
                          'system_relationship':item['relationship'],'status':'Assigned','due_on':plan['due_on'],'created_at':now})
    if not new_tasks:flow.fail('There are no eligible assignments to activate.',409)
    review_map={row['id']:row for row in reviews}
    notices=[task_notice(review_map[task['review_id']],task) for task in new_tasks]
    originals=[('performance_cycles',cycle),*[(name,row) for name,rows in [('performance_reviews',reviews),('performance_peer_tasks',tasks),('performance_peer_responses',responses)] for row in rows]]
    backups=[{'tenant_id':process.tenant_of(user),'source_collection':name,'original':row,'repair_id':round['id'],'created_at':now} for name,row in originals]
    async with await db.client.start_session() as session:
        async with session.start_transaction():
            if await db.performance_cycles.find_one({'_id':cycle['_id']},session=session)!=cycle:flow.fail('The cycle changed. Refresh the preview.',409)
            await db.removed_employee_records.insert_many(backups,session=session)
            await db.system_settings.insert_one(round,session=session)
            await db.performance_peer_tasks.insert_many(new_tasks,session=session)
            await db.notifications.insert_many(notices,session=session)
            await db.performance_cycles.update_one({'_id':cycle['_id']},{'$set':{'peer_round_id':round['id'],'peer_round_activated_at':now}},session=session)
            for review in reviews:
                if review['id'] not in {task['review_id'] for task in new_tasks}:continue
                result=await db.performance_reviews.update_one({'_id':review['_id'],'version':review.get('version')},{'$set':{'peer_replacement_round_id':round['id'],'peer_reconciliation_required':True}},session=session)
                if result.modified_count!=1:flow.fail('A review changed. No replacement round was activated.',409)
            await db.audit_logs.insert_one({'tenant_id':process.tenant_of(user),'event':'performance.v3.peer_round.activated','entity_id':round['id'],'actor_id':user['id'],'timestamp':now,
                'metadata':{'reason':reason,'preview_id':reference_id,'original_record_count':len(backups),'assignments':len(new_tasks),'seed':plan['seed']}},session=session)
    cycle=await process.cycle(db,user,reference)
    if cycle.get('peer_round_id')!=round['id']:flow.fail('Activation could not be confirmed. Refresh before retrying.',409)
    return {'status':'Active','round':await detail(db,user,cycle)}


async def return_for_correction(db,user,reference,body):
    flow.require_hr(user);process.fields(body,{'task_id','reason','due_on'})
    cycle=await process.cycle(db,user,reference);round=await active(db,user,cycle)
    if cycle.get('status')!='Open' or not round or round.get('status')!='Active':flow.fail('Choose an active replacement peer-review round.',409)
    reason=flow.text(body.get('reason'),'correction reason',1500)
    if len(reason)<10:flow.fail('Explain the correction in at least ten characters.')
    try:
        due=date.fromisoformat(body.get('due_on',''))
        if due<process.today():raise ValueError()
    except (ValueError,TypeError):flow.fail('Choose a correction deadline today or later.')
    if not isinstance(body.get('task_id'),str) or not ObjectId.is_valid(body['task_id']):flow.fail('Choose a submitted replacement task.')
    task=await db.performance_peer_tasks.find_one(process.scoped(user,{'id':body.get('task_id'),'round_id':round['id']}))
    if not task or task['status']!='Submitted':flow.fail('Choose a submitted task from the replacement round.',409)
    if task['reviewer_employee_id'] in process.user_employee_aliases(user):flow.fail('Another HR approver must return your own peer review.',403)
    child_id=process.key('peer-correction',process.tenant_of(user),task['id'])
    if task['id'] in round.get('superseded_task_ids',[]):
        child=await db.performance_peer_tasks.find_one({'_id':child_id})
        if not child:flow.fail('The correction needs administrator recovery.',409)
        return {'status':'Returned','task_id':child['id'],'already_returned':True}
    response=await db.performance_peer_responses.find_one(process.scoped(user,{'_id':process.key('v3-response',process.tenant_of(user),task['id']),'round_id':round['id']}))
    if not response:flow.fail('The submitted response needs recovery before it can be returned.',409)
    review=await db.performance_reviews.find_one(process.scoped(user,{'id':task['review_id']}))
    reviewer=await process.find_employee(db,task['reviewer_employee_id'],process.tenant_of(user))
    if not review or review.get('status') in {'Archived','Cancelled'} or not reviewer or not planner.eligible(reviewer):flow.fail('The reviewer or review is no longer eligible for correction. Existing work is preserved.',409)
    if round.get('collection_closed_at'):flow.fail('HR has closed replacement collection. Existing answers are preserved.',409)
    if review.get('peer_replacement_frozen'):flow.fail('HR has frozen these replacement responses for result reconciliation. Existing answers are preserved.',409)
    if review.get('peer_replacement_round_id')!=round['id'] or not review.get('peer_reconciliation_required'):flow.fail('Replacement results are already reconciled or need administrator recovery. Existing responses are preserved.',409)
    draft={key:deepcopy(response[key]) for key in ('scores','retain','strengthens_team','more_effective') if key in response}
    child={**{key:value for key,value in task.items() if key in ('tenant_id','cycle_id','round_id','review_id','employee_id','reviewer_employee_id','system_relationship')},
           '_id':child_id,'id':str(child_id),'status':'Assigned','due_on':due.isoformat(),'draft':draft,'returned_reason':reason,'supersedes_task_id':task['id'],'created_at':flow.now()}
    async with await db.client.start_session() as session:
        async with session.start_transaction():
            if await db.system_settings.find_one({'_id':round['_id']},session=session)!=round:flow.fail('Round changed. Refresh before returning a review.',409)
            await db.performance_peer_tasks.insert_one(child,session=session)
            await db.notifications.insert_one(task_notice(review,child),session=session)
            await db.system_settings.update_one({'_id':round['_id']},{'$set':{'superseded_task_ids':[*round.get('superseded_task_ids',[]),task['id']],
                'collection_ends_on':max(round.get('collection_ends_on',round['due_on']),due.isoformat())}},session=session)
            await db.audit_logs.insert_one({'tenant_id':process.tenant_of(user),'event':'performance.v3.peer.returned','entity_id':child['id'],'actor_id':user['id'],'timestamp':flow.now(),
                'metadata':{'reason':reason,'round_id':round['id'],'original_task_id':task['id'],'due_on':due.isoformat()}},session=session)
    return {'status':'Returned','task_id':child['id']}


async def submit_response(db,user,task,response,late_submission=None):
    """Atomic completion for replacement tasks; the original-round writer is unchanged."""
    async with await db.client.start_session() as session:
        async with session.start_transaction():
            round=await db.system_settings.find_one(process.scoped(user,{'_id':ObjectId(task['round_id']),'category':CATEGORY}),session=session)
            if not round or round.get('collection_closed_at'):flow.fail('HR has closed replacement collection. Existing answers are preserved.',409)
            current=await db.performance_peer_tasks.find_one({'_id':task['_id']},session=session)
            if not current or current.get('status')!='Assigned' or current.get('round_id')!=task['round_id']:flow.fail('This replacement task has already changed. Refresh before retrying.',409)
            result=await db.performance_peer_tasks.update_one({'_id':task['_id'],'status':'Assigned'},{'$set':{'status':'Submitting'}},session=session)
            if result.modified_count!=1:flow.fail('This replacement review is already being submitted.',409)
            await db.performance_peer_responses.insert_one(response,session=session)
            await db.performance_peer_tasks.update_one({'_id':task['_id'],'status':'Submitting'},{'$set':{'status':'Submitted',**({'late_submission':late_submission} if late_submission else {})},'$unset':{'draft':''}},session=session)
            await db.audit_logs.insert_one({'tenant_id':process.tenant_of(user),'event':'performance.v3.peer.completed','entity_id':task['id'],'actor_id':user['id'],'timestamp':flow.now(),
                'metadata':{'cycle_id':task['cycle_id'],'round_id':task['round_id'],**({'deadline_override':late_submission} if late_submission else {})}},session=session)
    return {'status':'Submitted'}
