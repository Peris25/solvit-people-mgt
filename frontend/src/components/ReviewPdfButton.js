import React,{useState} from 'react';
import * as api from '../services/api';

export default function ReviewPdfButton({review}) {
  const [busy,setBusy]=useState(false);const [error,setError]=useState('');
  return <span><button type="button" data-testid="review-pdf-btn" className="primary" style={{background:'#df1834',color:'#fff',border:0,borderRadius:8,padding:'10px 16px',minHeight:44,cursor:busy?'wait':'pointer'}} disabled={busy} title="Downloads the last saved review. Save any draft changes first." onClick={async()=>{
    setBusy(true);setError('');
    try {
      const response=await api.downloadReviewPdf(review.id);
      if(!(response.data instanceof Blob)||!response.data.type.includes('application/pdf'))throw new Error('The PDF could not be generated. Please retry.');
      const url=URL.createObjectURL(response.data);const link=document.createElement('a');
      link.href=url;link.download=`performance-review-${(review.employee_name||'employee').replace(/[^a-zA-Z0-9_-]+/g,'-')}.pdf`;
      document.body.appendChild(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
    } catch(err) {
      let message=err.response?.data?.detail;
      if(err.response?.data instanceof Blob){try{message=JSON.parse(await err.response.data.text()).detail;}catch{message=null;}}
      setError(typeof message==='string'?message:'Unable to download the PDF. Please retry. Your saved review is unchanged.');
    } finally {setBusy(false);}
  }}>{busy?'Preparing PDF...':'Download PDF'}</button>{error&&<span role="alert">{error}</span>}</span>;
}
