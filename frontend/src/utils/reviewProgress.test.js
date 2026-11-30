import {reviewProgress} from './reviewProgress';
test('shows current work and late completion separately', () => {
  expect(reviewProgress({status:'Self_Draft', self_due_on:'2026-11-29'}, '2026-11-30')).toBe('Self-review overdue');
  expect(reviewProgress({status:'Self_Submitted', manager_due_on:'2026-12-06'}, '2026-12-06')).toBe('Awaiting manager assessment');
  expect(reviewProgress({status:'Self_Submitted', manager_due_on:'2026-12-06'}, '2026-12-07')).toBe('Manager assessment overdue');
  expect(reviewProgress({status:'Manager_Submitted', late_manager_submission:{}}, '2026-12-07')).toBe('Manager submitted - awaiting HR assessment');
  expect(reviewProgress({scores_released:true, ack_due_on:'2026-12-22'}, '2026-12-23')).toBe('Acknowledgement overdue');
  expect(reviewProgress({acknowledged_at:'2026-12-23'}, '2026-12-23')).toBe('Completed - acknowledged');
});
