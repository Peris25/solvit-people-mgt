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
