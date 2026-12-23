import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import Performance from './Performance';
import PerformanceWorkflow, { CycleConfiguration } from '../components/PerformanceWorkflow';
import * as api from '../services/api';
import { deleteDraftReviews } from '../services/performanceDeletion';
jest.mock('../services/performanceDeletion');
import { useAuth } from '../context/AuthContext';
jest.mock('../services/api');
jest.mock('../context/AuthContext');
global.IS_REACT_ACT_ENVIRONMENT = true;
let container, root;
beforeEach(() => {
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container);
  useAuth.mockReturnValue({ user: { role: 'employee', employee_id: 'staff' } });
  api.getReviews.mockResolvedValue({ data: [] }); api.getActiveCycle.mockResolvedValue({ data: { is_active: false } });
  api.getReviewCycles.mockResolvedValue({ data: [] }); api.getTalentDensity.mockResolvedValue({ data: null });
  api.getEmployees.mockResolvedValue({ data: [] });
  api.getPerformanceV3Setup.mockResolvedValue({ data: { employees: [], cycles: [], roles: [], reviews: [], reviewers: [] } });
  api.getPerformanceV3Tasks.mockResolvedValue({ data: { peers: [], alignment: [], questions: [], peer_questions: [] } });
});
afterEach(async () => { await act(async () => root.unmount()); container.remove(); jest.clearAllMocks(); window.history.replaceState({}, '', '/'); });
const render = async element => { await act(async () => root.render(element)); };
const click = async text => { const target = [...container.querySelectorAll('button')].find(b => b.textContent === text); expect(target).toBeTruthy(); await act(async () => target.click()); };
const change = async (input, value) => { await act(async () => { Object.getOwnPropertyDescriptor(input.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : input.tagName === 'SELECT' ? HTMLSelectElement.prototype : HTMLInputElement.prototype, 'value').set.call(input, value); input.dispatchEvent(new Event('change', { bubbles: true })); input.dispatchEvent(new Event('input', { bubbles: true })); }); };
const submit = async form => { await act(async () => form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))); };
const review = extra => ({ id:'review', workflow_version:1, status:'Draft', section_a_kpis:[], ...extra });

test('staff empty state shows no fabricated active cycle or HR matrix/configuration', async () => {
  await render(<Performance />);
  expect(container.textContent).toContain('No review cycle currently active'); expect(container.textContent).toContain('No reviews yet');
  expect(container.textContent).not.toContain('Configure review cycle (HR)'); expect(container.textContent).not.toContain('9-Box Matrix');
});
test('review list displays employee names and authorized detail, not truncated identifiers', async () => {
  const row = review({ employee_id:'canonical-identifier', employee_name:'Synthetic Ada', scores_released:false });
  api.getReviews.mockResolvedValue({ data:[row] }); api.getReview.mockResolvedValue({ data:row });
  await render(<Performance />); expect(container.textContent).toContain('Synthetic Ada'); expect(container.textContent).not.toContain('canonica...');
  await click('View'); expect(api.getReview).toHaveBeenCalledWith('review'); expect(container.textContent).toContain('Final scores remain private');
});
test('load failure offers retry', async () => {
  api.getReviews.mockRejectedValue(new Error('offline')); await render(<Performance />);
  expect(container.querySelector('[role="alert"]').textContent).toContain('Unable to load');
});

test('line manager has a prominent own self-review button that opens the editable form', async () => {
  useAuth.mockReturnValue({user:{role:'line_manager',employee_id:'grace'}});
  const own=review({id:'own-review',employee_id:'grace',employee_name:'Synthetic Grace',workflow_version:3,status:'Self_Draft',cycle_type:'Year_End',cycle_year:2026,can_self_assess:true,section_a_kpis:[]});
  const team=review({id:'team-review',employee_id:'someone-else',employee_name:'Team member'});
  api.getReviews.mockResolvedValue({data:[team,own]}); api.getReview.mockResolvedValue({data:own});
  await render(<Performance/>);
  const section=container.querySelector('[aria-label="My self-review"]');
  expect(section.textContent).toContain('Complete my self-review');
  expect(section.textContent).not.toContain('Team member');
  await click('Complete my self-review');
  expect(api.getReview).toHaveBeenCalledWith('own-review');
  expect(container.querySelector('[aria-label="V3 performance assessment"] form')).toBeTruthy();
  expect(container.querySelector('[role="dialog"]').textContent).toContain('Complete your self-review');
  expect(container.querySelector('[role="dialog"]').textContent).not.toContain('Download PDF');
  expect(api.performanceV3Action).not.toHaveBeenCalled();
});

test('HR viewing another employee probation review is not given employee submission controls', async () => {
  useAuth.mockReturnValue({user:{role:'hr_admin',employee_id:'hr'}});
  const row=review({employee_id:'staff',employee_name:'Employee',cycle_type:'Probation',can_self_assess:false,can_hr_review:true});
  api.getReviews.mockResolvedValue({data:[row]}); api.getReview.mockResolvedValue({data:row});
  await render(<Performance/>); await click('View');
  const modal=container.querySelector('[data-testid="review-view-modal"]');
  expect(modal.textContent).toContain('employee must sign in to their own account');
  expect(modal.textContent).toContain('separate probation form');
  expect(modal.textContent).not.toContain('Submit to line manager');
});

test('a review email link fetches authorized detail even when it is absent from the list', async () => {
  window.history.replaceState({},'', '/performance?review=linked-review');
  const own=review({id:'linked-review',employee_id:'staff',employee_name:'Synthetic employee',can_self_assess:true});
  api.getReview.mockResolvedValue({data:own});
  await render(<Performance/>);
  expect(api.getReview).toHaveBeenCalledWith('linked-review');
  expect(container.querySelector('[data-testid="review-view-modal"]')).toBeTruthy();
});

test('missing review link reports unavailability and does not fabricate an editable form', async () => {
  window.history.replaceState({},'', '/performance?review=missing');
  api.getReview.mockRejectedValue(new Error('unavailable'));
  await render(<Performance/>);
  expect(container.querySelector('[role="alert"]').textContent).toContain('not assigned to this account');
  expect(container.querySelector('[aria-label="My self-review"]').textContent).toContain('HR must create and send');
  expect(container.querySelector('[data-testid="review-view-modal"]')).toBeNull();
});
test('self-assessment submits only employee fields through the staged endpoint', async () => {
  const updated = jest.fn(); api.submitReviewAssessment.mockResolvedValue({});
  await render(<PerformanceWorkflow review={review({ can_self_assess:true, section_a_kpis:[1,2,3].map(id => ({ id, objective:'Agreed goal', progress:0 })) })} onUpdated={updated} />);
  const areas = container.querySelectorAll('textarea');
  await change(areas[0], 'Summary'); await change(areas[1], 'Achievements'); await change(areas[2], 'Support');
  await submit(container.querySelector('form'));
  expect(api.submitReviewAssessment).toHaveBeenCalledWith('review','self',{ summary:'Summary', achievements:'Achievements', support_needed:'Support', submit:true });
  expect(updated).toHaveBeenCalledTimes(1); expect(container.textContent).not.toContain('Approve HR review');
});
test('manager form has KPI scores and evidence but no final score or HR inputs', async () => {
  await render(<PerformanceWorkflow review={review({ can_manage:true, status:'Self_Submitted', section_a_kpis:[1,2,3].map(id => ({ id, objective:'Agreed goal' })) })} onUpdated={jest.fn()} />);
  expect(container.textContent).toContain('Approve and send to HR'); expect(container.textContent).not.toContain('Section B score');
  expect(container.querySelectorAll('input[type="number"]').length).toBe(3);
});
test('HR releases scores separately after HR assessment', async () => {
  api.submitReviewAssessment.mockResolvedValue({});
  await render(<PerformanceWorkflow review={review({ can_hr_review:true, status:'HR_Reviewed' })} onUpdated={jest.fn()} />);
  await click('Release scores to employee'); expect(api.submitReviewAssessment).toHaveBeenCalledWith('review','release',{});
});
test('cycle configuration identifies conflicting policies and requires explicit confirmation', async () => {
  await render(<CycleConfiguration cycles={[]} onUpdated={jest.fn()} />);
  expect(container.textContent).toContain('50/30/20'); expect(container.textContent).toContain('60/25/15');
  expect([...container.querySelectorAll('button')].find(b => b.textContent === 'Configure cycle').disabled).toBe(true);
});

test('HR distributes configured reviews only after explicit confirmation', async () => {
  api.launchReviewCycle.mockResolvedValue({ data: { created: [{ employee_id: 'staff' }], existing: [], needs_review: [] } });
  await render(<CycleConfiguration cycles={[{ id: 'cycle', cycle_type: 'Year_End', cycle_year: 2026 }]} onUpdated={jest.fn()} />);
  await click('Send reviews to employees');
  expect(api.launchReviewCycle).not.toHaveBeenCalled();
  await click('Confirm send reviews');
  expect(api.launchReviewCycle).toHaveBeenCalledWith('cycle');
  expect(container.textContent).toContain('1 reviews sent');
});

test('HR can schedule a meeting after manager approval using a timezone-aware time', async () => {
  api.scheduleReviewMeeting.mockResolvedValue({ data: { id: 'review' } });
  await render(<PerformanceWorkflow review={review({ can_hr_review: true, status: 'Manager_Submitted' })} onUpdated={jest.fn()} />);
  await change(container.querySelector('[aria-label="Review meeting date"]'), '2099-11-05');
  await change(container.querySelector('[aria-label="Review meeting time"]'), '10:00');
  await change(container.querySelector('[aria-label="Review meeting location"]'), 'Office meeting room');
  await submit(container.querySelector('form'));
  expect(api.scheduleReviewMeeting).toHaveBeenCalledWith('review', { scheduled_at: new Date('2099-11-05T10:00').toISOString(), location: 'Office meeting room' });
});

test('employee cannot see HR meeting scheduling controls', async () => {
  await render(<PerformanceWorkflow review={review({ status: 'Manager_Submitted' })} onUpdated={jest.fn()} />);
  expect(container.querySelector('[aria-label="Review meeting time"]')).toBeNull();
});

test('suggested calendar dates never book a meeting without HR choosing a time and saving', async () => {
  api.getReviewMeetingOptions.mockResolvedValue({ data: { dates: ['2099-11-06'], notice: 'Confirm availability manually.' } });
  await render(<PerformanceWorkflow review={review({ can_hr_review: true, status: 'Manager_Submitted' })} onUpdated={jest.fn()} />);
  await click('Show suggested meeting dates');
  await click('2099-11-06');
  expect(container.querySelector('[aria-label="Review meeting date"]').value).toBe('2099-11-06');
  expect(container.querySelector('[aria-label="Review meeting time"]').value).toBe('');
  expect(api.scheduleReviewMeeting).not.toHaveBeenCalled();
  expect(container.textContent).toContain('manually');
});
test('historical publication has a separate approval reference and never sends new scores', async () => {
  api.submitReviewAssessment.mockResolvedValue({});
  await render(<PerformanceWorkflow review={{ id:'historical',status:'Completed',can_hr_review:true }} onUpdated={jest.fn()} />);
  await change(container.querySelector('input'), 'Approved historical publication'); await submit(container.querySelector('form'));
  expect(api.submitReviewAssessment).toHaveBeenCalledWith('historical','legacy-release',{ approval_reference:'Approved historical publication' });
});
test('backend rejection is visible and does not advance the workflow', async () => {
  const updated = jest.fn(); api.submitReviewAssessment.mockRejectedValue({ response:{ data:{ detail:'HR review is not complete' } } });
  await render(<PerformanceWorkflow review={review({ can_hr_review:true,status:'HR_Reviewed' })} onUpdated={updated} />);
  await click('Release scores to employee'); expect(container.querySelector('[role="alert"]').textContent).toContain('HR review is not complete');
  expect(updated).not.toHaveBeenCalled();
});
test('employee explicitly acknowledges agreed goals through the owner-scoped endpoint', async () => {
  api.updateReviewGoals.mockResolvedValue({});
  await render(<PerformanceWorkflow review={review({ can_self_assess:true, section_a_kpis:[1,2,3].map(id => ({ id, objective:'Agreed goal' })) })} onUpdated={jest.fn()} />);
  await click('Acknowledge agreed goals'); expect(api.updateReviewGoals).toHaveBeenCalledWith('review',{ action:'acknowledge' });
});


test('manager proposes date without confirming meeting or sending HR-only fields', async () => {
  api.proposeReviewMeeting.mockResolvedValue({ data: { id: 'review' } });
  await render(<PerformanceWorkflow review={review({ can_manage:true, status:'Manager_Submitted' })} onUpdated={jest.fn()} />);
  await change(container.querySelector('[aria-label="Review meeting date"]'), '2099-11-05');
  await change(container.querySelector('[aria-label="Review meeting time"]'), '10:00');
  expect(container.querySelector('[aria-label="Review meeting location"]')).toBeNull();
  await submit(container.querySelector('form'));
  expect(api.proposeReviewMeeting).toHaveBeenCalledWith('review', { scheduled_at:new Date('2099-11-05T10:00').toISOString() });
  expect(api.scheduleReviewMeeting).not.toHaveBeenCalled();
});

test('HR receives proposed local time ready for manual confirmation', async () => {
  await render(<PerformanceWorkflow review={review({ can_hr_review:true, status:'Manager_Submitted', meeting_proposal:{ scheduled_at:'2099-11-05T10:00:00Z' } })} onUpdated={jest.fn()} />);
  expect(container.textContent).toContain('Awaiting HR confirmation');
  expect(container.querySelector('[aria-label="Review meeting date"]').value).toBe('2099-11-05');
  expect(container.textContent).toContain('Meeting set');
});


test('Create Review always opens employee popup even with no configured cycles', async () => {
  useAuth.mockReturnValue({ user:{ role:'hr_admin',employee_id:'hr' } });
  await render(<Performance />);
  await act(async()=>container.querySelector('[data-testid="create-review-btn"]').click());
  expect(container.querySelector('[role="dialog"]')).toBeTruthy();
  expect(container.querySelector('.pv-employee-picker legend').textContent).toBe('Employees');
  expect(container.textContent).toContain('Self and peer deadline');
  expect(container.textContent).toContain('Manager deadline');
  expect(container.textContent).toContain('Meetings and HR release by');
  expect(api.configureReviewCycle).not.toHaveBeenCalled();
});


test('probation employee can submit without annual KPI scoring prerequisites',async()=>{
 await render(<PerformanceWorkflow review={review({cycle_type:'Probation',review_month:1,can_self_assess:true})} onUpdated={jest.fn()}/>);
 expect([...container.querySelectorAll('button')].find(b=>b.textContent==='Submit self-assessment').disabled).toBe(false);
 expect(container.textContent).not.toContain('Agreed goals / KPIs / OKRs');
});

test('probation manager sees qualitative fields and HR has no numeric scoring controls',async()=>{
 await render(<PerformanceWorkflow review={review({cycle_type:'Probation',review_month:3,can_manage:true,status:'Self_Submitted'})} onUpdated={jest.fn()}/>);
 expect(container.querySelector('[aria-label="Delivery against role expectations"]')).toBeTruthy();
 expect(container.querySelector('input[type="number"]')).toBeNull();
 await render(<PerformanceWorkflow review={review({cycle_type:'Probation',review_month:3,can_hr_review:true,status:'Manager_Submitted'})} onUpdated={jest.fn()}/>);
 expect(container.textContent).toContain('HR probation review');expect(container.querySelector('input[type="number"]')).toBeNull();
});


test('HR deletion names the draft and requires confirmation before removing it',async()=>{
 useAuth.mockReturnValue({user:{role:'hr_admin',employee_id:'hr'}});
 api.getReviews.mockResolvedValue({data:[review({employee_name:'Synthetic Employee',employee_id:'staff',can_delete:true,delete_version:'current',cycle_type:'Year_End',cycle_year:2026})]});
 deleteDraftReviews.mockResolvedValue({data:{deleted:['review']}});
 await render(<Performance/>);
 await click('Delete draft');
 expect(container.querySelector('[role="dialog"]').textContent).toContain('Synthetic Employee');
 expect(deleteDraftReviews).not.toHaveBeenCalled();
 expect([...container.querySelectorAll('button')].find(b=>b.textContent==='Delete reviews').disabled).toBe(true);
 await change(container.querySelector('[aria-label="Review deletion reason"]'),'Created in error; HR verified');
 await act(async()=>container.querySelector('[role="dialog"] input[type="checkbox"]').click());
 api.getReviews.mockResolvedValue({data:[]});
 await submit(container.querySelector('[role="dialog"] form'));
 expect(deleteDraftReviews).toHaveBeenCalledWith([{id:'review',version:'current'}],'Created in error; HR verified');
 expect(container.querySelector('[role="dialog"]')).toBeNull();
});

test('employees cannot see deletion controls even if stale response has a deletion flag',async()=>{
 api.getReviews.mockResolvedValue({data:[review({employee_name:'Synthetic Employee',can_delete:true})]});
 await render(<Performance/>);
 expect(container.textContent).not.toContain('Delete draft');expect(container.textContent).not.toContain('Delete selected');
});

test('cancel deletion leaves review intact without calling API',async()=>{
 useAuth.mockReturnValue({user:{role:'hr_admin',employee_id:'hr'}});
 api.getReviews.mockResolvedValue({data:[review({employee_name:'Synthetic Employee',can_delete:true,delete_version:'current'})]});
 await render(<Performance/>);await click('Delete draft');await click('Cancel');
 expect(deleteDraftReviews).not.toHaveBeenCalled();expect(container.textContent).toContain('Synthetic Employee');
});


test('executive assigned manager gets a clear assessment entry and opens the score form', async () => {
  useAuth.mockReturnValue({user:{role:'executive',employee_id:'md'}});
  const row=review({id:'manager-review',employee_id:'direct-report',employee_name:'Synthetic Direct Report',workflow_version:3,status:'Self_Submitted',cycle_type:'Year_End',cycle_year:2026,can_manage:true,can_hr_review:false,section_a_kpis:[],self_assessment:{actuals:{},values:[],accomplishments:[]},manager_due_on:'2026-12-06'});
  api.getReviews.mockResolvedValue({data:[row]});api.getReview.mockResolvedValue({data:row});
  await render(<Performance/>);
  expect(container.querySelector('[aria-label="Reviews to assess"]').textContent).toContain('Synthetic Direct Report');
  await click('Complete manager review');
  expect(api.getReview).toHaveBeenCalledWith('manager-review');
  expect(container.textContent).toContain('Submit to HR');
  expect(container.textContent).not.toContain('Calculate and confirm HR assessment');
  expect(api.performanceV3Action).not.toHaveBeenCalled();
});


test('pending replacement results are clearly labelled in the printable review',async()=>{
 useAuth.mockReturnValue({user:{role:'hr_admin',employee_id:'hr'}});
 const row=review({workflow_version:3,employee_id:'staff',employee_name:'Employee',status:'Completed',scores_released:true,peer_reconciliation_required:true,overall_score:1.5});
 api.getReviews.mockResolvedValue({data:[row]});api.getReview.mockResolvedValue({data:row});
 await render(<Performance/>);await click('View');
 expect(container.querySelector('.solvit-print-area [aria-label="Replacement 360 result status"]').textContent).toContain('historical results');
});


test('printing a review keeps its host visible and expands saved sections temporarily',async()=>{
 const row=review({employee_id:'staff',employee_name:'Synthetic Employee'});
 api.getReviews.mockResolvedValue({data:[row]});api.getReview.mockResolvedValue({data:row});
 await render(<Performance/>);await click('View');
 const area=container.querySelector('.solvit-print-area');
 expect(area.closest('.solvit-no-print')).toBeNull();
 const detail=document.createElement('details');detail.innerHTML='<summary>Saved assessment</summary><p>Saved manager comment</p>';area.appendChild(detail);
 await act(async()=>window.dispatchEvent(new Event('beforeprint')));
 expect(detail.open).toBe(true);
 await act(async()=>window.dispatchEvent(new Event('afterprint')));
 expect(detail.open).toBe(false);
 expect(api.performanceV3Action).not.toHaveBeenCalled();
});


test('executive can open the company nine-box without placement editing',async()=>{
 useAuth.mockReturnValue({user:{role:'executive',id:'leader'}});
 api.getCompanyPerformance.mockResolvedValue({data:{reviews:[],cycles:[]}});
 api.getNineBoxMatrix.mockResolvedValue({data:{Stars:[{employee_id:'staff',name:'Synthetic colleague',score:1.2}]}});
 await render(<Performance/>);
 await click('9-Box Matrix');
 expect(container.textContent).toContain('Synthetic colleague');
 expect(container.textContent).toContain('Read-only company matrix');
 expect(container.querySelector('[data-testid="ninebox-emp-staff"]').draggable).toBe(false);
 expect(api.updateNineBoxPlacement).not.toHaveBeenCalled();
});
