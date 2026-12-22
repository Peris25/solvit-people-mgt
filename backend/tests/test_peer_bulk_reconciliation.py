from copy import deepcopy
from datetime import date
from unittest.mock import patch
import pytest
from fastapi import HTTPException
from utils import peer_bulk_reconciliation as bulk,performance_v3 as process,performance_v3_peers as peers
from .test_peer_reconciliation import ready
from .test_profile_self_service import run

BODY={'confirmed':True,'reason':'Finalize submitted feedback for the cycle'}

def test_bulk_closes_early_previews_ready_only_and_preserves_all_work():
 db,users,row,tasks=ready()
 responses=deepcopy(db.performance_peer_responses.docs);assignments=deepcopy(db.performance_peer_tasks.docs);before=deepcopy(row)
 with patch.object(process,'today',return_value=date(2026,12,15)):
  batch=run(bulk.prepare(db,users['hr'],'cycle',BODY))
 assert len([e for e in batch['entries'] if e['status']=='Ready'])==1
 assert any(e['status']=='Blocked' for e in batch['entries'])
 assert row['overall_score']==before['overall_score'] and row['status']==before['status']
 assert db.performance_peer_responses.docs==responses and db.performance_peer_tasks.docs==assignments
 with pytest.raises(HTTPException):run(peers.collection_open(db,users[tasks[-1]['reviewer_employee_id']],tasks[-1]))
 result=run(bulk.approve(db,users['hr'],'cycle',{'batch_id':batch['id'],'confirmed':True,'notes':BODY['reason']}))
 assert row['status']=='HR_Reviewed' and not row['peer_reconciliation_required']
 assert sum(e['status']=='Approved' for e in result['entries'])==1
 backups=len(db.removed_employee_records.docs)
 run(bulk.approve(db,users['hr'],'cycle',{'batch_id':batch['id'],'confirmed':True,'notes':BODY['reason']}))
 assert len(db.removed_employee_records.docs)==backups
 assert db.performance_peer_responses.docs==responses

def test_bulk_requires_hr_confirmation_and_reason_before_closing():
 db,users,row,tasks=ready();before=deepcopy(db.system_settings.docs)
 for user,body in [(users['p1'],BODY),(users['hr'],{**BODY,'confirmed':False}),(users['hr'],{**BODY,'reason':'short'})]:
  with pytest.raises(HTTPException):run(bulk.prepare(db,user,'cycle',body))
 assert db.system_settings.docs==before


def test_zero_replacement_retains_previous_360_and_can_release_after_meeting():
 db,users,row,tasks=ready()
 db.performance_peer_responses.docs=[r for r in db.performance_peer_responses.docs if r.get('round_id')!=row['peer_replacement_round_id'] or r['review_id']!=row['id']]
 row['peer_summary']={'score':1.5,'response_count':3,'averages':[9]*5,'comments':['Preserved anonymous feedback']}
 row['meeting_completed_at']='2026-12-20T10:00:00+00:00'
 old_summary=deepcopy(row['peer_summary']);old_responses=deepcopy(db.performance_peer_responses.docs)
 batch=run(bulk.prepare(db,users['hr'],'cycle',{**BODY,'retain_previous_when_empty':True}))
 entry=next(e for e in batch['entries'] if e['review_id']==row['id'])
 assert entry['status']=='Ready' and entry['retained_previous_360'] and entry['replacement_response_count']==0
 result=run(bulk.approve(db,users['hr'],'cycle',{'batch_id':batch['id'],'confirmed':True,'notes':BODY['reason'],'release_ready':True}))
 assert next(e for e in result['entries'] if e['review_id']==row['id'])['status']=='Released'
 assert row['peer_summary']==old_summary and row['section_b_score']==1.5 and row['peer_result_source']=='previous_360'
 assert row['released_at'] and not row['peer_reconciliation_required']
 assert db.performance_peer_responses.docs==old_responses
 versions=len(db.removed_employee_records.docs)
 run(bulk.approve(db,users['hr'],'cycle',{'batch_id':batch['id'],'confirmed':True,'notes':BODY['reason'],'release_ready':True}))
 assert len(db.removed_employee_records.docs)==versions

@pytest.mark.parametrize('count',[1,2])
def test_insufficient_new_feedback_does_not_silently_fall_back(count):
 db,users,row,tasks=ready()
 current=[r for r in db.performance_peer_responses.docs if r.get('round_id')==row['peer_replacement_round_id'] and r['review_id']==row['id']]
 db.performance_peer_responses.docs=[r for r in db.performance_peer_responses.docs if r not in current[count:]]
 row['peer_summary']={'score':1.5,'response_count':3}
 batch=run(bulk.prepare(db,users['hr'],'cycle',{**BODY,'retain_previous_when_empty':True}))
 entry=next(e for e in batch['entries'] if e['review_id']==row['id'])
 assert entry['status']=='Blocked' and 'three' in entry['reason']
 assert row['section_b_score']==1.5 and row['peer_reconciliation_required']

def test_bulk_release_does_not_bypass_missing_meeting():
 db,users,row,tasks=ready()
 batch=run(bulk.prepare(db,users['hr'],'cycle',BODY))
 result=run(bulk.approve(db,users['hr'],'cycle',{'batch_id':batch['id'],'confirmed':True,'notes':BODY['reason'],'release_ready':True}))
 entry=next(e for e in result['entries'] if e['review_id']==row['id'])
 assert entry['status']=='Approved - release pending' and 'meeting' in entry['reason']
 assert row['status']=='HR_Reviewed' and not row.get('released_at')


def test_no_replacement_without_valid_previous_result_remains_blocked():
 db,users,row,tasks=ready()
 db.performance_peer_responses.docs=[r for r in db.performance_peer_responses.docs if r.get('review_id')!=row['id']]
 row.pop('peer_summary',None)
 batch=run(bulk.prepare(db,users['hr'],'cycle',{**BODY,'retain_previous_when_empty':True}))
 entry=next(e for e in batch['entries'] if e['review_id']==row['id'])
 assert entry['status']=='Blocked' and 'no validated previous 360 result' in entry['reason']
 assert row['peer_reconciliation_required'] and row['section_b_score']==1.5


def test_manager_final_removes_company_feedback_dependency_and_releases_before_meeting():
 db,users,row,tasks=ready();row['section_c_score']=None
 row['manager_submitted_at']='2026-12-20T10:00:00+00:00';row['line_manager_id']='md'
 db.performance_cycles.docs[0].pop('company_feedback',None)
 manager=deepcopy(row['manager_assessment']);responses=deepcopy(db.performance_peer_responses.docs)
 batch=run(bulk.prepare(db,users['hr'],'cycle',{**BODY,'manager_score_final':True}))
 entry=next(e for e in batch['entries'] if e['review_id']==row['id'])
 assert entry['status']=='Ready' and entry['proposed_score']==row['section_a_score']
 result=run(bulk.approve(db,users['hr'],'cycle',{'batch_id':batch['id'],'confirmed':True,'notes':BODY['reason'],'release_ready':True}))
 assert next(e for e in result['entries'] if e['review_id']==row['id'])['status']=='Released'
 assert row['overall_score']==row['section_a_score'] and row['section_c_score'] is None
 assert row['manager_assessment']==manager and db.performance_peer_responses.docs==responses
 assert not row.get('meeting_completed_at') and row['administrative_release_override']['meeting_pending']

def test_hr_can_publish_own_fixed_independent_manager_score_but_not_approve_own_weighted_result():
 db,users,row,tasks=ready();operator={**users['p1'],'role':'hr_admin'}
 row['manager_submitted_at']='2026-12-20T10:00:00+00:00';row['line_manager_id']='md';row['section_c_score']=None
 batch=run(bulk.prepare(db,operator,'cycle',{**BODY,'manager_score_final':True}))
 entry=next(e for e in batch['entries'] if e['review_id']==row['id'])
 assert entry['status']=='Ready'
 result=run(bulk.approve(db,operator,'cycle',{'batch_id':batch['id'],'confirmed':True,'notes':BODY['reason'],'release_ready':True}))
 assert next(e for e in result['entries'] if e['review_id']==row['id'])['status']=='Released'
 assert row['overall_score']==row['section_a_score'] and row['released_by']==operator['id']

def test_manager_final_can_release_with_private_360_aggregate_withheld():
 db,users,row,tasks=ready();row['manager_submitted_at']='2026-12-20T10:00:00+00:00';row['line_manager_id']='md'
 current=[r for r in db.performance_peer_responses.docs if r.get('round_id')==row['peer_replacement_round_id'] and r['review_id']==row['id']]
 db.performance_peer_responses.docs=[r for r in db.performance_peer_responses.docs if r not in current[1:]]
 batch=run(bulk.prepare(db,users['hr'],'cycle',{**BODY,'manager_score_final':True}))
 entry=next(e for e in batch['entries'] if e['review_id']==row['id'])
 assert entry['status']=='Ready'
 run(bulk.approve(db,users['hr'],'cycle',{'batch_id':batch['id'],'confirmed':True,'notes':BODY['reason'],'release_ready':True}))
 assert row['released_at'] and row['section_b_score'] is None
 assert row['overall_score']==row['section_a_score']
 assert 'averages' not in row['peer_summary'] and row['compensation_handoff']['values_hold']


def test_own_administrative_publication_requires_independent_submission_evidence():
 db,users,row,tasks=ready();operator={**users['p1'],'role':'hr_admin'}
 row['line_manager_id']='md'
 batch=run(bulk.prepare(db,operator,'cycle',{**BODY,'manager_score_final':True}))
 entry=next(e for e in batch['entries'] if e['review_id']==row['id'])
 assert entry['status']=='Blocked' and 'independently submitted manager' in entry['reason']
 assert not row.get('released_at') and row['peer_reconciliation_required']


def test_own_manager_final_preview_does_not_expose_unreleased_peer_answers():
 from utils import peer_reconciliation as reconcile
 db,users,row,tasks=ready();operator={**users['p1'],'role':'hr_admin'}
 row['manager_submitted_at']='2026-12-20T10:00:00+00:00';row['line_manager_id']='md'
 run(bulk.prepare(db,operator,'cycle',{**BODY,'manager_score_final':True}))
 candidate=run(reconcile.prepare(db,operator,row['id'],{'expected_version':row['version'],'manager_score_final':True}))
 assert candidate['new_results']['overall_score']==row['section_a_score']
 assert not candidate['new_results']['peer_summary'] and candidate['new_results']['section_b_score'] is None
