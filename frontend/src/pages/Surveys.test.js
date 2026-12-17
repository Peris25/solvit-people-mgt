import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import Surveys from './Surveys';
import * as api from '../services/api';
import {useAuth} from '../context/AuthContext';
jest.mock('../services/api');jest.mock('../context/AuthContext');
global.IS_REACT_ACT_ENVIRONMENT=true;
let root,container;
beforeEach(()=>{container=document.createElement('div');document.body.appendChild(container);root=createRoot(container);useAuth.mockReturnValue({user:{role:'hr_admin'}});api.getSurveyWindows.mockResolvedValue({data:[{id:'survey',title:'Year End 2026 Alignment Survey',survey_type:'alignment_fte',status:'Open',response_count:12}]});});
afterEach(async()=>{await act(async()=>root.unmount());container.remove();jest.resetAllMocks();});
test('HR can see pending names without individual scores or answers',async()=>{
 api.getSurveyCompletion.mockResolvedValue({data:{title:'Year End 2026 Alignment Survey',eligible_count:14,completed_count:12,pending_count:2,unmatched_response_count:0,message:'These eligible employees have not submitted this survey.',pending:[{employee_name:'Synthetic Ada',role_title:'Manager'},{employee_name:'Synthetic Ben',role_title:'Support'}]}});
 await act(async()=>root.render(<Surveys/>));
 await act(async()=>[...container.querySelectorAll('button')].find(button=>button.textContent==='Who has not submitted?').click());
 expect(api.getSurveyCompletion).toHaveBeenCalledWith('survey');
 const list=container.querySelector('[aria-label="Survey completion"]');
 expect(list.textContent).toContain('12 of 14');expect(list.textContent).toContain('Synthetic Ada');expect(list.textContent).toContain('Synthetic Ben');
 expect(api.getSurveyResults).not.toHaveBeenCalled();expect(list.textContent).toContain('Individual survey answers and scores are not shown');
});
test('line managers are not offered the HR completion list',async()=>{
 useAuth.mockReturnValue({user:{role:'line_manager'}});
 await act(async()=>root.render(<Surveys/>));
 expect(container.textContent).not.toContain('Who has not submitted?');
 expect(api.getSurveyCompletion).not.toHaveBeenCalled();
});
test('unmatched responses display an uncertainty warning',async()=>{
 api.getSurveyCompletion.mockResolvedValue({data:{title:'Survey',eligible_count:14,completed_count:11,pending_count:3,unmatched_response_count:1,message:'Some responses could not be matched. Names are unconfirmed.',pending:[]}});
 await act(async()=>root.render(<Surveys/>));
 await act(async()=>[...container.querySelectorAll('button')].find(button=>button.textContent==='Who has not submitted?').click());
 expect(container.querySelector('[role="alert"]').textContent).toContain('unconfirmed');
});
