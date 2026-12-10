from copy import deepcopy
from datetime import date
from unittest.mock import patch
import pytest
from fastapi import HTTPException
from utils import peer_reconciliation as reconcile, performance_v3 as process, performance_v3_peers as peers
from .test_peer_rounds import fixture,preview,activate,payload,BatchCollection
from .test_profile_self_service import run


def ready(published=False):
    db,users=fixture();db.public_holidays=BatchCollection()
    with patch.object(process,'today',return_value=date(2026,12,10)):
        rid=activate(db,users,preview(db,users))['round']['id']
        row=next(r for r in db.performance_reviews.docs if r['employee_id']=='p1')
        row.update(status='Completed' if published else 'Manager_Submitted',cycle_type='Year_End',cycle_year=2026,
                   manager_assessment={'actuals':[]},self_assessment={'values':[{'score':8} for _ in range(5)],'summary':'Preserve my draft'},
                   section_a_score=1.5,section_b_score=1.5,section_c_score=2.0,overall_score=1.6,
                   rating='Existing',nine_box_placement='Core_Contributor',peer_due_on='2026-11-29')
        if published:row.update(released_at='2026-12-01T10:00:00+00:00',released_by='old-hr',acknowledged_at='2026-12-02T10:00:00+00:00',
            meeting_completed_at='2026-12-01T09:00:00+00:00',outcomes=[{'key':'development','status':'Completed'}],compensation_handoff={'status':'AlreadyReviewed'})
        tasks=[t for t in db.performance_peer_tasks.docs if t.get('round_id')==rid and t['review_id']==row['id']]
        for task in tasks[:3]:run(peers.submit(db,users[task['reviewer_employee_id']],task['id'],payload()))
    return db,users,row,tasks


def prepare(db,users,row):return run(reconcile.prepare(db,users['hr'],row['id'],{'expected_version':row['version']}))

def approve(db,users,row,candidate):return run(reconcile.approve(db,users['hr'],row['id'],{'candidate_id':candidate['id'],'confirmed':True,'notes':'Approved replacement 360 results'}))


def test_preview_is_closed_window_only_freezes_answers_and_does_not_change_results_or_notify():
    db,users,row,tasks=ready();before=deepcopy(row);notices=deepcopy(db.notifications.docs)
    with patch.object(process,'today',return_value=date(2026,12,20)):
        with pytest.raises(HTTPException):prepare(db,users,row)
    with patch.object(process,'today',return_value=date(2026,12,21)):
        candidate=prepare(db,users,row)
        assert all(row[k]==v for k,v in before.items()) and row['peer_replacement_frozen']
        assert db.notifications.docs==notices and candidate['response_count']==3
        assert candidate['new_results']['section_b_score']==2.0
        assert prepare(db,users,row)['id']==candidate['id']
        with pytest.raises(HTTPException):run(peers.collection_open(db,users[tasks[0]['reviewer_employee_id']],tasks[0]))


def test_unreleased_approval_archives_whole_record_and_preserves_answers_and_other_sections():
    db,users,row,_=ready()
    with patch.object(process,'today',return_value=date(2026,12,21)):
        candidate=prepare(db,users,row);before=deepcopy(row)
        result=approve(db,users,row,candidate)
        assert result['status']=='Approved' and row['status']=='HR_Reviewed' and not row.get('released_at')
        for key in ('self_assessment','manager_assessment','section_a_score','section_c_score'):assert row[key]==before[key]
        backup=next(d for d in db.removed_employee_records.docs if d.get('kind')=='performance_result_version')
        assert backup['original']==before and row['result_revision']==1 and not row['peer_reconciliation_required']
        notices=len(db.notifications.docs)
        assert approve(db,users,row,candidate)['already_approved'] and len(db.notifications.docs)==notices


def test_stale_preview_rejected_then_rebased_without_changing_frozen_answers():
    db,users,row,_=ready()
    with patch.object(process,'today',return_value=date(2026,12,21)):
        candidate=prepare(db,users,row);row.update(version='new-version',section_a_score=2.0)
        with pytest.raises(HTTPException):approve(db,users,row,candidate)
        fresh=prepare(db,users,row)
        assert fresh['id']!=candidate['id'] and fresh['new_results']['section_a_score']==2.0
        approve(db,users,row,fresh)


def test_minimum_three_and_pending_dispute_and_non_hr_are_enforced():
    db,users,row,_=ready()
    with patch.object(process,'today',return_value=date(2026,12,21)):
        with pytest.raises(HTTPException):run(reconcile.prepare(db,users['p1'],row['id'],{'expected_version':row['version']}))
        response=db.performance_peer_responses.docs.pop()
        with pytest.raises(HTTPException):prepare(db,users,row)
        db.performance_peer_responses.docs.append(response);row['dispute']={'status':'Pending_HR'}
        candidate=prepare(db,users,row)
        with pytest.raises(HTTPException):approve(db,users,row,candidate)


def test_publication_preserves_old_ack_and_followups_and_requires_new_ack():
    db,users,row,_=ready(True)
    with patch.object(process,'today',return_value=date(2026,12,21)):
        candidate=prepare(db,users,row);before=deepcopy(row)
        result=approve(db,users,row,candidate)
        assert result['status']=='Published' and row['acknowledged_at'] is None
        assert row['outcomes'][0]==before['outcomes'][0] and row['outcomes'][1]['key']=='peer-r1-development'
        assert row['compensation_handoff_history']==[before['compensation_handoff']]
        backup=next(d for d in db.removed_employee_records.docs if d.get('kind')=='performance_result_version')
        assert backup['original']==before
        versions=run(reconcile.history(db,users['hr'],row['id']))['versions']
        assert versions[0]['acknowledged_at']==before['acknowledged_at']


def test_transaction_failure_rolls_back_archive_scores_candidate_and_notifications():
    db,users,row,_=ready(True)
    with patch.object(process,'today',return_value=date(2026,12,21)):
        candidate=prepare(db,users,row)
        before={name:deepcopy(getattr(db,name).docs) for name in ('performance_reviews','removed_employee_records','notifications','system_settings')}
        async def fail(*args,**kwargs):raise RuntimeError('Synthetic audit failure')
        db.audit_logs.insert_one=fail
        with pytest.raises(RuntimeError):approve(db,users,row,candidate)
        for name,docs in before.items():assert getattr(db,name).docs==docs


def test_unreleased_history_hides_peer_results_from_employee_and_unrelated_users_denied():
    db,users,row,_=ready()
    with patch.object(process,'today',return_value=date(2026,12,21)):
        approve(db,users,row,prepare(db,users,row))
        result=run(reconcile.history(db,users['p1'],row['id']))
        assert 'overall_score' not in result['versions'][0] and 'peer_summary' not in result['versions'][0]
        with pytest.raises(HTTPException):run(reconcile.history(db,users['p20'],row['id']))


def test_frozen_result_cannot_be_returned_and_original_responses_never_enter_average():
    from utils import peer_rounds as rounds
    db,users,row,tasks=ready()
    # A deliberately extreme original response must not affect the replacement.
    db.performance_peer_responses.docs[0].update(review_id=row['id'],scores=[0]*5,retain=0)
    with patch.object(process,'today',return_value=date(2026,12,21)):
        candidate=prepare(db,users,row)
        assert candidate['new_results']['section_b_score']==2.0 and candidate['response_count']==3
        with pytest.raises(HTTPException):run(rounds.return_for_correction(db,users['hr'],'cycle',{'task_id':tasks[0]['id'],'reason':'Correction after frozen preview','due_on':'2026-12-22'}))
