import React,{useState} from 'react';
import PeerReconciliation from './PeerReconciliation';
import * as api from '../services/api';
import {errorText} from './PerformanceV3Panel';

export default function PeerRoundPreview({cycles}) {
  const [cycle,setCycle]=useState('');
  const [start,setStart]=useState(''); const [due,setDue]=useState(''); const [cap,setCap]=useState('');
  const [reason,setReason]=useState(''); const [confirmed,setConfirmed]=useState(false);
  const [taskId,setTaskId]=useState(''); const [correctionReason,setCorrectionReason]=useState(''); const [correctionDue,setCorrectionDue]=useState(''); const [message,setMessage]=useState('');
  const [plan,setPlan]=useState(null); const [busy,setBusy]=useState(false); const [error,setError]=useState('');
  const refresh=async()=>{const response=await api.getPeerRoundPreview(cycle);setPlan(response.data);setConfirmed(false);setMessage('');};
  return <section className="pv-card" aria-label="Replacement 360 preview"><h2>Replacement 360 review: assignment preview</h2>
    <p>Preview automatic assignments for a separate peer-review round. Existing assignments, drafts, submitted responses and results stay unchanged. Previewing does not reopen reviews or notify staff. Activation is a separate HR action below.</p>
    <form onSubmit={async event=>{event.preventDefault();setBusy(true);setError('');try{const response=await api.previewPeerRound(cycle,{starts_on:start,due_on:due,cap:cap===''?null:Number(cap)});setPlan(response.data);setConfirmed(false);setMessage('');}catch(err){setError(errorText(err));}finally{setBusy(false);}}}>
      <div className="pv-grid"><label>Review cycle<select required disabled={busy} value={cycle} onChange={async e=>{const id=e.target.value;setCycle(id);setPlan(null);setConfirmed(false);setTaskId('');setError('');setStart('');setDue('');setCap('');if(!id)return;setBusy(true);try{const response=await api.getPeerRoundPreview(id);const saved=response?.data;if(saved){setPlan(saved);setStart(saved.starts_on);setDue(saved.due_on);setCap(saved.requested_cap??'');}}catch(err){setError(errorText(err));}finally{setBusy(false);}}}><option value="">Choose cycle</option>{cycles.filter(c=>c.workflow_version===3&&!['Archived','Cancelled'].includes(c.status)).map(c=><option key={c.id} value={c.id}>{c.cycle_type.replaceAll('_',' ')} {c.cycle_year}</option>)}</select></label>
      <label>Proposed peer-review start<input required disabled={busy||!!plan?.active_round} type="date" value={start} onChange={e=>{setStart(e.target.value);setPlan(null);setConfirmed(false);setTaskId('');}}/></label>
      <label>Proposed peer-review deadline<input required disabled={busy||!!plan?.active_round} type="date" min={start||undefined} value={due} onChange={e=>{setDue(e.target.value);setPlan(null);setConfirmed(false);setTaskId('');}}/></label>
      <label>Cross-functional cap (optional)<input disabled={busy||!!plan?.active_round} type="number" min="1" max="10000" step="1" value={cap} placeholder="Calculate automatically" onChange={e=>{setCap(e.target.value);setPlan(null);setConfirmed(false);setTaskId('');}}/></label></div>
      <p>The cap applies to cross-functional picks. Mandatory reporting-line reviews are always included. The preview reports any cap relaxation or assignment shortfall.</p>
      <button className="primary" disabled={busy||!!plan?.active_round}>{busy?'Preparing preview...':'Preview balanced assignments'}</button>{plan?.active_round&&<p>Full regeneration is locked. The approved assignment list is shown below.</p>}
    </form>
    {error&&<p role="alert">{error}</p>}
    {plan&&<div><h3>{plan.active_round?`Replacement 360 round: ${plan.active_round.status||'Active'}`:'Preview only - not activated'}</h3><p>Original assignments, answers and results remain preserved. Replacement responses are collected separately and require HR reconciliation before updated results can be released.</p>
      <p>Planned reviews received: minimum {plan.summary.minimum_received}, maximum {plan.summary.maximum_received}, average {plan.summary.average_received}. Cross-functional share: {plan.summary.cross_functional_percent}%.</p>
      <p>Cap: proposed {plan.summary.proposed_cap}, effective {plan.summary.effective_cap}. Unfilled assignment slots: {plan.summary.shortfalls}. Employees below three planned incoming reviews: {plan.summary.below_three.length}.</p>
      <p>These counts describe assignments, not submitted responses. At least three submitted responses will still be required for results.</p>
      <p>Preserved current records: {plan.preserved.assignments} assignments, {plan.preserved.submitted_assignments} submitted tasks, {plan.preserved.draft_assignments} drafts and {plan.preserved.responses} responses.</p>
      {!!plan.issues.length&&<div role="alert"><h4>Reporting data to correct before activation</h4>{plan.issues.map((issue,i)=><p key={i}>{issue.employee_name?`${issue.employee_name}: `:''}{issue.message}</p>)}</div>}
      {!!plan.warnings.length&&<details><summary>Eligibility exceptions ({plan.warnings.length})</summary>{plan.warnings.map((warning,i)=><p key={i}>{warning.employee_name}: {warning.message}</p>)}</details>}
      <div className="pv-manager-table-wrap"><table className="pv-manager-table"><thead><tr>{['Employee','Reporting-line assignments','Total assigned','Incoming assignments','Shortfall','Assigned colleagues (HR only)'].map(title=><th key={title}>{title}</th>)}</tr></thead><tbody>{plan.employees.map(person=><tr key={person.employee_id}><th scope="row">{person.employee_name}</th><td>{person.reporting_line_count}</td><td>{person.assigned_count}</td><td>{person.eligible_reviewee?person.received_count:'Not eligible in this cycle'}</td><td>{person.shortfall}</td><td><details><summary>View assignment list</summary>{person.reviewees.map(subject=><p key={subject.employee_id}>{subject.employee_name} - {subject.relationship.replaceAll('_',' ')}</p>)}</details></td></tr>)}</tbody></table></div>
      {message&&<p role="status">{message}</p>}
      {!plan.active_round && plan.activation_available && <form onSubmit={async event=>{event.preventDefault();setBusy(true);setError('');try{const response=await api.performanceV3Action('cycles',cycle,'peer-round-activate',{preview_id:plan.id,reason,confirmed});if(response?.data?.status!=='Active')throw new Error('Activation not confirmed');await refresh();setMessage('Replacement round activated. Notifications are queued; email delivery follows the configured notification service.');}catch(err){setError(errorText(err));}finally{setBusy(false);}}}>
        <h3>Activate this saved preview</h3><p>This creates new 360 tasks and notifies staff now. Self-reviews, manager assessments and original peer submissions are preserved. Save open drafts before activation. Previous results remain historical until HR reconciles the replacement round.</p>
        <label>Reason for replacing this 360 round<textarea required minLength={10} disabled={busy} value={reason} onChange={e=>setReason(e.target.value)}/></label>
        <label><input type="checkbox" required disabled={busy} checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>I have checked the assignments, eligibility exceptions, coverage, cap changes and proposed dates.</label>
        <button className="primary" disabled={busy||!plan.can_activate}>Activate replacement round and notify staff</button>
        {!plan.can_activate&&<p>{plan.activation_blocked_reason}</p>}
      </form>}
      {plan.active_round&&<section aria-label="Replacement round progress"><h3>Replacement round progress</h3><p>{plan.active_round.submitted} of {plan.active_round.assignments} current tasks submitted. Collection ends: {plan.active_round.collection_ends_on}. Full regeneration is locked.</p><button type="button" disabled={busy} onClick={async()=>{setBusy(true);try{await refresh();}catch(err){setError(errorText(err));}finally{setBusy(false);}}}>Refresh replacement progress</button>
        <form onSubmit={async event=>{event.preventDefault();setBusy(true);setError('');try{const response=await api.performanceV3Action('cycles',cycle,'peer-round-return',{task_id:taskId,reason:correctionReason,due_on:correctionDue});if(response?.data?.status!=='Returned')throw new Error('Correction not confirmed');await refresh();setTaskId('');setCorrectionReason('');setMessage('A linked correction task has been created. The original submission is preserved.');}catch(err){setError(errorText(err));}finally{setBusy(false);}}}>
          <h3>Return a replacement submission for correction</h3><p>This creates a linked task for the same reviewer and colleague. The original response stays unchanged. Earlier answers are restored privately for the reviewer; HR does not see individual scores or comments here.</p>
          <label>Submitted replacement task<select required disabled={busy} value={taskId} onChange={e=>setTaskId(e.target.value)}><option value="">Choose a submitted task</option>{plan.active_round.tasks.filter(task=>task.status==='Submitted'&&task.can_return!==false).map(task=><option key={task.id} value={task.id}>{task.reviewer_name} reviews {task.employee_name} ({task.relationship.replaceAll('_',' ')})</option>)}</select></label>
          <label>Correction reason<textarea required minLength={10} disabled={busy} value={correctionReason} onChange={e=>setCorrectionReason(e.target.value)}/></label>
          <label>Correction deadline<input required type="date" disabled={busy} value={correctionDue} onChange={e=>setCorrectionDue(e.target.value)}/></label>
          <button disabled={busy||!taskId}>Return for correction and notify reviewer</button>
          {!plan.active_round.tasks.some(task=>task.status==='Submitted'&&task.can_return!==false)&&<p>No replacement submissions are available to return yet.</p>}
        </form>
        <PeerReconciliation key={plan.active_round.id} round={plan.active_round} onUpdated={async()=>{const response=await api.getPeerRoundPreview(cycle);setPlan(response.data);}}/>
      </section>}
      <p>Seed: {plan.seed}. Preview reference: {plan.id}. This preview does not contain individual feedback, scores or comments.</p>
    </div>}
  </section>;
}
