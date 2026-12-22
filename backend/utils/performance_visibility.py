"""Internal talent decisions never enter employee-facing review projections."""
from copy import deepcopy
from utils.employee_access import reference_ids
INTERNAL={'Stars','Core_Contributor','Culture_Risk','Realignment_Needed','Exit_Track'}

def internal_reader(user,employee=None):
 own=bool(employee and user.get('employee_id') in reference_ids(employee))
 return not own and user.get('role') in {'hr_admin','hr_manager','general_manager','executive'}

def project(result,user,employee=None):
 result=deepcopy(result);allowed=internal_reader(user,employee)
 result['can_view_internal_performance']=allowed
 if allowed:return result
 for field in ('nine_box_placement','hr_summary','internal_notes','hr_notes','actual_corrections','peer_reconciliation_note'):
  result.pop(field,None)
 if result.get('rating') in INTERNAL:result.pop('rating',None)
 result['outcomes']=[o for o in result.get('outcomes',[]) if isinstance(o,dict) and o.get('audience')=='employee']
 for field in ('manager_assessment','probation_manager_draft'):
  if isinstance(result.get(field),dict):
   for key in ('recommendation','internal_notes','hr_notes','nine_box_placement','retention_signal'):result[field].pop(key,None)
 return result
