"""Recover missing non-KPI HR draft fields from the approved-change backup only."""
from copy import deepcopy
import logging
import uuid
from fastapi import HTTPException
from utils import performance_v3 as process
from utils.approved_hr_kpi_correction import MARKER as KPI_MARKER, require
from utils.employee_integrity import integrity_write

logger=logging.getLogger(__name__)
MARKER=process.key('approved-data-correction','solvit','hr-draft-recovery-20261201')


def filled(value):
    if isinstance(value,str):return bool(value.strip())
    return value is not None and value != [] and value != {}


def restore_missing(current, original):
    """Keep current answers and all KPI definitions; fill only missing narrative/value slots."""
    result=deepcopy(current or {})
    for field in ('challenge','do_differently','support'):
        if not filled(result.get(field)) and filled(original.get(field)):result[field]=deepcopy(original[field])
    for field,limit in (('accomplishments',3),('values',5)):
        previous=original.get(field) or []
        existing=result.get(field) or []
        if not isinstance(previous,list) or not isinstance(existing,list):continue
        entries=deepcopy(existing)
        for index,item in enumerate(previous[:limit]):
            if index>=len(entries):entries.append(deepcopy(item))
            elif field=='values' and isinstance(item,dict) and isinstance(entries[index],dict):
                for key in ('score','example'):
                    if not filled(entries[index].get(key)) and filled(item.get(key)):entries[index][key]=deepcopy(item[key])
            elif not filled(entries[index]) and filled(item):entries[index]=deepcopy(item)
        if entries:result[field]=entries
    return result


async def apply(db):
    async with integrity_write(db):
        marker=await db.audit_logs.find_one({'_id':MARKER})
        if marker:return marker['metadata']['result']
        backups=await db.removed_employee_records.find({'tenant_id':'solvit','repair_id':str(KPI_MARKER),'source_collection':'performance_reviews'}).to_list(3)
        require(len(backups)==1,'expected_single_hr_review_backup')
        original=backups[0]['original']
        row=await db.performance_reviews.find_one({'_id':original['_id'],'tenant_id':'solvit'})
        require(row and row.get('employee_id')==original.get('employee_id') and row.get('workflow_version')==3,'review_identity_changed')
        before=row.get('self_assessment') or {}
        archived=sum(len(r.get('actuals') or {}) for r in row.get('kpi_draft_revisions') or [])
        recovered=restore_missing(before,original.get('self_assessment') or {})
        editable=row.get('status')=='Self_Draft' and not row.get('released_at') and not row.get('manager_assessment')
        changed=editable and recovered!=before
        result={'status':'restored_missing_fields' if changed else 'checked', 'saved_draft_present':bool(before), 'archived_kpi_entries':archived,
                'backup_draft_present':bool(original.get('self_assessment')), 'saved_kpi_entries':len(before.get('actuals') or {}), 'submitted_review_preserved':not editable}
        now=process.flow.now()
        async with await db.client.start_session() as session:
            async with session.start_transaction():
                require(await db.performance_reviews.find_one({'_id':row['_id']},session=session)==row,'concurrent_record_change')
                if changed:
                    await db.removed_employee_records.insert_one({'tenant_id':'solvit','source_collection':'performance_reviews','original':row,'repair_id':str(MARKER),'created_at':now},session=session)
                    saved=await db.performance_reviews.update_one({'_id':row['_id'],'version':row['version']},{'$set':{'self_assessment':recovered,'version':str(uuid.uuid4()),'updated_at':now}},session=session)
                    require(saved.modified_count==1,'concurrent_record_change')
                await db.audit_logs.insert_one({'_id':MARKER,'tenant_id':'solvit','event':'performance.hr.draft_recovery_checked','entity_id':row['id'],'actor_id':'operator:hr-draft-recovery','timestamp':now,'metadata':{'result':result}},session=session)
        return result


async def run(db):
    try:return await apply(db)
    except HTTPException as error:
        logger.warning('HR draft recovery needs review (%s).',error.detail)
        return {'status':'needs_review','reason':error.detail}
    except Exception as error:
        logger.error('HR draft recovery unconfirmed (%s).',type(error).__name__)
        return {'status':'unconfirmed'}
