from copy import deepcopy
import pytest
from bson import ObjectId
from fastapi import HTTPException
from utils import survey_completion as completion,performance_v3 as process
from .test_profile_self_service import fixture,run
from .integrity_fakes import Collection


def configured(version=3):
    db,users=fixture();window={'_id':ObjectId(),'id':'survey','tenant_id':'solvit','survey_type':'alignment_fte','title':'Synthetic Alignment'}
    if version==3:window.update(performance_workflow_version=3,cycle_id='cycle')
    db.survey_windows=Collection([window]);db.survey_responses=Collection()
    db.performance_reviews.docs=[{'tenant_id':'solvit','employee_id':p['id'],'cycle_id':'cycle','workflow_version':3,'status':'Self_Draft'} for p in db.employees.docs]
    return db,users,window


def test_hr_completion_uses_anonymous_v3_markers_without_reading_answers_or_writing():
    db,users,window=configured()
    db.survey_responses.docs=[{'_id':process.key('alignment-answer','solvit','cycle','staff'),'tenant_id':'solvit','survey_window_id':'survey','responses_json':{'q1':'SECRET ANSWER'},'overall_alignment_score':'SECRET SCORE'}]
    before=deepcopy(db.survey_responses.docs)
    result=run(completion.pending(db,users['hr'],'survey'))
    assert result['completed_count']==1 and result['pending_count']==4
    staff=db.employees.docs[0]['full_name']
    assert staff not in [p['employee_name'] for p in result['pending']]
    assert 'SECRET' not in str(result) and result['unmatched_response_count']==0
    assert db.survey_responses.docs==before and not db.survey_responses.writes


@pytest.mark.parametrize('actor',['staff','manager','finance'])
def test_non_hr_cannot_read_names(actor):
    db,users,window=configured()
    with pytest.raises(HTTPException):run(completion.pending(db,users[actor],'survey'))


def test_legacy_subject_and_account_markers_match_without_false_nonrespondents():
    db,users,window=configured(1)
    db.survey_responses.docs=[{'_id':ObjectId(),'tenant_id':'solvit','survey_window_id':'survey','subject_id':'staff'},
        {'_id':ObjectId(),'tenant_id':'solvit','survey_window_id':'survey','respondent_id':users['other']['id']}]
    result=run(completion.pending(db,users['hr'],'survey'))
    assert result['completed_count']==2 and result['pending_count']==3
    assert result['unmatched_response_count']==0


def test_tenant_isolation_and_unknown_responses_are_explicit():
    db,users,window=configured()
    db.survey_responses.docs=[{'_id':ObjectId(),'tenant_id':'solvit','survey_window_id':'survey'},
        {'_id':process.key('alignment-answer','solvit','cycle','staff'),'tenant_id':'other','survey_window_id':'survey'}]
    result=run(completion.pending(db,users['hr'],'survey'))
    assert result['completed_count']==0 and result['unmatched_response_count']==1
    assert 'unconfirmed' in result['message']
    with pytest.raises(HTTPException):run(completion.pending(db,{**users['hr'],'tenant_id':'other'},'survey'))


def test_only_current_cycle_participants_are_listed_and_inactive_people_excluded():
    db,users,window=configured()
    db.performance_reviews.docs=db.performance_reviews.docs[:2]
    db.employees.docs[1]['lifecycle_state']='Exited'
    result=run(completion.pending(db,users['hr'],'survey'))
    assert result['eligible_count']==1 and len(result['pending'])==1
