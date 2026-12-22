"""Explicit HR-only replacement result previews and versioned publication.

Preparation freezes the effective peer response set; it never changes scores.
Approval archives the complete prior review and updates only derived results.
All mutations run under the integrity lock and use database transactions.
"""
from copy import deepcopy
import hashlib
import json
import secrets
import uuid
from bson import ObjectId
from utils import performance_v3 as process, performance_workflows as flow, performance_v3_scoring as scoring, peer_rounds
from utils.runtime_controls import outbound_email_enabled

CATEGORY='performance_peer_reconciliation'


def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,default=str).encode()).hexdigest()


def source_fingerprint(row,cycle):
    return digest({'version':row['version'],'a':row.get('section_a_score'),'c':row.get('section_c_score'),
                   'feedback':cycle.get('company_feedback') if row.get('section_c_score') is None else None})


def response_fingerprint(rows):return digest(sorted(rows,key=lambda r:str(r['_id'])))


def view(candidate,hide_peer=False):
    result={key:deepcopy(candidate[key]) for key in ('id','review_id','round_id','employee_name','status','prepared_at','old_results','new_results','was_released','response_count','source_version','unresolved_dispute','retained_previous_360','replacement_response_count','manager_score_final') if key in candidate}
    for field in ('comments','strengthens_team','more_effective'):
        secrets.SystemRandom().shuffle(result['new_results']['peer_summary'].get(field,[]))
    if hide_peer:
        result['new_results']['peer_summary']={}
        result['new_results']['section_b_score']=None
        result['new_results']['nine_box_placement']=None
        if not candidate.get('was_released'):
            result['old_results']['section_b_score']=None
            result['old_results']['nine_box_placement']=None
    return result


async def context(db,user,reference,manager_certified=False):
    flow.require_hr(user)
    row,employee=await process.record(db,user,reference)
    if user.get('employee_id') in process.reference_ids(employee):
        if not manager_certified:flow.fail('Another HR approver must reconcile your review.',403)
        if not row.get('manager_submitted_at') or not row.get('line_manager_id') or row['line_manager_id'] in process.reference_ids(employee):flow.fail('An independently submitted manager assessment is required for administrative publication.',409)
    cycle=await process.cycle(db,user,row['cycle_id']);round=await peer_rounds.active(db,user,cycle)
    if not round or row.get('peer_replacement_round_id')!=round['id']:flow.fail('This review has no active replacement 360 round.',409)
    return row,employee,cycle,round


async def prepare(db,user,reference,body):
    process.fields(body,{'expected_version','retain_previous_when_empty','manager_score_final'})
    if 'retain_previous_when_empty' in body and type(body['retain_previous_when_empty']) is not bool:flow.fail('Choose whether to retain previous results.')
    manager_final=body.get('manager_score_final') is True
    if 'manager_score_final' in body and type(body['manager_score_final']) is not bool:flow.fail('Choose the final scoring policy.')
    row,employee,cycle,round=await context(db,user,reference,manager_certified=manager_final)
    if row.get('version')!=body.get('expected_version'):flow.fail('This review changed. Refresh before preparing revised results.',409)
    if not row.get('peer_reconciliation_required') and not (manager_final and row.get('final_score_policy')!='manager_submitted_kpi'):flow.fail('This replacement result has already been reconciled.',409)
    if cycle.get('status')!='Open' or round.get('status')!='Active':flow.fail('The replacement round is not available for reconciliation.',409)
    if not round.get('collection_closed_at') and not row.get('peer_replacement_frozen') and process.today().isoformat()<=round.get('collection_ends_on',round['due_on']):flow.fail('Wait until the replacement collection deadline, including correction extensions, has passed.',409)
    if row.get('status') not in {'Manager_Submitted','HR_Reviewed','Completed'} or not row.get('manager_assessment'):flow.fail('Complete the manager assessment before preparing revised results.',409)
    a=float(scoring.number(row.get('section_a_score'),1,3))
    responses=await db.performance_peer_responses.find(process.scoped(user,{'review_id':row['id'],**peer_rounds.response_filter(user,round)})).to_list(None)
    retained=not responses and body.get('retain_previous_when_empty') is True
    previous=row.get('peer_summary')
    unavailable=manager_final and (len(responses) in {1,2} or (not responses and (not retained or not isinstance(previous,dict) or previous.get('score') is None or row.get('section_b_score') is None)))
    if unavailable:retained=False
    baseline=None
    if unavailable:
        peer={'score':None,'response_count':len(responses),'feedback_status':'Insufficient replacement feedback; manager score released separately'}
    elif retained:
        previous=row.get('peer_summary')
        if not isinstance(previous,dict) or previous.get('score') is None or row.get('section_b_score') is None:
            flow.fail('No replacement feedback and no validated previous 360 result is available. Existing scores remain unchanged.',409)
        score=float(scoring.number(row['section_b_score'],1,3))
        if float(scoring.number(previous['score'],1,3))!=score:flow.fail('The previous 360 result needs an integrity review.',409)
        old_responses=await db.performance_peer_responses.find(process.scoped(user,{'review_id':row['id'],'round_id':{'$exists':False}})).to_list(None)
        if (previous.get('response_count') or 0)<3 and len(old_responses)<3:flow.fail('The previous 360 result does not have three verified responses.',409)
        peer=deepcopy(previous)
        baseline=digest({'summary':previous,'score':row['section_b_score']})
    else:
        peer=scoring.section_b(responses,[item['score'] for item in (row.get('self_assessment') or {}).get('values',[])],allow_missing_self=manager_final)
        peer['response_count']=len(responses)
        for field in ('comment','strengthens_team','more_effective'):
            peer['comments' if field=='comment' else field]=[response[field].strip() for response in responses if isinstance(response.get(field),str) and response[field].strip()]
    if row.get('section_c_score') is not None:c=float(scoring.number(row['section_c_score'],1,3))
    elif manager_final:c=None
    else:
        feedback=cycle.get('company_feedback')
        if not feedback:flow.fail('Record verified company NPS/CSAT before preparing the revised assessment.',409)
        c=scoring.section_c(feedback['nps'],feedback['csat'])
    from routes.performance import get_rating
    overall=a if manager_final else scoring.final(a,peer['score'],c)
    source=source_fingerprint(row,cycle);response_hash=digest({'replacement':response_fingerprint(responses),'previous':baseline}) if retained else response_fingerprint(responses)
    identity=process.key('peer-result-candidate',process.tenant_of(user),round['id'],row['id'],source,response_hash,*(['manager-final'] if manager_final else []))
    previous=await db.system_settings.find_one({'_id':identity,'tenant_id':process.tenant_of(user),'category':CATEGORY})
    if previous:return view(previous,hide_peer=user.get('employee_id') in process.reference_ids(employee) and not flow.released(row))
    candidate={'_id':identity,'id':str(identity),'tenant_id':process.tenant_of(user),'category':CATEGORY,'review_id':row['id'],'round_id':round['id'],
        'employee_name':employee.get('full_name'),'status':'Prepared','prepared_at':flow.now(),'prepared_by':user['id'],'source_version':row['version'],
        'source_fingerprint':source,'response_fingerprint':response_hash,'response_count':peer.get('response_count',len(old_responses) if retained else len(responses)),'replacement_response_count':len(responses),'retained_previous_360':retained,'manager_score_final':manager_final,'previous_360_fingerprint':baseline,'was_released':flow.released(row),
        'unresolved_dispute':(row.get('dispute') or {}).get('status')=='Pending_HR',
        'old_results':{key:row.get(key) for key in ('section_a_score','section_b_score','section_c_score','overall_score','rating','nine_box_placement')},
        'new_results':{'section_a_score':a,'section_b_score':peer['score'],'section_c_score':c,'overall_score':overall,'rating':get_rating(overall),'nine_box_placement':scoring.placement(a,peer['score']) if peer['score'] is not None else None,'peer_summary':peer,'final_score_policy':'manager_submitted_kpi' if manager_final else 'weighted_50_30_20'}}
    async with await db.client.start_session() as session:
        async with session.start_transaction():
            if await db.performance_reviews.find_one({'_id':row['_id']},session=session)!=row or await db.system_settings.find_one({'_id':round['_id']},session=session)!=round:flow.fail('The review or round changed. Refresh before preparing.',409)
            await db.system_settings.insert_one(candidate,session=session)
            await db.performance_reviews.update_one({'_id':row['_id']},{'$set':{'peer_replacement_frozen':True,'peer_result_candidate_id':candidate['id'],**({'peer_reconciliation_required':True} if manager_final else {})}},session=session)
            await db.audit_logs.insert_one({'tenant_id':process.tenant_of(user),'event':'performance.v3.peer_result.prepared','entity_id':row['id'],'actor_id':user['id'],'timestamp':flow.now(),
                'metadata':{'round_id':round['id'],'candidate_id':candidate['id'],'response_count':len(responses)}},session=session)
    return view(candidate,hide_peer=user.get('employee_id') in process.reference_ids(employee) and not flow.released(row))


async def hr_notices(db,row,event,title):
    subject=await process.find_employee(db,row['employee_id'],process.tenant_of(row))
    needs_gm=bool(subject and await db.users.find_one(process.scoped(row,{'employee_id':{'$in':process.reference_ids(subject)},'role':{'$in':['hr_admin','hr_manager']},'is_active':{'$ne':False}})))
    result=[]
    for role in ('hr_admin','hr_manager','general_manager'):
        identity=process.key('v3-hr',process.tenant_of(row),row['id'],event,role)
        result.append({'_id':identity,'id':str(identity),'tenant_id':process.tenant_of(row),'category':'Performance','recipient_role':role,'title':title,
            'message':'Open the authorized review for reconciliation follow-up.','data':{'performance_review_id':row['id'],'employee_id':row['employee_id'],'cycle_id':row['cycle_id'],'performance_v3':True,'performance_event':event},
            'is_read':False,'created_at':flow.now(),'v3_email_pending':outbound_email_enabled() and (role!='general_manager' or needs_gm)})
    return result


async def approve(db,user,reference,body):
    process.fields(body,{'candidate_id','confirmed','notes'})
    candidate_ref=body.get('candidate_id')
    certificate=await db.system_settings.find_one(process.scoped(user,{'_id':ObjectId(candidate_ref),'category':CATEGORY,'review_id':reference})) if isinstance(candidate_ref,str) and ObjectId.is_valid(candidate_ref) else None
    row,employee,cycle,round=await context(db,user,reference,manager_certified=bool(certificate and certificate.get('manager_score_final')))
    if body.get('confirmed') is not True:flow.fail('Confirm the revised result preview before approving it.')
    notes=flow.text(body.get('notes'),'reconciliation and release note',4000)
    if len(notes)<10:flow.fail('Explain the reconciliation in at least ten characters.')
    candidate_id=body.get('candidate_id')
    if not isinstance(candidate_id,str) or not ObjectId.is_valid(candidate_id):flow.fail('Choose a prepared result preview.')
    candidate=await db.system_settings.find_one(process.scoped(user,{'_id':ObjectId(candidate_id),'category':CATEGORY,'review_id':row['id'],'round_id':round['id']}))
    if not candidate:flow.fail('Revised result preview not found.',404)
    if candidate['status'] in {'Approved','Published'} and row.get('peer_result_candidate_id')==candidate_id and row.get('peer_result_round_id')==round['id']:
        return {'status':candidate['status'],'already_approved':True,'review':process.projection(row,user,employee)}
    if cycle.get('status')!='Open' or round.get('status')!='Active' or not row.get('peer_reconciliation_required') or not row.get('peer_replacement_frozen'):flow.fail('This result is not awaiting reconciliation.',409)
    if candidate['source_fingerprint']!=source_fingerprint(row,cycle):flow.fail('The source assessment changed. Prepare a fresh preview; the frozen peer responses remain preserved.',409)
    responses=await db.performance_peer_responses.find(process.scoped(user,{'review_id':row['id'],**peer_rounds.response_filter(user,round)})).to_list(None)
    if candidate.get('retained_previous_360'):
        baseline=digest({'summary':row.get('peer_summary'),'score':row.get('section_b_score')})
        actual=digest({'replacement':response_fingerprint(responses),'previous':baseline})
        if responses or baseline!=candidate.get('previous_360_fingerprint') or actual!=candidate['response_fingerprint']:flow.fail('The retained 360 source changed. Prepare a fresh preview.',409)
    elif (len(responses)<3 and not candidate.get('manager_score_final')) or candidate['response_fingerprint']!=response_fingerprint(responses):flow.fail('The frozen response set needs administrator recovery. No result was changed.',409)
    was_released=flow.released(row)
    if was_released and not row.get('meeting_completed_at') and not candidate.get('manager_score_final'):flow.fail('Confirm the existing review meeting before releasing revised results.',409)
    if (row.get('dispute') or {}).get('status')=='Pending_HR':flow.fail('Resolve the existing written dispute before approving revised results.',409)
    revision=int(row.get('result_revision') or 0)+1;now=flow.now()
    backup_id=process.key('peer-result-version',process.tenant_of(user),row['id'],candidate_id)
    history=[*deepcopy(row.get('result_revision_history') or []),{'revision':int(row.get('result_revision') or 0),'backup_id':str(backup_id),'recorded_at':now,'was_released':was_released,'released_at':row.get('released_at'),'round_id':row.get('peer_result_round_id') or 'original'}]
    # Section A and any existing Section C are copied unchanged; only B drives the new total.
    update={key:deepcopy(value) for key,value in candidate['new_results'].items() if key!='section_a_score'}
    update.update(peer_reconciliation_required=False,peer_result_round_id=round['id'],peer_replacement_frozen=True,peer_reconciled_at=now,peer_reconciled_by=user['id'],peer_result_source='previous_360' if candidate.get('retained_previous_360') else 'replacement_360',
                  peer_reconciliation_note=notes,result_revision=revision,result_revision_history=history,status='Completed' if was_released else 'HR_Reviewed',hr_reviewed_at=now)
    if not row.get('hr_summary'):update['hr_summary']=notes
    next_row={**row,**update}
    from utils.performance_v3_reviews import acknowledgement_due,release_outcomes
    if was_released:
        due=await acknowledgement_due(db,user,employee)
        additional=await release_outcomes(db,user,next_row,employee)
        for outcome in additional:outcome['key']=f'peer-r{revision}-'+outcome['key']
        update.update(released_at=now,released_by=user['id'],ack_due_on=due.isoformat(),acknowledged_at=None,dispute=None,late_release_reason=notes,
                      outcomes=[*deepcopy(row.get('outcomes') or []),*additional],
                      compensation_handoff={'final_score':update['overall_score'],'company_scorecard_required':80,'values_hold':update['nine_box_placement']=='Culture_Risk' or update.get('section_b_score') is None,'status':'Pending_Finance_Review','result_revision':revision},
                      compensation_handoff_history=[*deepcopy(row.get('compensation_handoff_history') or []),*([deepcopy(row['compensation_handoff'])] if row.get('compensation_handoff') else [])])
    next_row={**row,**update};next_version=str(uuid.uuid4());update['version']=next_version;update['updated_at']=now
    notices=await hr_notices(db,next_row,'peer-result-reconciled:'+candidate_id,'Replacement 360 results reconciled; review follow-up actions')
    if was_released:
        notices.append(process.notice_document(next_row,'peer-results-revised:'+candidate_id,'employee',row['employee_id'],'Your revised performance review is released; please acknowledge it'))
    else:
        manager=await process.find_employee(db,employee.get('line_manager_id'),process.tenant_of(user)) if employee.get('line_manager_id') else None
        if manager and row.get('line_manager_id') in process.reference_ids(manager):
            notices.append(process.notice_document(next_row,'meeting-needed:'+candidate_id,'employee',row['line_manager_id'],'Replacement 360 assessment approved; propose the review meeting'))
    async with await db.client.start_session() as session:
        async with session.start_transaction():
            if await db.performance_reviews.find_one({'_id':row['_id']},session=session)!=row or await db.system_settings.find_one({'_id':round['_id']},session=session)!=round:flow.fail('Review or round changed. Refresh before approval.',409)
            await db.removed_employee_records.insert_one({'_id':backup_id,'tenant_id':process.tenant_of(user),'source_collection':'performance_reviews','kind':'performance_result_version','original':row,
                'repair_id':round['id'],'candidate_id':candidate_id,'created_at':now},session=session)
            result=await db.performance_reviews.update_one({'_id':row['_id'],'version':row['version']},{'$set':update},session=session)
            if result.modified_count!=1:flow.fail('The review changed. No result was published.',409)
            state='Published' if was_released else 'Approved'
            await db.system_settings.update_one({'_id':candidate['_id']},{'$set':{'status':state,'approved_at':now,'approved_by':user['id'],'approval_note':notes,'result_revision':revision}},session=session)
            await db.notifications.insert_many(notices,session=session)
            remaining=await db.performance_reviews.find_one(process.scoped(user,{'peer_replacement_round_id':round['id'],'peer_reconciliation_required':True}),session=session)
            if not remaining:await db.system_settings.update_one({'_id':round['_id']},{'$set':{'status':'Reconciled','reconciled_at':now}},session=session)
            await db.audit_logs.insert_one({'tenant_id':process.tenant_of(user),'event':'performance.v3.peer_result.'+state.lower(),'entity_id':row['id'],'actor_id':user['id'],'timestamp':now,
                'metadata':{'round_id':round['id'],'candidate_id':candidate_id,'backup_id':str(backup_id),'revision':revision,'note':notes}},session=session)
    saved=await db.performance_reviews.find_one({'_id':row['_id']})
    return {'status':state,'review':process.projection(saved,user,employee)}


async def history(db,user,reference):
    row,employee=await process.record(db,user,reference)
    snapshots=await db.removed_employee_records.find(process.scoped(user,{'source_collection':'performance_reviews','kind':'performance_result_version','original.id':row['id']})).sort('created_at',-1).to_list(None)
    result=[]
    for snapshot in snapshots:
        original=snapshot['original'];visible=process.projection(original,user,employee)
        result.append({'revision':int(original.get('result_revision') or 0),'round_id':original.get('peer_result_round_id') or 'original','was_released':flow.released(original),
            **{key:deepcopy(visible[key]) for key in ('released_at','section_a_score','section_b_score','section_c_score','overall_score','rating','nine_box_placement','peer_summary','ack_due_on','acknowledged_at','dispute') if key in visible}})
    return {'versions':result}
