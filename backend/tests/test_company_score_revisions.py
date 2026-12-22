from copy import deepcopy
import pytest
from fastapi import HTTPException
from utils import company_score_revisions as company
from .test_peer_reconciliation import ready
from .test_profile_self_service import run
BODY={'nps':25,'csat':5,'source_reference':'Synthetic averages','reason':'Apply synthetic company results to the cycle'}

def fixture():
 db,users,row,tasks=ready(True)
 original_find=db.performance_reviews.find
 db.performance_reviews.find=lambda query,projection=None,**kwargs:original_find(query,projection)
 db.performance_reviews.docs=[row]
 row.update(peer_reconciliation_required=False,section_b_score=2.0,peer_summary={'score':2.0,'response_count':3,'averages':[8]*5},overall_score=1.5,final_score_policy='manager_submitted_kpi')
 return db,users,row

def test_company_revision_previews_then_publishes_with_full_history_and_no_duplicate_notices():
 db,users,row=fixture();before=deepcopy(row);responses=deepcopy(db.performance_peer_responses.docs);tasks=deepcopy(db.performance_peer_tasks.docs)
 batch=run(company.preview(db,users['hr'],'cycle',BODY))
 assert batch['company_score']==2 and batch['entries'][0]['proposed_score']==1.75 and not batch['blocked']
 assert row==before
 result=run(company.publish(db,users['hr'],'cycle',{'preview_id':batch['id'],'confirmed':True}))
 assert result['status']=='Published' and row['overall_score']==1.75 and row['section_c_score']==2
 assert row['section_a_score']==before['section_a_score'] and row['peer_summary']==before['peer_summary'] and row['manager_assessment']==before['manager_assessment']
 assert row['acknowledged_at'] is None and row['final_score_policy']=='weighted_50_30_20'
 assert db.performance_peer_responses.docs==responses and db.performance_peer_tasks.docs==tasks
 assert any(b.get('original')==before for b in db.removed_employee_records.docs)
 counts=(len(db.notifications.docs),len(db.removed_employee_records.docs))
 run(company.publish(db,users['hr'],'cycle',{'preview_id':batch['id'],'confirmed':True}))
 assert counts==(len(db.notifications.docs),len(db.removed_employee_records.docs))

def test_stale_preview_and_unconfirmed_publication_do_not_change_scores():
 db,users,row=fixture();batch=run(company.preview(db,users['hr'],'cycle',BODY));before=deepcopy(row)
 with pytest.raises(HTTPException):run(company.publish(db,users['hr'],'cycle',{'preview_id':batch['id'],'confirmed':False}))
 assert row==before
 row['acknowledged_at']='synthetic-new-ack'
 with pytest.raises(HTTPException):run(company.publish(db,users['hr'],'cycle',{'preview_id':batch['id'],'confirmed':True}))
 assert row['overall_score']==1.5 and row['acknowledged_at']=='synthetic-new-ack'

def test_non_hr_denied_and_missing_approved_values_never_receive_an_invented_score():
 db,users,row=fixture()
 with pytest.raises(HTTPException):run(company.preview(db,users['p1'],'cycle',BODY))
 row['section_b_score']=None
 batch=run(company.preview(db,users['hr'],'cycle',BODY))
 assert batch['blocked']
 with pytest.raises(HTTPException):run(company.publish(db,users['hr'],'cycle',{'preview_id':batch['id'],'confirmed':True}))
 assert row['overall_score']==1.5


def test_mid_publication_failure_rolls_back_scores_company_values_and_notices():
 from unittest.mock import patch,AsyncMock
 db,users,row=fixture();batch=run(company.preview(db,users['hr'],'cycle',BODY))
 before=deepcopy(db.performance_reviews.docs);cycle=deepcopy(db.performance_cycles.docs);notices=deepcopy(db.notifications.docs)
 with patch.object(db.notifications,'insert_many',new=AsyncMock(side_effect=RuntimeError('Synthetic transaction failure'))):
  with pytest.raises(RuntimeError):run(company.publish(db,users['hr'],'cycle',{'preview_id':batch['id'],'confirmed':True}))
 assert db.performance_reviews.docs==before and db.performance_cycles.docs==cycle and db.notifications.docs==notices
 assert next(b for b in db.system_settings.docs if b.get('id')==batch['id'])['status']=='Prepared'
