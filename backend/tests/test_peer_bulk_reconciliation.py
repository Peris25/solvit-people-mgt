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
