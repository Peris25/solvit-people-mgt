"""Explicit employee-specific reopening approved on 11 December 2026.

No stored deadlines or assessment answers are rewritten. This authorization
expires at the existing cycle review deadline and applies only to unsent self work.
"""
from utils.employee_integrity import tenant_of


def deadline(row, employee):
    original = row.get('manager_due_on')
    grace = (employee.get('work_email') or '').strip().lower() == 'gmungai@solvit.co.ke'
    approved = (tenant_of(employee) == 'solvit' and tenant_of(row) == 'solvit' and grace
                and row.get('workflow_version') == 3 and row.get('cycle_type') == 'Year_End'
                and row.get('cycle_year') == 2026 and row.get('status') == 'Self_Draft'
                and not row.get('manager_submitted_at') and not row.get('released_at'))
    if approved and row.get('review_due_on'):
        return max(original or '', row['review_due_on'])
    return original
