"""Bulk orchestration reuses individual reconciliation guards and versioned backups."""
from copy import deepcopy
from bson import ObjectId
from fastapi import HTTPException
from utils import performance_v3 as process,performance_workflows as flow,peer_rounds,peer_reconciliation as reconcile
CATEGORY='performance_peer_bulk_reconciliation'

async def prepare(db,user,reference,body):
 flow.require_hr(user);process.fields(body,{'reason','confirmed','retain_previous_when_empty','manager_score_final'})
 if 'retain_previous_when_empty' in body and type(body['retain_previous_when_empty']) is not bool:flow.fail('Choose whether to retain previous results.')
 if 'manager_score_final' in body and type(body['manager_score_final']) is not bool:flow.fail('Choose the final scoring policy.')
 if body.get('confirmed') is not True:flow.fail('Confirm closing collection and excluding outstanding responses.')
 reason=flow.text(body.get('reason'),'collection closure reason',4000)
 if len(reason)<10:flow.fail('Explain collection closure in at least ten characters.')
 cycle=await process.cycle(db,user,reference);round=await peer_rounds.active(db,user,cycle)
 if not round or round.get('status')!='Active' or cycle.get('status')!='Open':flow.fail('No active replacement round is available.',409)
 if not round.get('collection_closed_at'):
  async with await db.client.start_session() as session:
   async with session.start_transaction():
    if await db.system_settings.find_one({'_id':round['_id']},session=session)!=round:flow.fail('The round changed. Refresh before closing.',409)
    await db.removed_employee_records.insert_one({'tenant_id':process.tenant_of(user),'source_collection':'system_settings','kind':'peer_collection_closure','original':deepcopy(round),'created_at':flow.now()},session=session)
    await db.system_settings.update_one({'_id':round['_id']},{'$set':{'collection_closed_at':flow.now(),'collection_closed_by':user['id'],'collection_closed_reason':reason}},session=session)
    await db.audit_logs.insert_one({'tenant_id':process.tenant_of(user),'event':'performance.v3.peer_collection.closed','entity_id':round['id'],'actor_id':user['id'],'timestamp':flow.now(),'metadata':{'reason':reason,'original_due_on':round['due_on']}},session=session)
 rows=await db.performance_reviews.find(process.scoped(user,{'peer_replacement_round_id':round['id']})).to_list(None)
 entries=[]
 for row in rows:
  reuse=None
  if not row.get('peer_reconciliation_required'):
   if body.get('manager_score_final') and row.get('final_score_policy')=='manager_submitted_kpi' and not flow.released(row):
    key=row.get('peer_result_candidate_id')
    reuse=await db.system_settings.find_one(process.scoped(user,{'_id':ObjectId(key),'category':reconcile.CATEGORY,'review_id':row['id'],'round_id':round['id']})) if isinstance(key,str) and ObjectId.is_valid(key) else None
   elif not (body.get('manager_score_final') and row.get('final_score_policy')!='manager_submitted_kpi'):
    entries.append({'review_id':row['id'],'status':'Already reconciled'});continue
  try:
   candidate=reconcile.view(reuse) if reuse else await reconcile.prepare(db,user,row['id'],{'expected_version':row['version'],'retain_previous_when_empty':body.get('retain_previous_when_empty',False),'manager_score_final':body.get('manager_score_final',False)})
   entries.append({'review_id':row['id'],'employee_name':candidate['employee_name'],'candidate_id':candidate['id'],'status':'Ready','response_count':candidate['response_count'],'was_released':candidate['was_released'],
    'manager_score_final':candidate.get('manager_score_final',False),'retained_previous_360':candidate.get('retained_previous_360',False),'replacement_response_count':candidate.get('replacement_response_count',candidate['response_count']),'previous_score':candidate['old_results'].get('overall_score'),'proposed_score':candidate['new_results']['overall_score'],'unresolved_dispute':candidate.get('unresolved_dispute',False)})
  except HTTPException as error:
   if error.status_code not in {400,403,404,409,422}:raise
   employee=await process.find_employee(db,row['employee_id'],process.tenant_of(user))
   entries.append({'review_id':row['id'],'employee_name':(employee or {}).get('full_name','Employee'),'status':'Blocked','reason':str(error.detail)})
 identity=process.key('peer-bulk-result',process.tenant_of(user),round['id'],user['id'])
 batch={'id':str(identity),'tenant_id':process.tenant_of(user),'category':CATEGORY,'cycle_id':cycle['id'],'round_id':round['id'],'prepared_by':user['id'],'entries':entries,'prepared_at':flow.now()}
 await db.system_settings.update_one({'_id':identity},{'$set':batch},upsert=True)
 return batch

async def approve(db,user,reference,body):
 flow.require_hr(user);process.fields(body,{'batch_id','confirmed','notes','release_ready'})
 if body.get('confirmed') is not True:flow.fail('Confirm the bulk results preview before approval.')
 if 'release_ready' in body and type(body['release_ready']) is not bool:flow.fail('Choose whether to release ready reviews.')
 notes=flow.text(body.get('notes'),'bulk reconciliation note',4000)
 if len(notes)<10:flow.fail('Explain the bulk reconciliation in at least ten characters.')
 identity=body.get('batch_id')
 if not isinstance(identity,str) or not ObjectId.is_valid(identity):flow.fail('Choose a prepared batch.')
 batch=await db.system_settings.find_one(process.scoped(user,{'_id':ObjectId(identity),'category':CATEGORY,'cycle_id':reference}))
 if not batch or batch['prepared_by']!=user['id']:flow.fail('Prepare your own bulk preview first.',409)
 results=[]
 for entry in batch['entries']:
  if entry['status']!='Ready' or entry.get('unresolved_dispute'):
   results.append({**entry,'status':'Blocked' if entry.get('unresolved_dispute') else entry['status']});continue
  try:
   result=await reconcile.approve(db,user,entry['review_id'],{'candidate_id':entry['candidate_id'],'confirmed':True,'notes':notes})
   if body.get('release_ready'):
    from utils.performance_v3_reviews import release
    current=await db.performance_reviews.find_one(process.scoped(user,{'id':entry['review_id']}))
    if not flow.released(current):
     try:
      await release(db,user,entry['review_id'],{'expected_version':current['version'],'late_reason':notes,**({'administrative_override':True} if entry.get('manager_score_final') else {})})
      result['status']='Released'
     except HTTPException as error:
      if error.status_code not in {400,403,404,409,422}:raise
      results.append({**entry,'status':'Approved - release pending','reason':str(error.detail)});continue
    else:result['status']='Released'
   results.append({**entry,'status':result['status']})
  except HTTPException as error:
   if error.status_code not in {400,403,404,409,422}:raise
   results.append({**entry,'status':'Blocked','reason':str(error.detail)})
 await db.system_settings.update_one({'_id':ObjectId(identity)},{'$set':{'last_results':results,'last_approved_at':flow.now()}})
 return {'status':'Processed','entries':results}
