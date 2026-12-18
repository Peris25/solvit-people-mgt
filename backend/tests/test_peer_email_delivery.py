from unittest.mock import AsyncMock, patch
import pytest
from .test_performance_email_body import fixture
from .test_profile_self_service import run
from utils import performance_v3_reminders as reminders

@pytest.mark.parametrize("outcome,pending", [
 ({"status":"sent"},False),
 ({"status":"failed"},True),
 ({"status":"skipped"},True),
 ({"status":"skipped","previous_status":"failed"},True),
 ({"status":"skipped","previous_status":"sent"},False),
 ({"status":"skipped","previous_status":"dispatching"},True),
])
def test_delivery_only_completed_on_provider_acceptance(monkeypatch,outcome,pending):
 monkeypatch.setenv("OUTBOUND_EMAIL_ENABLED","true")
 db,review,notice=fixture()
 db.notifications.docs=[notice]
 with patch("utils.email_routing.action_email",new=AsyncMock(return_value=outcome)) as send:
  run(reminders.deliver(db,"solvit"))
 assert notice["v3_email_pending"] is pending
 assert send.await_args.args[7]=="performance.notification"

def test_no_recipient_remains_pending(monkeypatch):
 monkeypatch.setenv("OUTBOUND_EMAIL_ENABLED","true")
 db,review,notice=fixture(recipient="missing")
 db.notifications.docs=[notice]
 with patch("utils.email_routing.action_email",new=AsyncMock()) as send:
  run(reminders.deliver(db,"solvit"))
 assert notice["v3_email_pending"] is True
 assert notice["v3_email_delivery_state"]=="no_recipient"
 send.assert_not_awaited()


def test_hr_diagnostics_are_read_only_and_scoped():
 from datetime import date
 from utils import peer_email_status,performance_v3 as process
 from .test_peer_rounds import fixture as round_fixture,preview,activate,BatchCollection
 from fastapi import HTTPException
 db,users=round_fixture()
 db.email_log=BatchCollection()
 db.email_delivery_config=BatchCollection()
 with patch.object(process,"today",return_value=date(2026,12,10)):
  activate(db,users,preview(db,users))
 result=run(peer_email_status.status(db,users["hr"],"cycle"))
 assert result["tasks"]>0
 assert result["counts"]["not_attempted"]==result["tasks"]
 assert result["counts"]["portal_notice_missing"]==0
 assert "@" not in str(result)
 with pytest.raises(HTTPException):run(peer_email_status.status(db,users["p1"],"cycle"))


def test_peer_reminders_are_portal_only_but_new_requests_still_deliver(monkeypatch):
 from utils import notification_email
 monkeypatch.setenv("OUTBOUND_EMAIL_ENABLED","true")
 db,review,notice=fixture("peer-reminder:task:2026-12-18")
 notice["data"]["performance_peer_task_id"]="task"
 db.notifications.docs=[notice]
 assert notification_email.managed_elsewhere(notice)
 with patch("utils.email_routing.action_email",new=AsyncMock()) as send:
  run(reminders.deliver(db,"solvit"))
 send.assert_not_awaited()
 assert notice["v3_email_pending"] is False
 assert notice["v3_email_delivery_state"]=="portal_reminder_only"
 for event in ("peer-replacement:new-task","peer-correction:corrected-task"):
  notice["data"]["performance_event"]=event
  assert not notification_email.managed_elsewhere(notice)


def test_shortfall_alerts_are_hidden_without_deleting_history():
 from utils import notification_email
 from utils.notification_centre import list_inbox
 from .test_notification_centre import fixture as inbox_fixture,notice
 db,users=inbox_fixture()
 alert=notice(category="Performance",recipient_id="staff",data={"performance_v3":True,"performance_event":"peer-shortfall:2026-12-18"})
 db.notifications.docs=[alert]
 assert notification_email.managed_elsewhere(alert)
 assert run(list_inbox(db,users["staff"]))["unread_count"]==0
 assert db.notifications.docs==[alert]

def test_completion_overview_contains_counts_not_answers():
 from datetime import date
 from utils import performance_v3_admin as admin,performance_v3 as process
 from .test_peer_rounds import fixture as round_fixture,preview,activate
 from fastapi import HTTPException
 db,users=round_fixture()
 with patch.object(process,"today",return_value=date(2026,12,10)):
  activate(db,users,preview(db,users))
 result=run(admin.completion_overview(db,users["hr"]))
 assert result["cycles"] and result["rows"]
 assert all("scores" not in row and "reviewer_employee_id" not in row for row in result["rows"])
 with pytest.raises(HTTPException):run(admin.completion_overview(db,users["p1"]))


def test_hr_completion_receipts_are_once_per_reviewer_round_and_portal_only():
 from utils.peer_completion_notices import sync
 from .test_peer_rounds import fixture as round_fixture
 db,users=round_fixture()
 row={'cycle_id':'cycle','round_id':'round','employee_id':'p1','employee_name':'Synthetic Reviewer','required_submissions':5,'submitted':5,'below_chosen_minimum':False}
 overview={'rows':[row,{**row,'employee_id':'p2','submitted':4}]}
 run(sync(db,users['hr'],overview));run(sync(db,users['hr'],overview))
 notices=[n for n in db.notifications.docs if (n.get('data') or {}).get('performance_peer_completion')]
 assert len(notices)==3
 assert all('Synthetic Reviewer completed' in n['title'] and n['v3_email_pending'] is False for n in notices)
 assert all('scores' not in n['data'] and 'performance_peer_task_id' not in n['data'] for n in notices)

def test_replacement_assignments_collapse_to_one_inbox_card_without_deletion():
 from utils.notification_centre import list_inbox
 from .test_notification_centre import fixture as inbox_fixture,notice
 db,users=inbox_fixture()
 db.notifications.docs=[notice(recipient_id='staff',category='Performance',data={'performance_v3':True,'cycle_id':'cycle','performance_event':'peer-replacement:'+str(i),'performance_peer_task_id':str(i)}) for i in range(5)]
 with patch('utils.notification_centre.related_link',new=AsyncMock(return_value=('/performance?peer=task',None))):
  result=run(list_inbox(db,users['staff']))
 assert len(result['items'])==1 and result['unread_count']==1
 assert result['items'][0]['title']=='Your 360 reviews are ready'
 assert len(db.notifications.docs)==5


def test_completion_link_rechecks_work_returned_for_correction():
 from datetime import date
 from utils.peer_completion_notices import sync
 from utils.notification_centre import related_link
 from utils import performance_v3 as process
 from .test_peer_rounds import fixture as round_fixture,preview,activate
 db,users=round_fixture()
 with patch.object(process,'today',return_value=date(2026,12,10)):
  activate(db,users,preview(db,users))
 tasks=[t for t in db.performance_peer_tasks.docs if t.get('round_id') and t['reviewer_employee_id']=='p1']
 for task in tasks:task['status']='Submitted'
 run(sync(db,users['hr']))
 row=next(n for n in db.notifications.docs if (n.get('data') or {}).get('performance_peer_completion') and n['data']['reviewer_employee_id']=='p1')
 assert run(related_link(db,users['hr'],row,'Performance'))[0]=='/performance'
 tasks[0]['status']='Assigned'
 assert run(related_link(db,users['hr'],row,'Performance'))==(None,None)
