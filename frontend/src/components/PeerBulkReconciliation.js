import React,{useState} from 'react';
import * as api from '../services/api';
export default function PeerBulkReconciliation({cycleId,onUpdated}){
 const [reason,setReason]=useState(''),[confirmed,setConfirmed]=useState(false),[batch,setBatch]=useState(null),[approve,setApprove]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(''),[result,setResult]=useState(null);
 const act=async action=>{setBusy(true);setError('');try{const r=await api.performanceV3Action('cycles',cycleId,action,action==='peer-bulk-prepare'?{reason,confirmed}:{batch_id:batch.id,notes:reason,confirmed:approve});if(action==='peer-bulk-prepare'){setBatch(r.data);setApprove(false);setResult(null);}else setResult(r.data);await onUpdated();}catch(e){setError(e.response?.data?.detail||'Action was not confirmed. Refresh progress before retrying.');}finally{setBusy(false);}};
 const entries=result?.entries||batch?.entries||[];
 return <section id="peer-bulk-results" className="pv-card" style={{scrollMarginTop:24}} aria-label="Finalize replacement 360 for all employees"><h3>Finalize 360 for all employees</h3><p>Use submitted feedback now. Missing responses are excluded; at least three valid responses and a completed manager assessment are required per employee.</p><p>Closing collection stops further submissions, including outstanding reviews. Existing answers and drafts remain preserved. Previewing freezes feedback but does not change scores.</p>
 <label>Reason / reconciliation note<textarea rows={3} value={reason} disabled={busy} onChange={e=>setReason(e.target.value)}/></label>
 <label><input type="checkbox" checked={confirmed} disabled={busy} onChange={e=>setConfirmed(e.target.checked)}/>Close collection now and preview every employee using submitted responses.</label>
 <button type="button" disabled={busy||!confirmed||reason.trim().length<10} onClick={()=>act('peer-bulk-prepare')}>{busy?'Processing...':'Close collection and preview all results'}</button>
 {error&&<p role="alert">{error}</p>}
 {batch&&<><h4>Bulk results preview</h4><p>{entries.filter(e=>e.status==='Ready'&&!e.unresolved_dispute).length} ready. Blocked employees retain their existing results.</p><div className="pv-manager-table-wrap"><table className="pv-manager-table"><thead><tr><th>Employee</th><th>Responses</th><th>Previous score</th><th>Proposed score</th><th>Status</th></tr></thead><tbody>{entries.map(e=><tr key={e.review_id}><td>{e.employee_name||'Existing review'}</td><td>{e.response_count??'-'}</td><td>{e.previous_score??'-'}</td><td>{e.proposed_score??'-'}</td><td>{e.unresolved_dispute?'Resolve dispute':e.status}{e.reason&&<p>{e.reason}</p>}</td></tr>)}</tbody></table></div>
 <p>Approval uses the existing scoring policy. Previously released reviews publish a revised version and request fresh acknowledgement; unreleased reviews continue to the meeting and normal release.</p>
 <label><input type="checkbox" checked={approve} disabled={busy} onChange={e=>setApprove(e.target.checked)}/>I checked the preview and approve all ready results. Blocked employees will be skipped.</label>
 <button type="button" className="primary" disabled={busy||!approve||reason.trim().length<10||!batch.entries.some(e=>e.status==='Ready'&&!e.unresolved_dispute)} onClick={()=>act('peer-bulk-approve')}>Approve all ready results</button>
 {result&&<p role="status">{entries.filter(e=>['Approved','Published'].includes(e.status)).length} results approved. Check any blocked rows. Retrying does not duplicate approved versions.</p>}</>}
 </section>;
}
