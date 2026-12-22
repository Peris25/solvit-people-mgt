"""Atomic company-feedback revisions of already released annual results."""
from copy import deepcopy
from bson import ObjectId
from utils import performance_v3 as process,performance_v3_scoring as scoring,performance_workflows as flow,peer_reconciliation as history
CATEGORY='performance_company_score_revision'

async def source(db,user,reference):
 flow.require_hr(user)
 cycle=await process.cycle(db,user,reference)
 rows=await db.performance_reviews.find(process.scoped(user,{'cycle_id':cycle['id'],'workflow_version':3,'status':{'$nin':['Archived','Cancelled']}})).sort('id',1).to_list(None)
 if not rows:flow.fail('No reviews exist in this cycle.',409)
 return cycle,rows

def fingerprint(cycle,rows):return history.digest({'cycle':cycle,'reviews':rows})

def view(batch):return {k:deepcopy(batch[k]) for k in ('id','cycle_id','status','feedback','company_score','entries','blocked','reason')}

async def preview(db,user,reference,body):
 process.fields(body,{'nps','csat','source_reference','reason'})
 cycle,rows=await source(db,user,reference)
 nps=float(scoring.number(body.get('nps'),-100,100));csat=float(scoring.number(body.get('csat'),1,5))
 feedback={'nps':nps,'csat':csat,'source_reference':flow.text(body.get('source_reference'),'company feedback reference',1000)}
 reason=flow.text(body.get('reason'),'score revision reason',4000)
 if len(reason)<10:flow.fail('Explain the score update in at least ten characters.')
 c=scoring.section_c(nps,csat);entries=[];blocked=[]
 from routes.performance import get_rating
 for row in rows:
  employee=await flow.employee_access(db,user,row['employee_id'])
  message=None
  if not flow.released(row):message='The existing review must be released before revising its company score.'
  elif row.get('peer_reconciliation_required'):message='Finish the replacement 360 reconciliation first.'
  elif (row.get('dispute') or {}).get('status')=='Pending_HR':message='Resolve the existing written dispute first.'
  elif user.get('employee_id') in process.reference_ids(employee) and (not row.get('manager_submitted_at') or not row.get('line_manager_id') or row['line_manager_id'] in process.reference_ids(employee)):message='An independently submitted manager assessment is required.'
  try:
   a=float(scoring.number(row.get('section_a_score'),1,3));b=float(scoring.number(row.get('section_b_score'),1,3))
   if (row.get('peer_summary') or {}).get('response_count',0)<3:message='A validated 360 result with at least three responses is required.'
  except flow.HTTPException:message='The manager and approved 360 scores must both be available.'
  if message:blocked.append({'review_id':row['id'],'employee_name':employee.get('full_name'),'reason':message});continue
  overall=scoring.final(a,b,c)
  entries.append({'review_id':row['id'],'employee_name':employee.get('full_name'),'manager_score':a,'values_score':b,'previous_score':row.get('overall_score'),'company_score':c,'proposed_score':overall,'rating':get_rating(overall)})
 identity=process.key('company-score-revision',process.tenant_of(user),cycle['id'],fingerprint(cycle,rows),feedback,reason,user['id'])
 batch={'_id':identity,'id':str(identity),'tenant_id':process.tenant_of(user),'category':CATEGORY,'cycle_id':cycle['id'],'status':'Prepared','feedback':feedback,'company_score':c,'reason':reason,'entries':entries,'blocked':blocked,'source_fingerprint':fingerprint(cycle,rows),'prepared_by':user['id'],'prepared_at':flow.now()}
 existing=await db.system_settings.find_one({'_id':identity})
 if not existing:await db.system_settings.insert_one(batch)
 return view(existing or batch)

async def publish(db,user,reference,body):
 process.fields(body,{'preview_id','confirmed'})
 cycle,rows=await source(db,user,reference)
 if body.get('confirmed') is not True:flow.fail('Confirm the revised scores before publication.')
 key=body.get('preview_id')
 if not isinstance(key,str) or not ObjectId.is_valid(key):flow.fail('Choose a prepared company score preview.')
 batch=await db.system_settings.find_one(process.scoped(user,{'_id':ObjectId(key),'category':CATEGORY,'cycle_id':cycle['id'],'prepared_by':user['id']}))
 if not batch:flow.fail('Prepare a company score preview first.',409)
 if batch['status']=='Published':return view(batch)
 if batch['blocked'] or len(batch['entries'])!=len(rows):flow.fail('Resolve the flagged reviews before updating the entire cycle. No scores changed.',409)
 if batch['source_fingerprint']!=fingerprint(cycle,rows):flow.fail('The cycle or a review changed. Prepare a fresh preview before publication.',409)
 from utils.performance_v3_reviews import acknowledgement_due,release_outcomes
 now=flow.now();updates=[];backups=[];notices=[]
 for row in rows:
  entry=next(e for e in batch['entries'] if e['review_id']==row['id'])
  employee=await flow.employee_access(db,user,row['employee_id'])
  due=await acknowledgement_due(db,user,employee);revision=int(row.get('result_revision') or 0)+1
  backup_id=process.key('company-score-version',process.tenant_of(user),row['id'],batch['id'])
  update={'section_c_score':batch['company_score'],'overall_score':entry['proposed_score'],'rating':entry['rating'],'final_score_policy':'weighted_50_30_20','result_revision':revision,'company_score_revision_id':batch['id'],'released_at':now,'released_by':user['id'],'ack_due_on':due.isoformat(),'acknowledged_at':None,'dispute':None,'updated_at':now,'version':str(process.key('company-score-version-token',row['version'],batch['id'])),
   'company_feedback_snapshot':deepcopy(batch['feedback']),'result_revision_history':[*deepcopy(row.get('result_revision_history') or []),{'revision':int(row.get('result_revision') or 0),'backup_id':str(backup_id),'recorded_at':now,'was_released':True,'released_at':row.get('released_at'),'round_id':row.get('peer_result_round_id') or 'original'}]}
  additional=await release_outcomes(db,user,{**row,**update},employee)
  for item in additional:item['key']='company-r'+str(revision)+'-'+item['key']
  update['outcomes']=[*deepcopy(row.get('outcomes') or []),*additional]
  update['compensation_handoff_history']=[*deepcopy(row.get('compensation_handoff_history') or []),*([deepcopy(row['compensation_handoff'])] if row.get('compensation_handoff') else [])]
  update['compensation_handoff']={'final_score':entry['proposed_score'],'company_scorecard_required':80,'values_hold':row.get('nine_box_placement')=='Culture_Risk','status':'Pending_Finance_Review','result_revision':revision}
  backups.append({'_id':backup_id,'tenant_id':process.tenant_of(user),'source_collection':'performance_reviews','kind':'performance_result_version','original':deepcopy(row),'repair_id':row.get('peer_result_round_id'),'company_score_revision_id':batch['id'],'created_at':now})
  notices.append(process.notice_document({**row,**update},'company-results-revised:'+batch['id'],'employee',row['employee_id'],'Your updated performance results are available; please acknowledge'))
  updates.append((row,update))
 async with await db.client.start_session() as session:
  async with session.start_transaction():
   current=await db.performance_reviews.find(process.scoped(user,{'cycle_id':cycle['id'],'workflow_version':3,'status':{'$nin':['Archived','Cancelled']}}),session=session).sort('id',1).to_list(None)
   current_cycle=await db.performance_cycles.find_one({'_id':cycle['_id']},session=session)
   if batch['source_fingerprint']!=fingerprint(current_cycle,current):flow.fail('The cycle changed. No scores were updated; prepare a fresh preview.',409)
   await db.removed_employee_records.insert_many(backups,session=session)
   await db.removed_employee_records.insert_one({'tenant_id':process.tenant_of(user),'source_collection':'performance_cycles','kind':'company_feedback_version','original':deepcopy(cycle),'company_score_revision_id':batch['id'],'created_at':now},session=session)
   for row,update in updates:
    result=await db.performance_reviews.update_one({'_id':row['_id'],'version':row['version']},{'$set':update},session=session)
    if result.modified_count!=1:flow.fail('A review changed. No scores were published.',409)
   await db.performance_cycles.update_one({'_id':cycle['_id']},{'$set':{'company_feedback':{**batch['feedback'],'recorded_by':user['id'],'recorded_at':now},'company_score_revision_id':batch['id']}},session=session)
   await db.notifications.insert_many(notices,session=session)
   await db.system_settings.update_one({'_id':batch['_id']},{'$set':{'status':'Published','published_at':now,'published_by':user['id']}},session=session)
   await db.audit_logs.insert_one({'tenant_id':process.tenant_of(user),'event':'performance.v3.company_scores.published','entity_id':cycle['id'],'actor_id':user['id'],'timestamp':now,'metadata':{'preview_id':batch['id'],'count':len(updates),'feedback':batch['feedback'],'reason':batch['reason'],'formula':'50% manager KPIs + 30% approved 360 + 20% company feedback'}},session=session)
 batch['status']='Published'
 return view(batch)
