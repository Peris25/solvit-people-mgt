import PeerBulkReconciliation from './PeerBulkReconciliation';
import React,{useState} from 'react';
import * as api from '../services/api';
import {errorText} from './PerformanceV3Panel';

const metrics=[['section_a_score','Section A: KPIs'],['section_b_score','Section B: Values'],['section_c_score','Section C: Company feedback'],['overall_score','Overall score'],['rating','Rating'],['nine_box_placement','9-box placement']];
const display=value=>value==null?'Not available':String(value).replaceAll('_',' ');

export default function PeerReconciliation({round,onUpdated}) {
  const [selected,setSelected]=useState('');const [candidate,setCandidate]=useState(null);
  const [notes,setNotes]=useState('');const [confirmed,setConfirmed]=useState(false);
  const [busy,setBusy]=useState(false);const [error,setError]=useState('');const [message,setMessage]=useState('');
  const row=round.reviews?.find(r=>r.review_id===selected);
  return <section aria-label="Reconcile replacement 360 results"><PeerBulkReconciliation cycleId={round.cycle_id} onUpdated={onUpdated}/><h3>Reconcile replacement 360 results</h3>
    <p>Prepare one employee at a time after collection closes. Preparation freezes their replacement responses for review. Scores stay unchanged and no notifications are sent until approval.</p>
    <label>Employee<select disabled={busy} value={selected} onChange={e=>{setSelected(e.target.value);setCandidate(null);setConfirmed(false);setNotes('');setError('');setMessage('');}}><option value="">Choose employee</option>{(round.reviews||[]).map(r=><option key={r.review_id} value={r.review_id}>{r.employee_name}{!r.pending?' - reconciled':''}</option>)}</select></label>
    {row&&!row.can_prepare&&<p>{row.blocked_reason}</p>}
    <button type="button" disabled={busy||!row?.can_prepare} onClick={async()=>{setBusy(true);setError('');setCandidate(null);setConfirmed(false);try{const response=await api.previewPeerResult(selected,{expected_version:row.version});setCandidate(response.data);}catch(err){setError(errorText(err));}finally{setBusy(false);}}}>Prepare revised results preview</button>
    {error&&<p role="alert">{error}</p>}{message&&<p role="status">{message}</p>}
    {candidate&&<form onSubmit={async event=>{event.preventDefault();setBusy(true);setError('');try{const response=await api.performanceV3Action('reviews',selected,'peer-reconcile-approve',{candidate_id:candidate.id,confirmed,notes});if(!['Approved','Published'].includes(response?.data?.status))throw new Error('Approval was not confirmed. Refresh before retrying.');setCandidate(null);setConfirmed(false);setMessage(response.data.status==='Published'?'Revised results released. The employee will receive a new acknowledgement request.':'Revised assessment approved. Continue with the review meeting and normal HR release.');await onUpdated();}catch(err){setError(errorText(err));}finally{setBusy(false);}}}>
      <h4>{candidate.employee_name}: revised results preview</h4><p>{candidate.retained_previous_360?'Previous 360 result retained: no replacement feedback was submitted.':`Based on ${candidate.response_count} effective replacement submissions.`} Original responses remain preserved.</p>
      <div className="pv-manager-table-wrap"><table className="pv-manager-table"><thead><tr><th>Measure</th><th>Previous result</th><th>Proposed result</th></tr></thead><tbody>{metrics.map(([key,label])=><tr key={key}><th scope="row">{label}</th><td>{display(candidate.old_results[key])}</td><td>{display(candidate.new_results[key])}</td></tr>)}</tbody></table></div>
      {candidate.unresolved_dispute&&<p role="alert">Resolve the existing written dispute before approving these results.</p>}
      <p>{candidate.was_released?'Approval publishes a new result version and requests fresh employee acknowledgement. The previous result and acknowledgement remain in history. Existing follow-up records are preserved.':'Approval updates the HR assessment. The employee sees the results after the meeting and normal HR release.'}</p>
      <label>Reconciliation note (shared with the employee on release)<textarea required minLength={10} maxLength={4000} rows={4} disabled={busy} value={notes} onChange={e=>setNotes(e.target.value)}/></label>
      <label><input type="checkbox" required disabled={busy} checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>I have checked the revised results and approve this result version.</label>
      <button className="primary" disabled={busy||!confirmed||candidate.unresolved_dispute}>{busy?'Approving...':candidate.was_released?'Approve and release revised results':'Approve revised assessment'}</button>
    </form>}
  </section>;
}
