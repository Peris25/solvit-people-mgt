from copy import deepcopy
from datetime import date
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from utils import performance_v3 as process, performance_v3_reviews as reviews
from .test_profile_self_service import fixture, run


def review():
    return {'id': 'synthetic-review', 'employee_id': 'staff', 'line_manager_id': 'manager',
            'version': 'original', 'workflow_version': 3, 'status': 'Self_Draft',
            'starts_on': '2026-11-01', 'self_due_on': '2026-11-07', 'peer_due_on': '2026-11-07',
            'manager_due_on': '2026-11-14', 'section_a_kpis': [
                {'id': 'quality', 'direction': 'Higher', 'target_value': 100, 'weight': 100}],
            'group_weights': {}}


def self_payload():
    return {'expected_version': 'original', 'submit': True, 'assessment': {
        'actuals': {'quality': {'actual': 90, 'self_score': 1.5, 'evidence': 'Verified synthetic work summary'}},
        'values': [{'score': 8, 'example': 'Synthetic work example'} for _ in range(5)],
        'accomplishments': ['First achievement', 'Second achievement', 'Third achievement'],
        'challenge': 'A challenge', 'do_differently': 'An improvement', 'support': 'Support requested'}}


@pytest.mark.parametrize('actor', ['other', 'manager', 'hr', 'finance'])
def test_other_people_cannot_complete_employee_assessment(actor):
    db, users = fixture(); employee = db.employees.docs[0]
    with patch.object(process, 'record', AsyncMock(return_value=(review(), employee))), \
         patch.object(process, 'save', AsyncMock()) as save:
        with pytest.raises(HTTPException) as error:
            run(reviews.self_assessment(db, users[actor], 'synthetic-review', self_payload()))
        assert error.value.status_code == 403
        save.assert_not_awaited()


def test_self_submission_validates_and_routes_only_to_manager():
    db, users = fixture(); employee = db.employees.docs[0]; row = review()
    async def save(db, user, original, update, event): return {**original, **deepcopy(update)}
    with patch.object(process, 'record', AsyncMock(return_value=(row, employee))), \
         patch.object(process, 'today', return_value=date(2026, 11, 2)), \
         patch.object(process, 'evidence', AsyncMock(return_value=[])), \
         patch.object(process, 'save', side_effect=save), \
         patch.object(process, 'notice', AsyncMock()) as notice:
        result = run(reviews.self_assessment(db, users['staff'], row['id'], self_payload()))
        assert result['status'] == 'Self_Submitted'
        assert 'overall_score' not in result
        assert notice.await_args.args[4] == 'manager'


def test_draft_is_partial_but_submission_requires_all_narrative_and_values():
    db, users = fixture(); employee = db.employees.docs[0]
    with patch.object(process, 'record', AsyncMock(return_value=(review(), employee))), \
         patch.object(process, 'today', return_value=date(2026, 11, 2)), \
         patch.object(process, 'save', AsyncMock()) as save:
        with pytest.raises(HTTPException):
            run(reviews.self_assessment(db, users['staff'], 'synthetic-review', {
                'expected_version': 'original', 'submit': True, 'assessment': {}}))
        save.assert_not_awaited()


@pytest.mark.parametrize('actor', ['staff', 'other', 'hr', 'finance'])
def test_manager_assessment_cannot_be_submitted_by_employee_or_hr(actor):
    db, users = fixture(); employee = db.employees.docs[0]; row = {**review(), 'status': 'Self_Submitted'}
    with patch.object(process, 'record', AsyncMock(return_value=(row, employee))):
        with pytest.raises(HTTPException) as error:
            run(reviews.manager_assessment(db, users[actor], row['id'], {'expected_version': 'original'}))
        assert error.value.status_code == 403


def test_manager_correction_requires_explanation_and_stale_versions_are_rejected():
    db, users = fixture(); employee = db.employees.docs[0]
    row = {**review(), 'status': 'Self_Submitted', 'self_assessment': self_payload()['assessment']}
    with patch.object(process, 'record', AsyncMock(return_value=(row, employee))), \
         patch.object(process, 'today', return_value=date(2026, 11, 9)), \
         patch.object(process, 'save', AsyncMock()) as save:
        for body in [
            {'expected_version': 'old', 'actuals': {'quality': {'actual': 90}}, 'summary': 'Review'},
            {'expected_version': 'original', 'actuals': {'quality': {'actual': 80}}, 'summary': 'Review'},
        ]:
            with pytest.raises(HTTPException): run(reviews.manager_assessment(db, users['manager'], row['id'], body))
        save.assert_not_awaited()


def test_hr_cannot_compile_own_review():
    db, users = fixture(); employee = next(e for e in db.employees.docs if e['id'] == 'hr')
    with patch.object(process, 'record', AsyncMock(return_value=({**review(), 'employee_id': 'hr'}, employee))):
        with pytest.raises(HTTPException) as error:
            run(reviews.compile_review(db, users['hr'], 'synthetic-review', {'expected_version': 'original'}))
        assert error.value.status_code == 403


@pytest.mark.parametrize('area,expected', [('actual','My actual for Scheduling rate'),('self_score','Self-score for Scheduling rate'),('value','Integrity self-score in Section B')])
def test_missing_numeric_inputs_name_the_exact_field_without_writes(area,expected):
    db, users = fixture(); employee=db.employees.docs[0];row=review();row['section_a_kpis'][0]['objective']='Scheduling rate'
    body=self_payload()
    if area=='value':body['assessment']['values'][0]['score']=''
    else:body['assessment']['actuals']['quality'][area]=None
    with patch.object(process,'record',AsyncMock(return_value=(row,employee))),patch.object(process,'today',return_value=date(2026,11,2)),patch.object(process,'evidence',AsyncMock(return_value=[])),patch.object(process,'save',AsyncMock()) as save:
        with pytest.raises(HTTPException) as error:run(reviews.self_assessment(db,users['staff'],row['id'],body))
        assert expected in error.value.detail
        assert 'finite' not in error.value.detail
        save.assert_not_awaited()


def test_draft_accepts_blank_numeric_fields_but_preserves_valid_zero():
    db, users=fixture();employee=db.employees.docs[0];row=review();body=self_payload();body['submit']=False
    body['assessment']['actuals']['quality']={'actual':None,'self_score':''}
    body['assessment']['values'][0]['score']=''
    async def save(db,user,original,update,event):return {**original,**deepcopy(update)}
    with patch.object(process,'record',AsyncMock(return_value=(row,employee))),patch.object(process,'today',return_value=date(2026,11,2)),patch.object(process,'evidence',AsyncMock(return_value=[])),patch.object(process,'save',side_effect=save):
        saved=run(reviews.self_assessment(db,users['staff'],row['id'],body))
        assert 'actual' not in saved['self_assessment']['actuals']['quality']
        assert saved['self_assessment']['values'][0]['score'] is None
        body['assessment']['actuals']['quality']={'actual':0,'self_score':3}
        saved=run(reviews.self_assessment(db,users['staff'],row['id'],body))
        assert saved['self_assessment']['actuals']['quality']['actual']==0


@pytest.mark.parametrize('day,submit,reason,allowed',[
    (7,True,'',True),(8,True,'',False),(8,True,'   ',False),
    (8,True,'I was unable to access the portal.',True),(14,True,'Work travel delayed completion.',True),
    (15,True,'Work travel delayed completion.',False),(8,False,'',True),
])
def test_late_self_review_requires_reason_and_respects_manager_window(day,submit,reason,allowed):
    db,users=fixture();employee=db.employees.docs[0];row=review();body=self_payload();body.update(submit=submit,late_reason=reason)
    async def save(db,user,original,update,event):return {**original,**deepcopy(update)}
    with patch.object(process,'record',AsyncMock(return_value=(row,employee))),patch.object(process,'today',return_value=date(2026,11,day)),patch.object(process,'evidence',AsyncMock(return_value=[])),patch.object(process,'save',side_effect=save) as saved,patch.object(process,'notice',AsyncMock()) as manager_notice,patch.object(process,'hr_notice',AsyncMock()) as hr_notice:
        if not allowed:
            with pytest.raises(HTTPException) as error:run(reviews.self_assessment(db,users['staff'],row['id'],body))
            assert 'late self-review' in error.value.detail.lower()
            saved.assert_not_awaited();manager_notice.assert_not_awaited();hr_notice.assert_not_awaited()
        else:
            result=run(reviews.self_assessment(db,users['staff'],row['id'],body))
            if day>7 and submit:
                assert result['late_self_submission']['reason']==reason
                assert result['late_self_submission']['original_due_on']=='2026-11-07'
                assert result['late_self_submission']['submitted_by']==users['staff']['id']
                assert result['status']=='Self_Submitted'
                manager_notice.assert_awaited_once();hr_notice.assert_awaited_once()
            else:
                assert 'late_self_submission' not in result
                hr_notice.assert_not_awaited()


def test_late_permission_never_overwrites_submitted_or_released_reviews():
    db,users=fixture();employee=db.employees.docs[0]
    for status in ['Self_Submitted','Manager_Submitted','HR_Reviewed','Released']:
        row={**review(),'status':status};body=self_payload();body['late_reason']='A late correction'
        with patch.object(process,'record',AsyncMock(return_value=(row,employee))),patch.object(process,'save',AsyncMock()) as save:
            with pytest.raises(HTTPException):run(reviews.self_assessment(db,users['staff'],row['id'],body))
            save.assert_not_awaited()


@pytest.mark.parametrize('day,submit,reason,allowed', [
    (14,True,'',True), (15,True,'',False), (15,True,'   ',False),
    (15,True,'Employee submitted at the deadline.',True),
    (28,True,'Approved delayed assessment.',True),
    (29,True,'Too late.',False), (15,False,'',True),
])
def test_late_manager_assessment_has_reason_cutoff_and_hr_notification(day,submit,reason,allowed):
    db, users = fixture(); employee = db.employees.docs[0]
    row = {**review(), 'review_due_on':'2026-11-28', 'status':'Self_Submitted', 'self_assessment':self_payload()['assessment']}
    body = {'expected_version':'original', 'actuals':{'quality':{'score':1.5,'comment':''}}, 'submit':submit, 'late_reason':reason}
    async def save(db,user,original,update,event): return {**original,**deepcopy(update)}
    with patch.object(process,'record',AsyncMock(return_value=(row,employee))), patch.object(process,'today',return_value=date(2026,11,day)), patch.object(process,'save',side_effect=save) as saved, patch.object(process,'hr_notice',AsyncMock()) as notice:
        if not allowed:
            with pytest.raises(HTTPException): run(reviews.manager_assessment(db,users['manager'],row['id'],body))
            saved.assert_not_awaited(); notice.assert_not_awaited()
        else:
            result = run(reviews.manager_assessment(db,users['manager'],row['id'],body))
            assert result['status'] == ('Manager_Submitted' if submit else 'Self_Submitted')
            if day>14 and submit:
                assert result['late_manager_submission']['reason']==reason
                assert result['late_manager_submission']['original_due_on']=='2026-11-14'
            if submit: notice.assert_awaited_once()
            else: notice.assert_not_awaited()


@pytest.mark.parametrize('direction,value,valid',[('Higher',0,True),('Lower',12.5,True),('Binary',False,True),('Rated',2,True),('Higher',float('inf'),False),('Higher',True,False),('Higher',-1,False),('Rated',4,False),('Binary',1,False)])
def test_manager_actual_is_separate_validated_and_does_not_change_score(direction,value,valid):
    db,users=fixture();employee=db.employees.docs[0]
    row={**review(),'status':'Self_Submitted','self_assessment':self_payload()['assessment']}
    row['section_a_kpis'][0]['direction']=direction
    body={'expected_version':'original','actuals':{'quality':{'manager_actual':value,'score':1.5,'comment':'Verified figure'}},'submit':True}
    async def save(db,user,original,update,event):return {**original,**deepcopy(update)}
    with patch.object(process,'record',AsyncMock(return_value=(row,employee))),patch.object(process,'today',return_value=date(2026,11,9)),patch.object(process,'save',side_effect=save) as saved,patch.object(process,'hr_notice',AsyncMock()):
        if not valid:
            with pytest.raises(HTTPException):run(reviews.manager_assessment(db,users['manager'],row['id'],body))
            saved.assert_not_awaited()
        else:
            result=run(reviews.manager_assessment(db,users['manager'],row['id'],body))
            entry=result['manager_assessment']['actuals']['quality']
            assert entry['manager_actual']==value and entry['actual']==90
            assert result['section_a_score']==1.5


def test_manager_actual_is_preserved_when_older_client_omits_optional_field():
    db,users=fixture();employee=db.employees.docs[0]
    row={**review(),'status':'Self_Submitted','self_assessment':self_payload()['assessment'],'manager_assessment':{'actuals':{'quality':{'manager_actual':85}}}}
    async def save(db,user,original,update,event):return {**original,**deepcopy(update)}
    with patch.object(process,'record',AsyncMock(return_value=(row,employee))),patch.object(process,'today',return_value=date(2026,11,9)),patch.object(process,'save',side_effect=save):
        result=run(reviews.manager_assessment(db,users['manager'],row['id'],{'expected_version':'original','actuals':{'quality':{'score':1.5,'comment':''}},'submit':False}))
        assert result['manager_assessment']['actuals']['quality']['manager_actual']==85


@pytest.mark.parametrize('email,day,allowed', [('gmungai@solvit.co.ke',11,True),('gmungai@solvit.co.ke',20,True),('gmungai@solvit.co.ke',21,False),('other@example.com',11,False)])
def test_explicit_grace_reopening_is_scoped_bounded_and_preserves_original_dates(email,day,allowed):
    db,users=fixture();employee={**db.employees.docs[0],'work_email':email,'tenant_id':'solvit'}
    row={**review(),'tenant_id':'solvit','cycle_type':'Year_End','cycle_year':2026,'self_due_on':'2026-11-29','manager_due_on':'2026-12-06','review_due_on':'2026-12-20'}
    body={**self_payload(),'late_reason':'Approved late submission following access issue'}
    before=deepcopy(row)
    async def save(db,user,original,update,event):return {**original,**deepcopy(update)}
    with patch.object(process,'record',AsyncMock(return_value=(row,employee))),patch.object(process,'today',return_value=date(2026,12,day)),patch.object(process,'evidence',AsyncMock(return_value=[])),patch.object(process,'save',side_effect=save) as saved,patch.object(process,'notice',AsyncMock()),patch.object(process,'hr_notice',AsyncMock()):
        if not allowed:
            with pytest.raises(HTTPException):run(reviews.self_assessment(db,users['staff'],row['id'],body))
            saved.assert_not_awaited()
        else:
            result=run(reviews.self_assessment(db,users['staff'],row['id'],body))
            assert result['status']=='Self_Submitted' and result['late_self_submission']['authorized_until']=='2026-12-20'
            assert result['late_self_submit_until']=='2026-12-06'  # no extension after submission
            assert result['self_assessment']['actuals']['quality']['actual']==90
        assert row==before


def test_grace_reopening_cannot_apply_to_another_tenant_cycle_or_manager_scored_review():
    from utils.self_review_extensions import deadline
    row={**review(),'tenant_id':'solvit','cycle_type':'Year_End','cycle_year':2026,'manager_due_on':'2026-12-06','review_due_on':'2026-12-20'}
    employee={'tenant_id':'solvit','work_email':'gmungai@solvit.co.ke'}
    for change in ({'tenant_id':'other'},{'cycle_type':'Probation'},{'cycle_year':2027},{'manager_submitted_at':'2026-12-07'},{'released_at':'2026-12-07'},{'status':'Manager_Submitted'}):
        assert deadline({**row,**change},employee)=='2026-12-06'
