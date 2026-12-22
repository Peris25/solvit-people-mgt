import React,{useState} from 'react';
import * as api from '../services/api';

const bytesOf=blob=>typeof blob.arrayBuffer==='function'?blob.arrayBuffer():new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(new Error('Could not read the downloaded PDF.'));reader.readAsArrayBuffer(blob);});

export default function ReviewPdfButton({review}) {
  const [busy,setBusy]=useState(false);const [error,setError]=useState('');
  return <span><button type="button" data-testid="review-pdf-btn" className="primary" style={{background:'#df1834',color:'#fff',border:0,borderRadius:8,padding:'10px 16px',minHeight:44,cursor:busy?'wait':'pointer'}} disabled={busy} title="Downloads the last saved review. Save any draft changes first." onClick={async()=>{
    setBusy(true);setError('');
    try {
      const response=await (review.company_readonly?api.downloadCompanyReviewPdf(review.id):api.downloadReviewPdf(review.id));
      if(!(response.data instanceof Blob)||!response.data.type.includes('application/pdf'))throw new Error('The PDF could not be generated. Please retry.');
      const bytes=new Uint8Array(await bytesOf(response.data));
      const signature=String.fromCharCode(...bytes.slice(0,5));
      const end=String.fromCharCode(...bytes.slice(-128));
      if(bytes.length<512||signature!=='%PDF-'||!end.includes('%%EOF'))throw new Error('The downloaded PDF is empty or incomplete. Please retry.');
      const url=URL.createObjectURL(response.data);const link=document.createElement('a');
      link.href=url;link.download=`performance-review-${(review.employee_name||'employee').replace(/[^a-zA-Z0-9_-]+/g,'-')}.pdf`;
      document.body.appendChild(link);link.click();link.remove();const cleanup=setTimeout(()=>URL.revokeObjectURL(url),60000);cleanup?.unref?.();
    } catch(err) {
      let message=err.response?.data?.detail;
      if(err.response?.data instanceof Blob){try{message=JSON.parse(await err.response.data.text()).detail;}catch{message=null;}}
      setError(typeof message==='string'?message:err.message?.includes('empty or incomplete')?err.message:'Unable to download the PDF. Please retry. Your saved review is unchanged.');
    } finally {setBusy(false);}
  }}>{busy?'Preparing PDF...':'Download PDF'}</button>{error&&<span role="alert">{error}</span>}</span>;
}
