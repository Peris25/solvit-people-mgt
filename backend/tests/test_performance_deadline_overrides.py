from copy import deepcopy
from datetime import date,datetime,timezone
from unittest.mock import patch,AsyncMock
import pytest
from fastapi import HTTPException
from utils import performance_v3 as process,performance_v3_reviews as reviews,performance_v3_peers as peers,peer_rounds,performance_v3_alignment as alignment
from .test_peer_rounds import fixture,preview,activate,payload
from .test_profile_self_service import run


def test_replacement_peer_can_submit_after_deadline_with_private_reason_until_frozen():
    db,users=fixture()
    with patch.object(process,'today',return_value=date(2026,12,10)):
        rid=activate(db,users,preview(db,users))['round']['id']
    task=next(t for t in db.performance_peer_tasks.docs if t.get('round_id')==rid)
    actor=users[task['reviewer_employee_id']]
    with patch.object(process,'today',return_value=date(2027,1,15)):
        with pytest.raises(HTTPException):run(peers.submit(db,actor,task['id'],payload()))
        body={**payload(),'late_reason':'Approved delayed completion'}
        run(peers.submit(db,actor,task['id'],body))
        assert task['late_submission']['reason']==body['late_reason']
        assert 'Approved delayed completion' not in str(db.performance_peer_responses.docs)
        with pytest.raises(HTTPException):run(peers.submit(db,actor,task['id'],body))


def test_alignment_hr_closure_is_explicit_audited_and_protects_final_results():
    db,users=fixture();cycle=db.performance_cycles.docs[0];cycle.update(self_due_on='2026-11-29',starts_on='2026-11-23')
    before=deepcopy(db.performance_reviews.docs)
    with patch.object(process,'today',return_value=date(2027,1,15)):
        assert alignment.collection_state(cycle)['can_submit']
        with pytest.raises(HTTPException):run(alignment.close_collection(db,users['p1'],cycle['id'],{'confirmed':True,'reason':'Not HR'}))
        with pytest.raises(HTTPException):run(alignment.close_collection(db,users['hr'],cycle['id'],{'confirmed':True,'reason':' '}))
        run(alignment.close_collection(db,users['hr'],cycle['id'],{'confirmed':True,'reason':'Collection checked and completed'}))
        assert not alignment.collection_state(cycle)['can_submit']
        assert db.performance_reviews.docs==before
        assert run(alignment.close_collection(db,users['hr'],cycle['id'],{'confirmed':True,'reason':'Retry after confirmation'}))['already_closed']
        assert any(a.get('event')=='performance.v3.alignment.closed' for a in db.audit_logs.docs)


def test_late_meeting_requires_reason_and_preserves_deadlines():
    db,users=fixture();row=db.performance_reviews.docs[1];employee=next(e for e in db.employees.docs if e['id']==row['employee_id'])
    row.update(status='HR_Reviewed',manager_due_on='2026-12-06',review_due_on='2026-12-20',line_manager_id=employee['line_manager_id'])
    before=deepcopy(row)
    body={'expected_version':row['version'],'scheduled_at':'2027-01-15T10:00:00+03:00','location':'Office'}
    with patch.object(process,'record',AsyncMock(return_value=(row,employee))),patch.object(process,'instant',return_value=datetime(2027,1,10,tzinfo=timezone.utc)),patch.object(process,'save',AsyncMock(side_effect=lambda db,user,row,update,event:{**row,**update})) as saved,patch.object(process,'hr_notice',AsyncMock()),patch.object(process,'notice',AsyncMock()):
        with pytest.raises(HTTPException):run(reviews.meeting(db,users['hr'],row['id'],body,'schedule'))
        saved.assert_not_awaited()
        run(reviews.meeting(db,users['hr'],row['id'],{**body,'late_reason':'Manager and employee availability'},'schedule'))
        update=saved.call_args.args[3]
        assert update['review_meeting']['deadline_override']['reason']=='Manager and employee availability'
        assert row==before
