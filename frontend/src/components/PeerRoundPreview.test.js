import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import PeerRoundPreview from './PeerRoundPreview';
import * as api from '../services/api';
jest.mock('../services/api');
global.IS_REACT_ACT_ENVIRONMENT=true;
let root,container;
beforeEach(()=>{container=document.createElement('div');document.body.appendChild(container);root=createRoot(container);api.getPeerRoundPreview.mockResolvedValue({data:null});});
afterEach(async()=>{await act(async()=>root.unmount());container.remove();jest.resetAllMocks();});
const change=async(input,value)=>{await act(async()=>{Object.getOwnPropertyDescriptor(input.tagName==='SELECT'?HTMLSelectElement.prototype:HTMLInputElement.prototype,'value').set.call(input,value);input.dispatchEvent(new Event('change',{bubbles:true}));input.dispatchEvent(new Event('input',{bubbles:true}));});};
const plan={id:'preview',seed:'fixed-seed',starts_on:'2026-12-10',due_on:'2026-12-20',summary:{minimum_received:5,maximum_received:7,average_received:6,cross_functional_percent:25,proposed_cap:8,effective_cap:9,shortfalls:0,below_three:[]},preserved:{assignments:20,submitted_assignments:12,draft_assignments:3,responses:12},issues:[],warnings:[],employees:[]};
test('preview displays preservation and balance information without offering activation or sending reviews',async()=>{
 api.previewPeerRound.mockResolvedValue({data:plan});
 await act(async()=>root.render(<PeerRoundPreview cycles={[{id:'cycle',workflow_version:3,status:'Open',cycle_type:'Year_End',cycle_year:2026}]}/>));
 await change(container.querySelector('select'),'cycle');
 const dates=container.querySelectorAll('input[type="date"]');await change(dates[0],'2026-12-10');await change(dates[1],'2026-12-20');
 await act(async()=>container.querySelector('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true})));
 expect(api.previewPeerRound).toHaveBeenCalledWith('cycle',{starts_on:'2026-12-10',due_on:'2026-12-20',cap:null});
 expect(container.textContent).toContain('Preview only - not activated');
 expect(container.textContent).toContain('12 submitted tasks');
 expect(container.textContent).toContain('not submitted responses');
 expect(api.performanceV3Action).not.toHaveBeenCalled();
 expect([...container.querySelectorAll('button')].some(button=>/activate|send|return/i.test(button.textContent))).toBe(false);
});
test('reopening a saved preview displays the stored plan without resampling assignments',async()=>{
 api.getPeerRoundPreview.mockResolvedValue({data:plan});
 await act(async()=>root.render(<PeerRoundPreview cycles={[{id:'cycle',workflow_version:3,status:'Open',cycle_type:'Year_End',cycle_year:2026}]}/>));
 await change(container.querySelector('select'),'cycle');
 expect(container.textContent).toContain('fixed-seed');
 expect(container.querySelector('input[type="date"]').value).toBe('2026-12-10');
 expect(api.previewPeerRound).not.toHaveBeenCalled();
});


test('HR activation is explicit and submitted replacement tasks can be returned without score disclosure',async()=>{
 const available={...plan,activation_available:true,can_activate:true};
 const active={...plan,active_round:{id:'round',submitted:1,assignments:5,collection_ends_on:'2026-12-20',tasks:[{id:'submitted-task',reviewer_name:'Reviewer',employee_name:'Colleague',relationship:'Peer',status:'Submitted'}]}};
 api.getPeerRoundPreview.mockResolvedValueOnce({data:available}).mockResolvedValue({data:active});
 api.performanceV3Action.mockResolvedValue({data:{status:'Active'}});
 await act(async()=>root.render(<PeerRoundPreview cycles={[{id:'cycle',workflow_version:3,status:'Open',cycle_type:'Year_End',cycle_year:2026}]}/>));
 await change(container.querySelector('select'),'cycle');
 expect(api.performanceV3Action).not.toHaveBeenCalled();
 const reason=container.querySelector('textarea');
 await act(async()=>{Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(reason,'Redo skewed review assignments');reason.dispatchEvent(new Event('input',{bubbles:true}));});
 await act(async()=>container.querySelector('input[type="checkbox"]').click());
 const activation=[...container.querySelectorAll('form')].find(form=>form.textContent.includes('Activate this saved preview'));
 await act(async()=>activation.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true})));
 expect(api.performanceV3Action).toHaveBeenCalledWith('cycles','cycle','peer-round-activate',{preview_id:'preview',reason:'Redo skewed review assignments',confirmed:true});
 expect(container.textContent).toContain('Full regeneration is locked');
 expect(container.textContent).toContain('Return a replacement submission for correction');
 expect(container.textContent).not.toContain('Individual scores');
});
