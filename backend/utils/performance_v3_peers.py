"""Anonymous peer submissions with separate assignment/completion tracking.

No HTTP endpoint exposes individual responses. Call mutations under the existing
integrity lock. An interrupted Submitting task fails closed for operator review.
"""
from datetime import date
from pymongo.errors import DuplicateKeyError

from utils import performance_v3 as process, performance_v3_scoring as scoring
from utils import performance_workflows as flow
from utils.employee_access import personal_grant, reference_ids
from utils.employee_integrity import employee_key
from utils import peer_rounds, peer_round_preview


def collection_state(review, window, original_due_on=None):
    state={'can_submit':False,'is_late':False,'late_submit_until':None,'unavailable_reason':None}
    if not review or review.get('status') in {'Archived','Cancelled'}:
        state['unavailable_reason']='No eligible review is assigned to this colleague in this cycle.'
        return state
    if review.get('peer_summary') or review.get('released_at') or review.get('status') in {'HR_Reviewed','Completed'}:
        state['unavailable_reason']='Peer results are already finalized for this colleague.'
        return state
    try:
        original=date.fromisoformat(review.get('peer_due_on') or original_due_on or window['peer_due_on'])
        cutoff=max(original,date.fromisoformat(review.get('manager_due_on') or window.get('manager_due_on') or original.isoformat()))
        end=review.get('review_due_on') or window.get('ends_on')
        if end:cutoff=min(cutoff,date.fromisoformat(end))
        state.update(is_late=process.today()>original,late_submit_until=cutoff.isoformat(),original_due_on=original.isoformat())
        if window.get('status')!='Open':state['unavailable_reason']='This review cycle is not open.'
        elif process.today()<date.fromisoformat(window['starts_on']):state['unavailable_reason']='Peer review has not opened yet.'
        elif process.today()>cutoff:state['unavailable_reason']='The late peer-review deadline has passed. Contact HR to check the cycle dates.'
        else:state['can_submit']=True
    except (KeyError,TypeError,ValueError):
        state['unavailable_reason']='HR needs to check the peer-review dates for this cycle.'
    return state


async def owned_task(db, user, reference):
    personal_grant(user, 'M05', write=True)
    employee = await process.self_employee(db, user)
    if not peer_round_preview.eligible(employee): flow.fail('Not eligible to submit staff peer assessments', 403)
    task = await db.performance_peer_tasks.find_one(process.scoped(user, {'id': reference, 'reviewer_employee_id': {'$in': reference_ids(employee)}}))
    if not task: flow.fail('Peer assessment not found', 404)
    if not task.get('round_id') and (process.ed(employee) or not process.fte(employee)): flow.fail('Not eligible for this earlier peer-review round',403)
    if task['employee_id'] in reference_ids(employee): flow.fail('Self peer-assessment is not permitted', 403)
    return task, employee


async def listing(db, user):
    personal_grant(user, 'M05')
    employee = await process.self_employee(db, user)
    if not peer_round_preview.eligible(employee): return []
    rows = await db.performance_peer_tasks.find(process.scoped(user, {'reviewer_employee_id': {'$in': reference_ids(employee)}})).to_list(None)
    result = []
    cycles={}
    rounds={}
    for row in rows:
        if row.get('status') in {'Archived','Cancelled'}: continue
        if row['cycle_id'] not in rounds:
            try:
                cycles[row['cycle_id']]=await process.cycle(db,user,row['cycle_id'])
                rounds[row['cycle_id']]=await peer_rounds.active(db,user,cycles[row['cycle_id']])
            except flow.HTTPException as error:
                if error.status_code in (404,409):continue
                raise
        round=rounds[row['cycle_id']]
        if round and not peer_rounds.effective(row,round):continue
        if not row.get('round_id') and process.ed(employee):continue
        subject = await process.find_employee(db, row['employee_id'], process.tenant_of(user))
        if not subject or not peer_round_preview.eligible(subject) or row['employee_id'] in reference_ids(employee): continue
        state={'can_submit':False,'unavailable_reason':'This peer review has already been submitted or is no longer editable.'}
        if row['status']=='Assigned':
            try:state=await collection_open(db,user,row)
            except flow.HTTPException as error:
                if error.status_code not in (404,409):raise
                state={'can_submit':False,'unavailable_reason':str(error.detail)}
        can_submit=state['can_submit']
        result.append({'id':row['id'],'cycle_id':row['cycle_id'],'employee_id':row['employee_id'],'employee_name':subject.get('full_name'),'department':subject.get('department'),
                       'role_title':subject.get('role_title'),'due_on':row['due_on'],'status':row['status'],'can_submit':can_submit,
                       'is_late':state.get('is_late',False),'late_submit_until':state.get('late_submit_until'),'unavailable_reason':state.get('unavailable_reason'),
                       'late_submission':row.get('late_submission'), 'started':bool(row.get('started_at')),'round_id':row.get('round_id'),'selection_mode':'automatic' if row.get('round_id') else 'manual','returned_reason':row.get('returned_reason'),'can_remove':can_submit and not row.get('round_id') and not row.get('started_at'),'draft':{key:value for key,value in (row.get('draft') or {}).items() if not row.get('round_id') or key!='relationship'} if can_submit and row.get('draft') is not None else None})
    return result


async def submit(db, user, reference, body):
    process.fields(body, {'scores', 'retain', 'relationship', 'comment', 'strengthens_team', 'more_effective', 'late_reason'})
    task, employee = await owned_task(db, user, reference)
    subject = await process.find_employee(db, task['employee_id'], process.tenant_of(user))
    if not subject or not peer_round_preview.eligible(subject): flow.fail('The colleague is no longer eligible for this review', 409)
    if task['status'] != 'Assigned': flow.fail('This task was already submitted or needs recovery', 409)
    state=await collection_open(db,user,task)
    late_reason=flow.text(body.get('late_reason'),'Reason for late peer review',4000) if state['is_late'] else None
    chosen = await db.performance_peer_tasks.find(process.scoped(user, {'cycle_id': task['cycle_id'], 'reviewer_employee_id': {'$in': reference_ids(employee)}, 'status': {'$in': ['Assigned', 'Submitted', 'Submitting']}})).to_list(None)
    if not task.get('round_id') and len({entry['employee_id'] for entry in chosen}) < 5: flow.fail('Choose at least five colleagues for this cycle before submitting peer reviews', 409)
    scores = body.get('scores')
    if not isinstance(scores, list) or len(scores) != 5: flow.fail('Complete all five values')
    scores = [float(scoring.number(value, 0, 10)) for value in scores]
    retain = scoring.number(body.get('retain'), 0, 10)
    if retain not in {0, 5, 10}: flow.fail('Choose Yes, Maybe or No for retention')
    relationship=task.get('system_relationship') if task.get('round_id') else body.get('relationship')
    if relationship not in {'Peer','Direct_Report','Cross_Functional','Upward','Downward'}: flow.fail('Choose your working relationship')
    comment = body.get('comment', '')
    if not isinstance(comment, str) or len(comment) > 4000: flow.fail('Comment must contain no more than 4,000 characters')
    comments = {}
    for field in ('strengthens_team', 'more_effective'):
        value = body.get(field, '')
        if not isinstance(value, str) or len(value) > 4000: flow.fail('Each comment must contain no more than 4,000 characters')
        comments[field] = value.strip()
    if task.get('round_id'):
        response={'_id':process.key('v3-response',process.tenant_of(user),task['id']),'tenant_id':process.tenant_of(user),
                  'review_id':task['review_id'],'cycle_id':task['cycle_id'],'round_id':task['round_id'],'scores':scores,'retain':float(retain),
                  'relationship':relationship,'comment':comment.strip(),**comments}
        return await peer_rounds.submit_response(db,user,task,response)
    # CAS prevents a second worker submitting the same assignment. Do not remove
    # this claim automatically following an uncertain database/network outcome.
    claimed = await db.performance_peer_tasks.update_one({'_id': task['_id'], 'status': 'Assigned'}, {'$set': {'status': 'Submitting'}})
    if not claimed.modified_count: flow.fail('This task is already being submitted', 409)
    identity = process.key('v3-response', process.tenant_of(user), task['id'])
    try:
        await db.performance_peer_responses.insert_one({
            '_id': identity, 'tenant_id': process.tenant_of(user), 'review_id': task['review_id'],
            'cycle_id': task['cycle_id'], 'scores': scores, 'retain': float(retain),
            'relationship':relationship, 'comment': comment.strip(), **comments, **({'round_id':task['round_id']} if task.get('round_id') else {}),
        })
    except DuplicateKeyError:
        flow.fail('This assessment already has a response; ask HR to check completion', 409)
    completed={'status':'Submitted'}
    if state['is_late']:completed['late_submission']={'reason':late_reason,'original_due_on':state['original_due_on'],'submitted_at':flow.now()}
    await db.performance_peer_tasks.update_one({'_id': task['_id'], 'status': 'Submitting'}, {'$set':completed, '$unset': {'draft': ''}})
    await flow.audit(db, user, 'performance.v3.peer.completed', {'id': task['id']}, cycle_id=task['cycle_id'])
    return {'status': 'Submitted'}


async def choices(db, user):
    personal_grant(user, 'M05')
    employee = await process.self_employee(db, user)
    if not process.enabled(employee) or process.ed(employee) or not process.fte(employee): return []
    windows = await db.performance_cycles.find(process.scoped(user, {'workflow_version': 3, 'status': 'Open'})).to_list(None)
    result = []
    colleagues = await db.employees.find(process.tenant_query(process.tenant_of(user))).to_list(None)
    for window in windows:
        if window.get('peer_round_id'):continue
        if process.today() < date.fromisoformat(window['starts_on']): continue
        reviews = await db.performance_reviews.find(process.scoped(user, {'cycle_id': window['id'], 'workflow_version': 3, 'status': {'$nin': ['Archived', 'Cancelled']}})).to_list(None)
        for colleague in colleagues:
            if not process.enabled(colleague) or employee_key(colleague) in reference_ids(employee): continue
            review = next((row for row in reviews if row['employee_id'] in reference_ids(colleague)), None)
            state=collection_state(review,window)
            eligible=bool(state['can_submit'] and process.fte(colleague))
            result.append({'employee_id': employee_key(colleague), 'employee_name': colleague.get('full_name'), 'department': colleague.get('department'), 'role_title': colleague.get('role_title'),
                           'cycle_id': window['id'], 'cycle_title': f"{window['cycle_type']} {window['cycle_year']}", 'review_id': review['id'] if eligible else None,
                           'is_late':state.get('is_late',False),'late_submit_until':state.get('late_submit_until'),
                           'unavailable_reason':None if eligible else state.get('unavailable_reason') or 'This colleague is not eligible for this review'})
    return result


async def choose(db, user, reference, body):
    process.fields(body, set())
    personal_grant(user, 'M05', write=True)
    employee = await process.self_employee(db, user)
    option = next((item for item in await choices(db, user) if item['review_id'] == reference), None)
    if not option: flow.fail('Choose a colleague with an open peer review', 409)
    review = await db.performance_reviews.find_one(process.scoped(user, {'id': reference}))
    await process.peer_task(db, user, review, employee, review['peer_due_on'])
    return {'status': 'Selected'}


async def remove(db, user, reference, body):
    process.fields(body, set())
    task, employee = await owned_task(db, user, reference)
    if task.get('round_id'):flow.fail('HR assigned these colleagues automatically. You cannot add or remove assignments.',409)
    if task['status'] != 'Assigned' or task.get('started_at'): flow.fail('Only an unstarted review can be removed', 409)
    await collection_open(db, user, task)
    # Once any review has been submitted, keep the chosen list at five or more.
    others = await db.performance_peer_tasks.find(process.scoped(user, {'cycle_id': task['cycle_id'], 'reviewer_employee_id': {'$in': reference_ids(employee)}})).to_list(None)
    if any(row['status'] in {'Submitted', 'Submitting'} for row in others) and len(others) <= 5:
        flow.fail('Keep at least five colleagues in this cycle', 409)
    await db.performance_peer_tasks.delete_one({'_id': task['_id'], 'status': 'Assigned', 'started_at': {'$exists': False}})
    return {'status': 'Removed'}


async def collection_open(db, user, task):
    window = await process.cycle(db, user, task['cycle_id'])
    review = await db.performance_reviews.find_one(process.scoped(user, {'id': task['review_id']}))
    round=await peer_rounds.active(db,user,window)
    if round:
        if not peer_rounds.effective(task,round):flow.fail('This earlier task is preserved in history. Open your current replacement peer-review assignment.',409)
        if window.get('status')!='Open' or round.get('status')!='Active':flow.fail('The replacement peer-review round is not open.',409)
        if not review or review.get('status') in {'Archived','Cancelled'}:flow.fail('This colleague no longer has an eligible review.',409)
        if review.get('peer_replacement_frozen'):flow.fail('HR has frozen these replacement responses for result reconciliation. Existing answers are preserved.',409)
        if review.get('peer_replacement_round_id')!=round['id'] or not review.get('peer_reconciliation_required'):flow.fail('Replacement results for this colleague have been finalized or need administrator recovery.',409)
        if not round['starts_on']<=process.today().isoformat()<=task['due_on']:flow.fail('This replacement peer-review task is outside its dates. Contact HR.',409)
        return {'can_submit':True,'is_late':False,'late_submit_until':task['due_on'],'original_due_on':task['due_on']}
    if task.get('round_id'):flow.fail('The replacement round needs administrator recovery.',409)
    state=collection_state(review,window,task.get('due_on'))
    if not state['can_submit']:flow.fail(state['unavailable_reason'],409)
    return state



async def draft(db, user, reference, body):
    process.fields(body, {'scores', 'retain', 'relationship', 'strengthens_team', 'more_effective', 'late_reason'})
    task, employee = await owned_task(db, user, reference)
    if task['status'] != 'Assigned': flow.fail('This peer review is final and cannot be edited', 409)
    await collection_open(db, user, task)
    scores = body.get('scores', [''] * 5)
    if not isinstance(scores, list) or len(scores) != 5: flow.fail('Provide five values scores')
    values = {'scores': [float(scoring.number(score, 0, 10)) if score not in ('', None) else '' for score in scores]}
    retain = body.get('retain', '')
    if retain not in ('', None) and scoring.number(retain, 0, 10) not in {0, 5, 10}: flow.fail('Choose Yes, Maybe or No for retention')
    values['retain'] = float(retain) if retain not in ('', None) else ''
    if not task.get('round_id') and body.get('relationship', 'Peer') not in {'Peer', 'Direct_Report', 'Cross_Functional'}: flow.fail('Choose your working relationship')
    if not task.get('round_id'):values['relationship'] = body.get('relationship', 'Peer')
    for field in ('strengthens_team', 'more_effective', 'late_reason'):
        value = body.get(field, '')
        if not isinstance(value, str) or len(value) > 4000: flow.fail('Each comment or reason must contain no more than 4,000 characters')
        values[field] = value
    await db.performance_peer_tasks.update_one({'_id': task['_id'], 'status': 'Assigned'}, {'$set': {'draft': values, 'started_at': task.get('started_at') or flow.now()}})
    return {'status': 'Draft saved'}


async def start(db, user, reference, body):
    process.fields(body, set())
    task, employee = await owned_task(db, user, reference)
    if task['status'] != 'Assigned': flow.fail('This peer review is final and cannot be edited', 409)
    await collection_open(db, user, task)
    await db.performance_peer_tasks.update_one({'_id': task['_id'], 'status': 'Assigned'}, {'$set': {'started_at': task.get('started_at') or flow.now()}})
    return {'status': 'Started'}
