"""HR-only completion counts; never load or return survey answers or scores."""
from fastapi import HTTPException
from utils import performance_v3 as process
from utils.employee_access import find_linked_record, reference_ids
from utils.employee_integrity import tenant_of, tenant_query, employee_key
from utils.legacy_security import HR, module_access


async def pending(db,user,reference):
    if user.get('role') not in HR:raise HTTPException(403,'HR authorization required for survey completion lists')
    module_access(user,'M06')
    window=await find_linked_record(db.survey_windows,reference,user)
    if window.get('survey_type') not in {'alignment_fte','engagement_fte'}:raise HTTPException(422,'Choose a staff survey')
    aliases=reference_ids(window)
    people=await db.employees.find(tenant_query(tenant_of(user)),{'_id':1,'id':1,'tenant_id':1,'full_name':1,'role_title':1,'lifecycle_state':1,'status':1,'employment_type':1,'board_only':1}).to_list(None)
    people=[p for p in people if process.enabled(p) and process.fte(p)]
    if window.get('performance_workflow_version')==3:
        reviews=await db.performance_reviews.find(process.scoped(user,{'cycle_id':window['cycle_id'],'workflow_version':3,'status':{'$nin':['Archived','Cancelled']}}),{'employee_id':1}).to_list(None)
        included={str(r['employee_id']) for r in reviews}
        people=[p for p in people if included.intersection(reference_ids(p))]
    accounts=await db.users.find(tenant_query(tenant_of(user)),{'_id':1,'id':1,'employee_id':1}).to_list(None)
    responses=await db.survey_responses.find(process.scoped(user,{'survey_window_id':{'$in':aliases}}),{'_id':1,'subject_id':1,'respondent_id':1}).to_list(None)
    markers={}
    for person in people:
        identifier=employee_key(person);refs=set(reference_ids(person))
        for alias in refs:markers.setdefault(('subject',alias),set()).add(identifier)
        for account in accounts:
            if str(account.get('employee_id')) in refs:
                for alias in reference_ids(account):markers.setdefault(('account',alias),set()).add(identifier)
        if window.get('performance_workflow_version')==3:
            for alias in refs:
                marker=str(process.key('alignment-answer',tenant_of(user),window['cycle_id'],alias))
                markers.setdefault(('response',marker),set()).add(identifier)
    complete=set();unmatched=0
    for response in responses:
        matched=set()
        for kind,value in (('subject',response.get('subject_id')),('account',response.get('respondent_id')),('response',response.get('_id'))):
            if value is not None:matched.update(markers.get((kind,str(value)),set()))
        if len(matched)==1:complete.update(matched)
        else:unmatched+=1
    missing=[{'employee_name':p.get('full_name') or 'Employee','role_title':p.get('role_title') or ''} for p in people if employee_key(p) not in complete]
    missing.sort(key=lambda p:p['employee_name'].casefold())
    return {'title':window.get('title'),'eligible_count':len(people),'completed_count':len(complete),'pending_count':len(missing),'unmatched_response_count':unmatched,
            'pending':missing,'message':'Some responses could not be matched to the current eligible roster. These names are unconfirmed, not confirmed non-respondents.' if unmatched else 'These eligible employees have not submitted this survey.'}
