import {Blob as BinaryBlob} from 'buffer';
import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import ReviewPdfButton from './ReviewPdfButton';
import * as api from '../services/api';
jest.mock('../services/api');
global.IS_REACT_ACT_ENVIRONMENT=true;
let root,container;
const originalBlob=global.Blob;
beforeAll(()=>{global.Blob=BinaryBlob;});
afterAll(()=>{global.Blob=originalBlob;});
beforeEach(()=>{container=document.createElement('div');document.body.appendChild(container);root=createRoot(container);URL.createObjectURL=jest.fn(()=> 'blob:synthetic');URL.revokeObjectURL=jest.fn();});
afterEach(async()=>{await act(async()=>root.unmount());container.remove();jest.restoreAllMocks();jest.clearAllMocks();});
test('downloads the saved PDF without submitting or changing the review',async()=>{
 api.downloadReviewPdf.mockResolvedValue({data:new Blob(['%PDF-1.4\n'+' '.repeat(600)+'\n%%EOF'],{type:'application/pdf'})});
 const download=jest.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(()=>{});
 await act(async()=>root.render(<ReviewPdfButton review={{id:'review',employee_name:'Synthetic Employee'}}/>));
 await act(async()=>container.querySelector('button').click());
 expect(api.downloadReviewPdf).toHaveBeenCalledWith('review');
 expect(download).toHaveBeenCalledTimes(1);
 expect(download.mock.instances[0].download).toBe('performance-review-Synthetic-Employee.pdf');
 expect(api.performanceV3Action).not.toHaveBeenCalled();
});
test('download failure shows a retry message and leaves the button usable',async()=>{
 api.downloadReviewPdf.mockRejectedValue(new Error('Offline'));
 await act(async()=>root.render(<ReviewPdfButton review={{id:'review'}}/>));
 await act(async()=>container.querySelector('button').click());
 expect(container.querySelector('[role="alert"]').textContent).toContain('Your saved review is unchanged');
 expect(container.querySelector('button').disabled).toBe(false);
});


test.each(['', '<html>Error</html>', '%PDF-1.4 truncated'])('rejects an empty or incomplete PDF rather than downloading it',async content=>{
 api.downloadReviewPdf.mockResolvedValue({data:new Blob([content],{type:'application/pdf'})});
 const download=jest.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(()=>{});
 await act(async()=>root.render(<ReviewPdfButton review={{id:'review'}}/>));
 await act(async()=>container.querySelector('button').click());
 expect(download).not.toHaveBeenCalled();
 expect(container.querySelector('[role="alert"]').textContent).toContain('empty or incomplete');
});
