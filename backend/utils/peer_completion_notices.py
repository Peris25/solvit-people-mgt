"""One portal-only HR receipt per completed reviewer and collection round."""
from utils import performance_v3 as process,performance_v3_admin as admin,performance_workflows as flow

async def sync(db,user,overview=None):
 flow.require_hr(user)
 overview=overview if overview is not None else await admin.completion_overview(db,user)
 existing={n['_id'] for n in await db.notifications.find(process.scoped(user,{'data.performance_peer_completion':True}),{'_id':1}).to_list(None)}
 for row in overview['rows']:
  if row['required_submissions']<=0 or row['submitted']<row['required_submissions'] or row['below_chosen_minimum']:continue
  for role in ('hr_admin','hr_manager','general_manager'):
   identity=process.key('peer-reviewer-completed',process.tenant_of(user),row['cycle_id'],row.get('round_id') or 'original',row['employee_id'],role)
   if identity in existing:continue
   await db.notifications.update_one({'_id':identity},{'$setOnInsert':{'id':str(identity),'tenant_id':process.tenant_of(user),'category':'Performance','recipient_role':role,
    'title':str(row['employee_name'] or 'Employee')+' completed their 360 reviews','message':'All assigned 360 reviews submitted.',
    'data':{'performance_peer_completion':True,'cycle_id':row['cycle_id'],'round_id':row.get('round_id'),'reviewer_employee_id':row['employee_id']},
    'is_read':False,'created_at':flow.now(),'v3_email_pending':False,'email_delivery_checked':True}},upsert=True)


async def after_submission(db,tenant):
 # Internal service context, never supplied by a caller or used to expose answers.
 import logging
 try:await sync(db,{'tenant_id':tenant,'role':'hr_admin','id':'peer-completion-service'})
 except Exception:logging.getLogger(__name__).warning('Peer completion receipts pending reconciliation')
