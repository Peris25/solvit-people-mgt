// Compare ISO calendar dates using Nairobi's date, regardless of browser timezone.
const nairobiDay = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'Africa/Nairobi', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
export function reviewProgress(review, today = nairobiDay()) {
  const overdue = due => due && today > due;
  if (review.acknowledged_at) return 'Completed - acknowledged';
  if (review.scores_released) return overdue(review.ack_due_on) ? 'Acknowledgement overdue' : 'Released - awaiting acknowledgement';
  if (review.status === 'Self_Draft') return overdue(review.self_due_on) ? 'Self-review overdue' : 'Awaiting self-review';
  if (review.status === 'Self_Submitted') return overdue(review.manager_due_on) ? 'Manager assessment overdue' : 'Awaiting manager assessment';
  if (review.status === 'Manager_Submitted') return 'Manager submitted - awaiting HR assessment';
  if (review.status === 'HR_Reviewed') return review.meeting_completed_at ? 'Meeting completed - awaiting HR release' : 'Awaiting review meeting';
  return review.status?.replaceAll('_', ' ') || 'Pending';
}
