"""Employee result wording, only for verified release events and published reviews."""
from utils import performance_workflows as flow
from utils.employee_integrity import find_employee,tenant_of
from utils.employee_access import find_linked_record,reference_ids
EVENTS={'released','peer-results-revised','company-results-revised','performance.assessment.release','performance.historical.released'}

def wording(review):
 period={'Year_End':'Year End','Mid_Year':'Mid Year','Probation':'Probation'}.get(review.get('cycle_type'),'')
 period=' '.join(str(v) for v in (period,review.get('cycle_year')) if v)
 return {'title':f"Your {period+' ' if period else ''}performance review results are ready",'message':'Your performance review results have been released. Please review your scores and manager feedback, then acknowledge that you have read them.','link_label':'View my results'}

async def for_recipient(db,notification,recipient):
 data=notification.get('data') or {}
 if str(data.get('performance_event') or '').split(':',1)[0] not in EVENTS or not data.get('performance_review_id') or not recipient:return None
 try:review=await find_linked_record(db.performance_reviews,data['performance_review_id'],notification)
 except flow.HTTPException:return None
 if review.get('cycle_type')=='Probation':return None
 employee=await find_employee(db,review.get('employee_id'),tenant_of(notification))
 if not employee or recipient not in reference_ids(employee) or not flow.released(review):return None
 return wording(review)
