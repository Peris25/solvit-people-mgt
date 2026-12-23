"""Read-only company performance oversight; never grants review write permissions."""
from copy import deepcopy
from fastapi import HTTPException
from utils import performance_v3 as process,performance_workflows as flow
from utils.employee_access import personal_grant
from utils.performance_visibility import internal_reader

def require_reader(user):
 if user.get('role') not in {'hr_admin','hr_manager','general_manager','executive'}:flow.fail('Company performance oversight permission required.',403)
 personal_grant(user,'M05')

async def overview(db,user,cycle_id=None):
 require_reader(user)
 cycles=await db.performance_cycles.find(process.scoped(user,{'status':{'$nin':['Archived','Cancelled']}}),{'id':1,'cycle_type':1,'cycle_year':1,'workflow_version':1}).sort('cycle_year',-1).to_list(50)
 selected=next((c for c in cycles if c['id']==cycle_id),None) if cycle_id else next((c for c in cycles if c.get('workflow_version')==3 and c.get('cycle_type')=='Year_End'),cycles[0] if cycles else None)
 if cycle_id and not selected:flow.fail('Choose an available performance cycle.',404)
 rows=await db.performance_reviews.find(process.scoped(user,{'cycle_id':selected['id'] if selected else None,'status':{'$nin':['Archived','Cancelled']}}),{'id':1,'employee_id':1,'cycle_id':1,'cycle_type':1,'cycle_year':1,'status':1,'released_at':1,'released_by':1,'acknowledged_at':1,'overall_score':1,'rating':1,'nine_box_placement':1,'section_a_score':1,'section_b_score':1,'section_c_score':1,'peer_reconciliation_required':1}).to_list(None)
 people=await db.employees.find(process.tenant_query(process.tenant_of(user)),{'id':1,'full_name':1,'role_title':1,'department':1,'line_manager_id':1}).to_list(None)
 aliases={str(ref):p for p in people for ref in process.reference_ids(p)}
 entries=[]
 for row in rows:
  person=aliases.get(str(row.get('employee_id')))
  if not person:continue
  released=flow.released(row);private=internal_reader(user,person)
  entry={k:deepcopy(row[k]) for k in ('id','cycle_id','cycle_type','cycle_year','status','peer_reconciliation_required') if k in row}
  entry.update(employee_name=person.get('full_name'),role_title=person.get('role_title'),department=person.get('department'),manager_name=(aliases.get(str(person.get('line_manager_id'))) or {}).get('full_name'),released=released,acknowledged=bool(row.get('acknowledged_at')),can_view_internal_performance=private)
  if private or released:
   for field in ('overall_score','rating','section_a_score','section_b_score','section_c_score'):entry[field]=row.get(field)
  if private:entry['nine_box_placement']=row.get('nine_box_placement')
  entries.append(entry)
 return {'cycles':cycles,'selected_cycle_id':selected['id'] if selected else None,'reviews':entries}

async def detail(db,user,reference):
 require_reader(user)
 from utils.employee_access import find_linked_record
 row=await find_linked_record(db.performance_reviews,reference,user)
 employee=await process.find_employee(db,row.get('employee_id'),process.tenant_of(user))
 if not employee:flow.fail('Review employee is unavailable.',404)
 result=flow.projection(row,user,employee)
 result['company_readonly']=True
 for key in ('can_manage','can_hr_review','can_delete','can_self_assess','can_update_goal_progress','can_probation_comment','can_probation_acknowledge'):result[key]=False
 return result

async def density(db,user,cycle):
 require_reader(user)
 people=await db.employees.find(process.tenant_query(process.tenant_of(user))).to_list(None)
 eligible=[p for p in people if process.enabled(p) and process.fte(p)]
 aliases={str(ref):process.employee_key(p) for p in eligible for ref in process.reference_ids(p)}
 by_id={process.employee_key(p):p for p in eligible}
 rows=await db.performance_reviews.find(process.scoped(user,{'cycle_id':cycle['id'],'workflow_version':3,'status':{'$nin':['Archived','Cancelled']}})).to_list(None)
 grouped={key:[] for key in by_id}
 for row in rows:
  key=aliases.get(str(row.get('employee_id')))
  if key in grouped:grouped[key].append(row)
 released=[];missing=[]
 for key,person in by_id.items():
  candidates=grouped[key];reason=None
  if not candidates:reason='No review assigned in this cycle'
  elif len(candidates)!=1:reason='Multiple reviews need HR reconciliation'
  elif candidates[0].get('peer_reconciliation_required'):reason='Replacement 360 reconciliation pending'
  elif not flow.released(candidates[0]):reason='Review not released'
  else:released.append(candidates[0])
  if reason:missing.append({'employee_name':person.get('full_name'),'reason':reason})
 valid_values=[r['section_b_score'] for r in released if isinstance(r.get('section_b_score'),(int,float)) and not isinstance(r.get('section_b_score'),bool) and 1<=r['section_b_score']<=3]
 placements=[r for r in released if r.get('nine_box_placement') in {'Stars','Core_Contributor','Culture_Risk','Realignment_Needed','Exit_Track'}]
 primary=round(sum(r['nine_box_placement'] in {'Stars','Core_Contributor'} for r in placements)/len(placements)*100,2) if placements else None
 values=round(sum((3-v)/2*100 for v in valid_values)/len(valid_values),2) if valid_values else None
 alignment=None;survey_count=0;reasons=[];pillars={}
 closed=bool(cycle.get('alignment_collection_closed_at'))
 sources=[{'cycle_id':cycle['id'],'performance_workflow_version':3}]
 if cycle.get('alignment_window_id'):sources.append({'survey_window_id':str(cycle['alignment_window_id'])})
 answers=await db.survey_responses.find(process.scoped(user,{'$or':sources})).to_list(None)
 survey_count=len(answers)
 def average(field):
  scores=[r.get(field) for r in answers if isinstance(r.get(field),(int,float)) and not isinstance(r.get(field),bool) and 0<=r[field]<=100]
  return round(sum(scores)/len(scores),1) if len(scores)>=3 and len(scores)==len(answers) else None
 alignment=average('overall_alignment_score')
 if alignment is not None:
  pillars={name:average(field) for name,field in [('Environment','pillar_1_score'),('Values Alignment','pillar_2_score'),('Rewards & Recognition','pillar_3_score')]}
 else:reasons.append('At least three valid Alignment responses are required')
 if not closed:reasons.append('Alignment collection is still open; survey results are provisional')
 if missing:reasons.append(str(len(missing))+' eligible employees do not yet have a released review in this cycle')
 if len(valid_values)!=len(released):reasons.append('Some released reviews have no valid 360 score')
 if len(placements)!=len(released):reasons.append('Some released reviews have no talent placement')
 complete=bool(eligible and not missing and len(released)==len(eligible) and len(valid_values)==len(eligible) and len(placements)==len(eligible) and alignment is not None and closed)
 total=round(primary*.5+values*.3+alignment*.2,2) if complete else None
 return {'score_pct':total,'target_pct':85,'status':'Incomplete coverage' if total is None else 'Healthy' if total>=85 else 'Below Target','weights':[50,30,20],
  'cycle_id':cycle['id'],'cycle_label':str(cycle.get('cycle_type','')).replace('_',' ')+' '+str(cycle.get('cycle_year','')),
  'components':{'primary_stars_core_pct':primary,'secondary_values_avg_pct':values,'alignment_survey_pct':alignment},
  'alignment':{'response_count':survey_count,'provisional':not closed,'pillars':pillars},
  'coverage':{'eligible':len(eligible),'released':len(released),'valid_values':len(valid_values),'placements':len(placements),'alignment_responses':survey_count,'complete':complete},'missing':missing,'missing_reasons':reasons}
