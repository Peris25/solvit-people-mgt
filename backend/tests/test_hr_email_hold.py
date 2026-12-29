from unittest.mock import AsyncMock,patch
from .test_notification_email import setup,run
from utils.email_service import send_email
from utils.hr_email_hold import held
from .integrity_fakes import account

def test_hr_mail_is_paused_including_linked_employee_address(monkeypatch):
 monkeypatch.setenv('OUTBOUND_EMAIL_ENABLED','true')
 monkeypatch.delenv('HR_EMAILS_PAUSED',raising=False)
 db,_,_=setup();db.users.docs.append(account('hr-login@example.com',role='hr_admin',employee_id='staff'))
 assert run(held(db,'hr-login@example.com')) and run(held(db,'staff@example.com'))
 assert not run(held(db,'other@example.com'))
 with patch('utils.email_service._resolve_smtp',new=AsyncMock()) as smtp:
  assert run(send_email(db,'staff@example.com',subject='Any HR message',html='<p>Body</p>'))['reason']=='hr_email_paused'
  smtp.assert_not_awaited()
 monkeypatch.setenv('HR_EMAILS_PAUSED','false')
 assert not run(held(db,'staff@example.com'))

def test_generic_recognition_mail_cannot_reach_transport(monkeypatch):
 monkeypatch.setenv('OUTBOUND_EMAIL_ENABLED','true')
 monkeypatch.setenv('HR_EMAILS_PAUSED','false')
 db,_,_=setup()
 with patch('utils.email_service._resolve_smtp',new=AsyncMock()) as smtp:
  result=run(send_email(db,'other@example.com',subject='Recognition update',html='<p>There is a recognition update.</p>'))
  assert result['reason']=='generic_notification_blocked';smtp.assert_not_awaited()
