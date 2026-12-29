"""Temporary HR mail hold requested by the owner; release requires explicit configuration."""
import os
from utils.employee_integrity import find_employee,normalize_email

async def held(db,to):
 if os.environ.get('HR_EMAILS_PAUSED','true').strip().lower()=='false':return False
 addresses={normalize_email(v.strip()) for v in str(to).split(',') if v.strip()}
 # HR identities include both account and linked employee mailboxes.
 try:
  accounts=await db.users.find({'role':{'$in':['hr_admin','hr_manager','general_manager']}}).to_list(None)
  for account in accounts:
   mailboxes={normalize_email(account.get('email') or '')}
   if account.get('employee_id'):
    employee=await find_employee(db,account['employee_id'],account.get('tenant_id') or 'solvit')
    if employee:mailboxes.add(normalize_email(employee.get('work_email') or ''))
   if addresses & mailboxes:return True
 except Exception:
  # Recipient lookup failures must not bypass the temporary hold.
  return True
 return False
