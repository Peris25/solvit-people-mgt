from datetime import date
from unittest.mock import AsyncMock, patch

from bson import ObjectId
from fastapi import HTTPException
import pytest

from utils import performance_v3 as process, performance_v3_peers as peers
from .integrity_fakes import Collection
from .test_profile_self_service import fixture, run


def configured():
    db, users = fixture()
    db.performance_cycles=Collection([{'_id':ObjectId(),'id':'cycle','tenant_id':'solvit','status':'Open','starts_on':'2026-11-01'}])
    db.performance_peer_tasks = Collection([{'_id': ObjectId(), 'id': 'task', 'tenant_id': 'solvit',
        'reviewer_employee_id': 'other', 'employee_id': 'staff', 'review_id': 'review',
        'cycle_id': 'cycle', 'status': 'Assigned', 'due_on': '2026-11-07'}])
    db.performance_peer_responses = Collection()
    db.performance_reviews = Collection([{'id':'review','tenant_id':'solvit','status':'Self_Draft'}])
    for index in range(4):
        db.performance_peer_tasks.docs.append({'_id':ObjectId(),'id':f'other-task-{index}','tenant_id':'solvit','reviewer_employee_id':'other','employee_id':f'colleague-{index}','review_id':f'other-review-{index}','cycle_id':'cycle','status':'Assigned','due_on':'2026-11-07'})
    return db, users


def payload(): return {'scores': [8] * 5, 'retain': 10, 'relationship': 'Peer', 'comment': 'Synthetic example'}


@pytest.mark.parametrize('actor', ['staff', 'manager', 'hr', 'finance'])
def test_only_assigned_reviewer_can_submit(actor):
    db, users = configured()
    with pytest.raises(HTTPException): run(peers.submit(db, users[actor], 'task', payload()))
    assert not db.performance_peer_responses.docs


def test_response_contains_no_author_and_duplicate_submission_is_blocked():
    db, users = configured()
    with patch.object(process, 'cycle', AsyncMock(return_value={'status': 'Open', 'starts_on': '2026-11-01'})), \
         patch.object(process, 'today', return_value=date(2026, 11, 2)):
        assert run(peers.submit(db, users['other'], 'task', payload())) == {'status': 'Submitted'}
        with pytest.raises(HTTPException): run(peers.submit(db, users['other'], 'task', payload()))
    assert len(db.performance_peer_responses.docs) == 1
    response = db.performance_peer_responses.docs[0]
    assert not {'reviewer_employee_id', 'actor_id', 'user_id', 'submitted_at', 'task_id'} & set(response)
    visible = run(peers.listing(db, users['other']))
    assert visible[0]['status'] == 'Submitted' and 'scores' not in visible[0]


def test_expired_window_and_interrupted_claim_fail_closed():
    db, users = configured()
    with patch.object(process, 'cycle', AsyncMock(return_value={'status': 'Open', 'starts_on': '2026-11-01'})), \
         patch.object(process, 'today', return_value=date(2026, 11, 8)):
        with pytest.raises(HTTPException): run(peers.submit(db, users['other'], 'task', payload()))
    db.performance_peer_tasks.docs[0]['status'] = 'Submitting'
    with pytest.raises(HTTPException): run(peers.submit(db, users['other'], 'task', payload()))
    assert not db.performance_peer_responses.docs


def test_foreign_tenant_cannot_read_assignments():
    db, users = configured()
    with pytest.raises(HTTPException):
        run(peers.submit(db, {**users['other'], 'tenant_id': 'foreign'}, 'task', payload()))
    assert not db.performance_peer_responses.docs


@pytest.mark.parametrize('reason,allowed',[('',False),('   ',False),('I was unable to access the portal.',True)])
def test_late_peer_reason_is_required_and_never_enters_anonymous_response(reason,allowed):
    db,users=configured()
    db.performance_reviews.docs[0].update(peer_due_on='2026-11-07',manager_due_on='2026-11-14')
    body={**payload(),'late_reason':reason}
    with patch.object(process,'cycle',AsyncMock(return_value={'status':'Open','starts_on':'2026-11-01','manager_due_on':'2026-11-14'})),patch.object(process,'today',return_value=date(2026,11,8)):
        if not allowed:
            with pytest.raises(HTTPException) as error:run(peers.submit(db,users['other'],'task',body))
            assert 'Reason for late peer review' in error.value.detail
            assert not db.performance_peer_responses.docs and db.performance_peer_tasks.docs[0]['status']=='Assigned'
        else:
            assert run(peers.submit(db,users['other'],'task',body))['status']=='Submitted'
            task=db.performance_peer_tasks.docs[0]
            assert task['late_submission']['reason']==reason
            response=db.performance_peer_responses.docs[0]
            assert not {'late_reason','late_submission','reviewer_employee_id','submitted_at'} & set(response)
            with pytest.raises(HTTPException):run(peers.submit(db,users['other'],'task',body))
            assert len(db.performance_peer_responses.docs)==1


def test_finalized_results_never_reopen_for_late_peer_feedback():
    db,users=configured();db.performance_reviews.docs[0].update(peer_due_on='2026-11-07',manager_due_on='2026-11-14',peer_summary={'response_count':3})
    with patch.object(process,'cycle',AsyncMock(return_value={'status':'Open','starts_on':'2026-11-01','manager_due_on':'2026-11-14'})),patch.object(process,'today',return_value=date(2026,11,8)):
        for action,body in [(peers.start,{}),(peers.draft,{}),(peers.submit,{**payload(),'late_reason':'A late request'})]:
            with pytest.raises(HTTPException):run(action(db,users['other'],'task',body))
    assert not db.performance_peer_responses.docs
