import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import PeerReviewSelector from './PeerReviewSelector';
import * as api from '../services/api';
jest.mock('../services/api');
global.IS_REACT_ACT_ENVIRONMENT = true;
let root, container;
const task = (id, name, can_submit = true) => ({ id, cycle_id:'cycle', employee_id:id, employee_name: name, role_title: 'Synthetic role', department: 'Synthetic department', status: 'Assigned', due_on: '2099-11-07', can_submit });
const data = peers => ({ data: { peers, peer_questions: ['Integrity', 'Ownership', 'Teamwork', 'Solutions', 'Timeliness'] } });
beforeEach(() => { container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container); api.getPerformanceV3Tasks.mockResolvedValue(data([task('one', 'First colleague'), task('two', 'Second colleague'), task('three','Third colleague'), task('four','Fourth colleague'), task('five','Fifth colleague'), task('closed', 'Expired colleague', false)])); api.performanceV3Action.mockImplementation(async (kind,id,action) => ({data:{status:action==='start'?'Started':action==='draft'?'Draft saved':'Submitted'}})); });
afterEach(async () => { await act(async () => root.unmount()); container.remove(); jest.resetAllMocks(); });
const render = async () => { await act(async () => root.render(<PeerReviewSelector />)); };
const change = async (element, value) => { await act(async () => { Object.getOwnPropertyDescriptor(element.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLSelectElement.prototype, 'value').set.call(element, value); element.dispatchEvent(new Event('change', { bubbles: true })); element.dispatchEvent(new Event('input', { bubbles: true })); }); };

test('colleague dropdown shows only eligible assigned colleagues', async () => {
  await render(); const select = container.querySelector('[aria-label="Colleague to review"]');
  expect(select.textContent).toContain('First colleague'); expect(select.textContent).toContain('Second colleague');
  expect(select.textContent).not.toContain('Expired colleague'); expect(container.querySelectorAll('input[type="radio"]')).toHaveLength(0);
});

test('submits selected task using V3 scale and removes it after success', async () => {
  await render();
  await change(container.querySelector('[aria-label="Colleague to review"]'), 'two');
  expect(container.querySelectorAll('input[type="radio"]')).toHaveLength(55);
  for (const radio of container.querySelectorAll('input[type="radio"][value="8"]')) {
    await act(async () => radio.click());
    expect(radio.checked).toBe(true);
  }
  const selects = [...container.querySelectorAll('select')]; await change(selects[selects.length - 1], '10');
  await act(async () => container.querySelector('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
  expect(api.performanceV3Action).toHaveBeenCalledWith('peers', 'two', 'submit', { scores: [8, 8, 8, 8, 8], retain: 10, relationship: 'Peer', strengthens_team: '', more_effective: '' });
  expect(api.submitForm).not.toHaveBeenCalled();
  expect(container.textContent).toContain('Second colleague submitted successfully');
  expect([...container.querySelector('[aria-label="Colleague to review"]').options].some(o => o.value === 'two')).toBe(false);
});

test('changing colleague clears unsaved ratings to prevent accidental attribution', async () => {
  await render(); const select = container.querySelector('[aria-label="Colleague to review"]');
  await change(select, 'one');
  await act(async () => container.querySelector('[aria-label="Integrity: 9 out of 10"]').click());
  expect(container.querySelector('[aria-label="Integrity: 9 out of 10"]').checked).toBe(true);
  await change(select, 'two');
  expect(container.querySelectorAll('input[type="radio"]:checked')).toHaveLength(0);
  expect(container.querySelector('form').checkValidity()).toBe(false);
});

test('empty and failed loading states are explicit', async () => {
  api.getPerformanceV3Tasks.mockResolvedValue(data([])); await render(); expect(container.textContent).toContain('No peer reviews are currently open');
  await act(async () => root.unmount()); root = createRoot(container); api.getPerformanceV3Tasks.mockRejectedValue(new Error('Unavailable')); await render();
  expect(container.querySelector('[role="alert"]').textContent).toContain('Unable to load eligible colleagues');
});

test('fewer than five chosen colleagues blocks submission but allows a private draft', async () => {
  api.getPerformanceV3Tasks.mockResolvedValue(data([task('one','First colleague')]));await render();
  await change(container.querySelector('[aria-label="Colleague to review"]'),'one');
  const submitButton=[...container.querySelectorAll('button')].find(button=>button.textContent==='Submit peer review');
  expect(submitButton.disabled).toBe(true);
  expect(document.getElementById(submitButton.getAttribute('aria-describedby')).textContent).toContain('Add 4 more colleagues');
  await act(async()=>[...container.querySelectorAll('button')].find(button=>button.textContent==='Save draft').click());
  expect(api.performanceV3Action).toHaveBeenCalledWith('peers','one','draft',expect.objectContaining({scores:['','','','',''],strengthens_team:'',more_effective:''}));
  expect(container.textContent).toContain('Peer review draft saved.');
});

test('a server response without submission confirmation keeps the review open', async () => {
  await render();await change(container.querySelector('[aria-label="Colleague to review"]'),'one');
  api.performanceV3Action.mockResolvedValue({data:null,status:500});
  await act(async()=>container.querySelector('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true})));
  expect(container.querySelector('[role="alert"]').textContent).toContain('Submission was not confirmed');
  expect(container.querySelector('[role="status"]')).toBeNull();
  expect(container.querySelector('[aria-label="Colleague to review"]').value).toBe('one');
});


test('late peer review requires a reason, permits drafts, and submits the reason with completed ratings',async()=>{
 const peers=['one','two','three','four','five'].map(id=>({...task(id,id),is_late:true,late_submit_until:'2099-11-14'}));
 api.getPerformanceV3Tasks.mockResolvedValue(data(peers));await render();
 await change(container.querySelector('[aria-label="Colleague to review"]'),'one');
 expect(container.textContent).toContain('Late feedback is accepted with a reason until HR finalizes or freezes the results');
 await act(async()=>[...container.querySelectorAll('button')].find(button=>button.textContent==='Save draft').click());
 expect(api.performanceV3Action).toHaveBeenCalledWith('peers','one','draft',expect.objectContaining({late_reason:''}));
 for(const radio of container.querySelectorAll('input[type="radio"][value="8"]'))await act(async()=>radio.click());
 const relationshipSelects=[...container.querySelectorAll('select')];await change(relationshipSelects[relationshipSelects.length-1],'10');
 api.performanceV3Action.mockClear();
 await act(async()=>container.querySelector('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true})));
 expect(api.performanceV3Action).not.toHaveBeenCalled();expect(container.querySelector('[role="alert"]').textContent).toContain('Enter a reason');
 await change(container.querySelector('[aria-label="Reason for late peer review"]'),'Portal access was unavailable.');
 await act(async()=>container.querySelector('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true})));
 expect(api.performanceV3Action).toHaveBeenCalledWith('peers','one','submit',expect.objectContaining({scores:[8,8,8,8,8],late_reason:'Portal access was unavailable.'}));
});

test('initial cycle selection prefers a cycle with available colleagues',async()=>{
 api.getPerformanceV3Tasks.mockResolvedValue({data:{peers:[],peer_questions:[],peer_choices:[{cycle_id:'old',cycle_title:'Old cycle',employee_id:'old-person',review_id:null,unavailable_reason:'The deadline has passed'},{cycle_id:'current',cycle_title:'Current cycle',employee_id:'current-person',review_id:'current-review',employee_name:'Current colleague'}]}});
 await render();expect(container.querySelector('select').value).toBe('current');
 expect(container.querySelector('[aria-label="Add colleague to review"]').textContent).toContain('Current colleague');
});

test('a peer form crossing the deadline reveals the reason without clearing selected ratings',async()=>{
 await render();await change(container.querySelector('[aria-label="Colleague to review"]'),'one');
 await act(async()=>container.querySelector('[aria-label="Integrity: 9 out of 10"]').click());
 api.performanceV3Action.mockRejectedValue({response:{data:{detail:'Reason for late peer review is required'}}});
 await act(async()=>container.querySelector('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true})));
 expect(container.querySelector('[aria-label="Reason for late peer review"]')).not.toBeNull();
 expect(container.querySelector('[aria-label="Integrity: 9 out of 10"]').checked).toBe(true);
});


test('automatic replacement round has only assigned cards and restores private correction answers',async()=>{
 const assigned={...task('replacement','Assigned colleague'),round_id:'round',selection_mode:'automatic',can_remove:false,returned_reason:'Please check these values again',draft:{scores:[8,8,8,8,8],retain:10,strengthens_team:'Earlier saved feedback'}};
 api.getPerformanceV3Tasks.mockResolvedValue(data([assigned]));
 await render();
 expect(container.querySelector('[aria-label="Add colleague to review"]')).toBeNull();
 expect(container.querySelector('[aria-label="Colleague to review"]')).toBeNull();
 const open=[...container.querySelectorAll('button')].find(button=>button.textContent.includes('Assigned colleague'));
 await act(async()=>open.click());
 expect(container.textContent).not.toContain('Working relationship');
 expect(container.textContent).toContain('Please check these values again');
 expect([...container.querySelectorAll('textarea')].some(input=>input.value==='Earlier saved feedback')).toBe(true);
 expect(container.querySelector('button.primary').disabled).toBe(false);
 await act(async()=>container.querySelector('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true})));
 expect(api.performanceV3Action).toHaveBeenCalledWith('peers','replacement','submit',expect.objectContaining({scores:[8,8,8,8,8],retain:10}));
 const sent=api.performanceV3Action.mock.calls.find(call=>call[2]==='submit')[3];
 expect(sent.relationship).toBeUndefined();
});


test('an automatic round with no eligible assigned colleagues never shows manual selection',async()=>{
 api.getPerformanceV3Tasks.mockResolvedValue({data:{peers:[],peer_choices:[],peer_questions:[],automatic_peer_cycles:[{id:'cycle',title:'Replacement round'}]}});
 await render();
 expect(container.querySelector('[aria-label="Add colleague to review"]')).toBeNull();
 expect(container.querySelector('[aria-label="Colleague to review"]')).toBeNull();
 expect(container.textContent).toContain('cannot add or remove colleagues');
});


test('opening a requested review brings its form into view and focuses it',async()=>{
 const scroll=jest.fn();Element.prototype.scrollIntoView=scroll;
 await act(async()=>root.render(<PeerReviewSelector initialTaskId="one"/>));
 const form=container.querySelector('form[aria-label="Peer review for First colleague"]');
 expect(form).not.toBeNull();expect(document.activeElement).toBe(form);expect(scroll).toHaveBeenCalled();
 delete Element.prototype.scrollIntoView;
});
