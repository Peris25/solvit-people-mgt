from copy import deepcopy
from fastapi import HTTPException
import pytest
from utils import approved_hr_kpi_correction as repair, performance_v3 as process, role_kpi_library as library
from .test_growth_kpi_correction import fixture as growth_fixture
from .test_profile_self_service import run


def fixture():
    db=growth_fixture()
    person=db.employees.docs[0]
    person.update(full_name='Jessica Mining',role_title='HR and Administration Manager',line_manager_id='other')
    db.employees.docs[1].update(full_name='Martin Karanja Kiarie',role_title='Managing Director')
    source=db.system_settings.docs[0]
    source['_id']=library.identity(person,'hr-administration-manager')
    for row in db.system_settings.docs:
        for field in ('values','published_values'):
            if row.get(field):row[field]['role_id']='hr-administration-manager'
    return db


def test_eight_approved_weights_update_only_hr_role_assignment_and_draft():
    db=fixture();people=deepcopy(db.employees.docs)
    result=run(repair.apply(db))
    assert result=={'status':'applied','kpi_count':8,'reviews_updated':1,'submitted_reviews_preserved':0,'reports_to_md':True}
    goals=db.performance_reviews.docs[0]['section_a_kpis']
    assert [g['weight'] for g in goals]==[20,10,10,15,15,15,10,5]
    assert db.system_settings.docs[0]['published_values']['goals']==goals==db.system_settings.docs[1]['values']['goals']
    assert not library.issues(repair.approved_values())
    assert db.employees.docs==people and not db.notifications.docs
    assert len(db.removed_employee_records.docs)==3


def test_submitted_review_is_preserved_and_reported_without_changing_other_work():
    db=fixture();row=db.performance_reviews.docs[0];row['status']='Self_Submitted';before=deepcopy(row)
    assert run(repair.apply(db))['submitted_reviews_preserved']==1
    assert db.performance_reviews.docs[0]==before
    assert len(db.system_settings.docs[1]['values']['goals'])==8


def test_draft_reflections_preserved_and_previous_kpi_answers_archived():
    db=fixture();row=db.performance_reviews.docs[0];old=row['section_a_kpis'][0]['id']
    row['self_assessment']={'actuals':{old:{'actual':2,'self_score':1}},'values':[{'score':8}],'support':'Keep this'}
    run(repair.apply(db));row=db.performance_reviews.docs[0]
    assert row['self_assessment']=={'actuals':{},'values':[{'score':8}],'support':'Keep this'}
    assert row['kpi_draft_revisions'][0]['actuals'][old]['actual']==2


def test_restarts_do_not_overwrite_future_edits_and_failed_transaction_rolls_back():
    db=fixture();run(repair.apply(db));db.system_settings.docs[1]['values']['notes']='Later approved edit'
    assert run(repair.apply(db))['already_applied']
    assert db.system_settings.docs[1]['values']['notes']=='Later approved edit'
    db=fixture();before=deepcopy(db.system_settings.docs)
    async def fail(*args,**kwargs):raise RuntimeError('Synthetic audit failure')
    db.audit_logs.insert_one=fail
    with pytest.raises(RuntimeError):run(repair.apply(db))
    assert db.system_settings.docs==before and not db.removed_employee_records.docs


def test_nonunique_identity_blocks_all_changes():
    db=fixture();duplicate=deepcopy(db.employees.docs[0]);duplicate['_id']='duplicate';db.employees.docs.append(duplicate)
    before=deepcopy(db.system_settings.docs)
    assert run(repair.run(db))['status']=='needs_review'
    assert db.system_settings.docs==before
