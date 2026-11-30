"""One-time authorized HR KPI update; never launches reviews or sends mail."""
from copy import deepcopy
import json
import logging
from pathlib import Path
import uuid
from fastapi import HTTPException
from utils import performance_v3 as process, role_kpi_library as library
from utils.employee_integrity import employee_key, integrity_write
from utils.staff_views import token

logger = logging.getLogger(__name__)
MARKER = process.key('approved-data-correction', 'solvit', 'hr-eight-kpis-20261130')


def require(value, reason):
    if not value: raise HTTPException(409, reason)


def approved_values():
    entry = json.loads((Path(__file__).resolve().parents[1] / 'data' / 'approved_hr_kpis_20261130.json').read_text(encoding='utf-8'))
    values = library.validate(entry)
    require(not library.issues(values), 'approved_hr_kpis_invalid')
    require(len(values['goals']) == 8 and [g['weight'] for g in values['goals']] == [20,10,10,15,15,15,10,5], 'approved_hr_weights_invalid')
    return values


def definition(goal):
    return tuple(str(goal.get(key,'')).strip().casefold() for key in ('objective','metric','target','target_value','direction','unit'))


def review_update(review,values):
    require(review.get('workflow_version')==3 and review.get('status')=='Self_Draft' and not review.get('manager_assessment') and not review.get('released_at'),'review_requires_hr_reconciliation')
    result={'section_a_kpis':deepcopy(values['goals']),'group_weights':deepcopy(values['group_weights'])}
    if result['section_a_kpis']==review.get('section_a_kpis') and result['group_weights']==review.get('group_weights',{}):return {}
    assessment=review.get('self_assessment')
    if assessment is not None:
        require(isinstance(assessment,dict) and isinstance(assessment.get('actuals',{}),dict),'draft_requires_hr_reconciliation')
        previous=assessment.get('actuals',{})
        if previous:
            retained={}
            for goal in values['goals']:
                matches=[old for old in review.get('section_a_kpis',[]) if definition(old)==definition(goal)]
                if len(matches)==1 and matches[0]['id'] in previous:
                    retained[goal['id']]=deepcopy(previous[matches[0]['id']])
            result['self_assessment']={**deepcopy(assessment),'actuals':retained}
            result['kpi_draft_revisions']=[*deepcopy(review.get('kpi_draft_revisions') or []),{
                'recorded_at':process.flow.now(),'reason':'Updated to the eight HR-approved KPIs.',
                'goals':deepcopy(review.get('section_a_kpis') or []),'actuals':deepcopy(previous)}]
    result['kpi_revision_note']='Your review now uses the eight approved HR KPIs. Matching answers were retained; check the new or changed KPIs before submitting. Previous KPI draft entries, where present, are available below.'
    return result



async def apply(db):
    async with integrity_write(db):
        previous = await db.audit_logs.find_one({'_id': MARKER})
        if previous: return {'status':'applied', 'already_applied':True, **previous['metadata']['result']}
        people = await db.employees.find(process.tenant_query('solvit')).to_list(None)
        matches = [p for p in people if token(p.get('full_name')) == 'jessicamining']
        require(len(matches) == 1, 'employee_identity_not_unique')
        employee = matches[0]
        require(process.enabled(employee) and process.fte(employee) and process.employee_kpi_scope(employee) == 'Annual', 'hr_employee_not_annual_eligible')
        assigned = await process.assignment(db, employee)
        require(assigned and assigned.get('version') and assigned.get('values',{}).get('role_id') == 'hr-administration-manager', 'hr_assignment_requires_review')
        source_id = library.identity(employee, 'hr-administration-manager')
        source = await db.system_settings.find_one({'_id':source_id,'tenant_id':'solvit'})
        require(source and source.get('version'), 'hr_role_requires_review')
        values = approved_values()
        rows = await db.performance_reviews.find(process.scoped(employee, {'employee_id':{'$in':process.reference_ids(employee)}, 'workflow_version':3, 'cycle_type':'Year_End', 'cycle_year':2026, 'status':{'$nin':['Archived','Cancelled']}})).to_list(None)
        now = process.flow.now(); version = str(uuid.uuid4())
        changes = [('system_settings', source, {'values':values, 'published_values':values, 'status':'Published', 'published_version':version}),
                   ('system_settings', assigned, {'values':values,'source_version':version})]
        preserved = 0
        for row in rows:
            if row.get('status') != 'Self_Draft' or row.get('manager_assessment') or row.get('released_at'):
                preserved += 1; continue
            update = review_update(row, values)
            if update: changes.append(('performance_reviews', row, {**update,'kpi_assignment_version':version}))
        manager = next((p for p in people if str(employee.get('line_manager_id')) in process.reference_ids(p)), None)
        result = {'kpi_count':8,'reviews_updated':sum(name=='performance_reviews' for name,_,_ in changes), 'submitted_reviews_preserved':preserved,
                  'reports_to_md':bool(manager and token(manager.get('full_name'))=='martinkaranjakiarie')}
        async with await db.client.start_session() as session:
            async with session.start_transaction():
                require(await db.employees.find_one({'_id':employee['_id']},session=session)==employee,'concurrent_record_change')
                for name, original, update in changes:
                    require(await db[name].find_one({'_id':original['_id']},session=session)==original,'concurrent_record_change')
                    await db.removed_employee_records.insert_one({'tenant_id':'solvit','source_collection':name,'original':original,'repair_id':str(MARKER),'created_at':now},session=session)
                    saved = await db[name].update_one({'_id':original['_id'],'version':original['version']},{'$set':{**update,'version':version if name=='system_settings' else str(uuid.uuid4()),'updated_at':now,'updated_by':'operator:approved-hr-kpis'}},session=session)
                    require(saved.modified_count==1,'concurrent_record_change')
                await db.audit_logs.insert_one({'_id':MARKER,'tenant_id':'solvit','event':'performance.hr.eight_kpis_updated','entity_id':employee_key(employee), 'actor_id':'operator:approved-hr-kpis','timestamp':now,'metadata':{'reason':values['approval_reference'],'result':result}},session=session)
        return {'status':'applied', **result}


async def run(db):
    try: return await apply(db)
    except HTTPException as error:
        logger.warning('Approved HR KPI update needs review (%s).', error.detail)
        return {'status':'needs_review','reason':error.detail}
    except Exception as error:
        logger.error('Approved HR KPI update unconfirmed (%s).',type(error).__name__)
        return {'status':'unconfirmed'}
