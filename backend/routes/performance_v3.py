from fastapi import APIRouter, Request, BackgroundTasks, HTTPException
from database import get_db
from utils.auth import get_current_user
from utils.employee_integrity import integrity_write
from utils import performance_v3 as process, performance_v3_reviews as reviews
from utils import performance_v3_admin as admin, performance_v3_peers as peers, performance_v3_alignment as alignment

router = APIRouter(prefix='/v3', tags=['performance'])


@router.get('/setup')
async def setup(request: Request):
    return await admin.dashboard(get_db(), await get_current_user(request))


@router.get('/completion-overview')
async def completion_overview(request: Request):
    user=await get_current_user(request);db=get_db()
    overview=await admin.completion_overview(db,user)
    from utils.peer_completion_notices import sync
    await sync(db,user,overview)
    return overview


@router.get('/learning')
async def learning(request: Request):
    user = await get_current_user(request); db = get_db()
    from routes.surveys import FTE_ALIGNMENT_QUESTIONS
    from utils.performance_v3_scoring import VALUES, QUESTIONS
    team_cycles = []
    from utils.employee_access import personal_grant
    grant = personal_grant(user, 'M05')
    if grant.get('scope') in {'own_team', 'own_reports'} or user.get('role') in {'line_manager', 'general_manager', 'it_admin'}:
        team_rows = await db.performance_reviews.find(process.scoped(user, {'workflow_version': 3, 'status': {'$nin': ['Archived','Cancelled']}, 'line_manager_id': {'$in': process.user_employee_aliases(user)}})).to_list(None)
        for identifier in sorted({r['cycle_id'] for r in team_rows}):
            cycle = await process.cycle(db, user, identifier)
            team_cycles.append({'id': cycle['id'], 'title': f"{cycle['cycle_type']} {cycle['cycle_year']}"})
    automatic_cycles=await db.performance_cycles.find(process.scoped(user,{'workflow_version':3,'status':'Open','peer_round_id':{'$exists':True}})).to_list(None)
    return {'automatic_peer_cycles':[{'id':c['id'],'title':f"{c['cycle_type']} {c['cycle_year']}"} for c in automatic_cycles],'peers': await peers.listing(db, user), 'peer_choices': await peers.choices(db, user), 'alignment': await alignment.windows(db, user), 'team_cycles': team_cycles, 'questions': FTE_ALIGNMENT_QUESTIONS, 'values': VALUES, 'peer_questions': QUESTIONS}


@router.get('/cycles/{reference}/peer-round-preview')
async def saved_peer_round_preview(reference: str, request: Request):
    from utils import performance_workflows as flow
    user=await get_current_user(request); flow.require_hr(user)
    db=get_db(); cycle=await process.cycle(db,user,reference)
    from utils.peer_rounds import decorate,active
    round=await active(db,user,cycle)
    query={'category':'performance_peer_round_preview','cycle_id':cycle['id']}
    if round:
        from bson import ObjectId
        if not ObjectId.is_valid(round.get('preview_id','')):flow.fail('The active preview needs administrator recovery.',409)
        query['_id']=ObjectId(round['preview_id'])
    rows=await db.system_settings.find(process.scoped(user,query)).sort('created_at',-1).to_list(1)
    if round and not rows:flow.fail('The active preview needs administrator recovery.',409)
    return await decorate(db,user,cycle,rows[0]['plan']) if rows else None


@router.post('/cycles/{reference}/peer-round-preview')
async def peer_round_preview(reference: str, request: Request):
    # Deliberately outside mutate(): a preview must not trigger notification delivery.
    from utils.peer_round_preview import preview
    from utils import performance_workflows as flow
    user=await get_current_user(request); flow.require_hr(user)
    body=await request.json()
    if not isinstance(body,dict):raise HTTPException(422,'An object body is required')
    async with integrity_write(get_db()):
        plan=await preview(get_db(),user,reference,body)
        from utils.peer_rounds import decorate
        return await decorate(get_db(),user,await process.cycle(get_db(),user,reference),plan)


@router.post('/reviews/{reference}/peer-result-preview')
async def peer_result_preview(reference: str, request: Request):
    from utils.peer_reconciliation import prepare
    user=await get_current_user(request);body=await request.json()
    if not isinstance(body,dict):raise HTTPException(422,'An object body is required')
    async with integrity_write(get_db()):
        return await prepare(get_db(),user,reference,body)


@router.get('/reviews/{reference}/result-history')
async def result_history(reference: str, request: Request):
    from utils.peer_reconciliation import history
    return await history(get_db(),await get_current_user(request),reference)


@router.get('/cycles/{reference}/peer-email-status')
async def peer_email_status(reference: str, request: Request):
    from utils.peer_email_status import status
    return await status(get_db(),await get_current_user(request),reference)


@router.get('/evidence')
async def evidence(request: Request):
    return await process.evidence_options(get_db(), await get_current_user(request))


@router.get('/cycles/{reference}/alignment')
async def alignment_report(reference: str, request: Request):
    return await alignment.report(get_db(), await get_current_user(request), reference)


@router.get('/reviews/{reference}/saved-drafts')
async def saved_drafts(reference: str, request: Request):
    user = await get_current_user(request); db = get_db()
    row, employee = await process.record(db, user, reference, self_service=True)
    snapshots = await db.removed_employee_records.find(process.scoped(user, {'source_collection':'performance_reviews', 'original.id':row['id']})).sort('created_at', -1).to_list(20)
    result = []
    for snapshot in snapshots:
        original = snapshot.get('original') or {}
        if original.get('employee_id') not in process.reference_ids(employee): continue
        if original.get('self_assessment'):
            result.append({'recorded_at':snapshot.get('created_at'), 'assessment':original['self_assessment'], 'goals':original.get('section_a_kpis') or []})
    audits = await db.audit_logs.find(process.scoped(user, {'entity_id':row['id'], 'event':{'$in':['performance.v3.self.saved','performance.v3.self.submitted']}, 'metadata.before_self_assessment':{'$exists':True}})).sort('timestamp', -1).to_list(20)
    for audit in audits:
        if audit.get('metadata',{}).get('before_self_assessment'):
            result.append({'recorded_at':audit.get('timestamp'), 'assessment':audit['metadata']['before_self_assessment'], 'goals':row.get('section_a_kpis') or []})
    return {'drafts':result}


@router.post('/{kind}/{reference}/{action}')
async def mutate(kind: str, reference: str, action: str, request: Request, background_tasks: BackgroundTasks):
    user = await get_current_user(request); db = get_db(); body = await request.json()
    if not isinstance(body, dict): raise HTTPException(422, 'An object body is required')
    async with integrity_write(db):
        if kind == 'employees' and action == 'assign': result = await process.assign(db, user, reference, body)
        elif kind == 'cycles' and action == 'create': result = await process.create_cycle(db, user, body)
        elif kind == 'cycles' and action == 'open':
            process.fields(body, {'employee_ids'}); result = await process.open_cycle(db, user, reference, body.get('employee_ids'))
        elif kind == 'cycles' and action == 'peer-round-activate':
            from utils.peer_rounds import activate
            result=await activate(db,user,reference,body)
        elif kind == 'cycles' and action in {'company-score-preview','company-score-publish'}:
            from utils import company_score_revisions as company
            result=await (company.preview(db,user,reference,body) if action=='company-score-preview' else company.publish(db,user,reference,body))
        elif kind == 'cycles' and action in {'peer-bulk-prepare','peer-bulk-approve'}:
            from utils import peer_bulk_reconciliation as bulk
            result=await (bulk.prepare(db,user,reference,body) if action=='peer-bulk-prepare' else bulk.approve(db,user,reference,body))
        elif kind == 'cycles' and action == 'peer-round-return':
            from utils.peer_rounds import return_for_correction
            result=await return_for_correction(db,user,reference,body)
        elif kind == 'cycles' and action == 'archive': result = await process.archive(db, user, reference, body)
        elif kind == 'cycles' and action == 'feedback': result = await admin.company_feedback(db, user, reference, body)
        elif kind == 'cycles' and action == 'alignment-close': result = await alignment.close_collection(db,user,reference,body)
        elif kind == 'cycles' and action == 'alignment':
            process.fields(body, {'answers', 'late_reason'}); result = await alignment.submit(db, user, reference, body.get('answers'), body.get('late_reason'))
        elif kind == 'peers' and action == 'submit': result = await peers.submit(db, user, reference, body)
        elif kind == 'peers' and action == 'choose': result = await peers.choose(db, user, reference, body)
        elif kind == 'peers' and action == 'remove': result = await peers.remove(db, user, reference, body)
        elif kind == 'peers' and action == 'draft': result = await peers.draft(db, user, reference, body)
        elif kind == 'peers' and action == 'start': result = await peers.start(db, user, reference, body)
        elif kind == 'reviews' and action == 'peers': result = await admin.peers(db, user, reference, body)
        elif kind == 'reviews' and action == 'self': result = await reviews.self_assessment(db, user, reference, body)
        elif kind == 'reviews' and action == 'manager': result = await reviews.manager_assessment(db, user, reference, body)
        elif kind == 'reviews' and action == 'peer-reconcile-approve':
            from utils.peer_reconciliation import approve
            result=await approve(db,user,reference,body)
        elif kind == 'reviews' and action == 'compile': result = await reviews.compile_review(db, user, reference, body)
        elif kind == 'reviews' and action == 'correct': result = await reviews.correct_actuals(db, user, reference, body)
        elif kind == 'reviews' and action in {'propose', 'schedule', 'complete'}: result = await reviews.meeting(db, user, reference, body, action)
        elif kind == 'reviews' and action == 'release': result = await reviews.release(db, user, reference, body)
        elif kind == 'reviews' and action == 'acknowledge': result = await reviews.acknowledge(db, user, reference, body)
        elif kind == 'reviews' and action == 'followup': result = await admin.followup(db, user, reference, body)
        elif kind == 'reviews' and action == 'resolve-dispute': result = await admin.resolve_dispute(db, user, reference, body)
        else: raise HTTPException(404, 'Unknown performance action')
    from utils.performance_v3_reminders import deliver
    if kind=='peers' and action=='submit':
        from utils.peer_completion_notices import after_submission
        background_tasks.add_task(after_submission,db,process.tenant_of(user))
    background_tasks.add_task(deliver, db, process.tenant_of(user))
    return result
