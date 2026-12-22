import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import CompanyPerformanceOverview from './CompanyPerformanceOverview';
import * as api from '../services/api';
jest.mock('../services/api');
global.IS_REACT_ACT_ENVIRONMENT=true;
let root,container;
beforeEach(()=>{container=document.createElement('div');document.body.appendChild(container);root=createRoot(container);});
afterEach(async()=>{await act(async()=>root.unmount());container.remove();jest.resetAllMocks();});
test('company overview filters staff and opens a read-only review without action controls',async()=>{
 api.getCompanyPerformance.mockResolvedValue({data:{cycles:[{id:'c',cycle_type:'Year_End',cycle_year:2026}],selected_cycle_id:'c',reviews:[{id:'r',employee_name:'Synthetic Staff',role_title:'Specialist',department:'Operations',manager_name:'Synthetic Manager',overall_score:2.27,released:true,acknowledged:false,can_view_internal_performance:true,nine_box_placement:'Exit_Track'}]}});
 api.getCompanyReview.mockResolvedValue({data:{id:'r',employee_name:'Synthetic Staff',company_readonly:true,scores_released:true,overall_score:2.27,can_view_internal_performance:true,nine_box_placement:'Exit_Track',section_a_kpis:[]}});
 await act(async()=>root.render(<CompanyPerformanceOverview/>));
 expect(container.textContent).toContain('Synthetic Staff');expect(container.textContent).toContain('Released - awaiting acknowledgement');
 await act(async()=>[...container.querySelectorAll('button')].find(b=>b.textContent==='View review').click());
 expect(container.querySelector('[aria-label="Read-only employee review"]')).not.toBeNull();
 expect(container.textContent).not.toContain('Submit to HR');expect(api.performanceV3Action).not.toHaveBeenCalled();
});
