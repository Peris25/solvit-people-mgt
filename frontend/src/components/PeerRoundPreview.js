import React,{useState} from 'react';
import * as api from '../services/api';
import {errorText} from './PerformanceV3Panel';

export default function PeerRoundPreview({cycles}) {
  const [cycle,setCycle]=useState('');
  const [start,setStart]=useState(''); const [due,setDue]=useState(''); const [cap,setCap]=useState('');
  const [plan,setPlan]=useState(null); const [busy,setBusy]=useState(false); const [error,setError]=useState('');
  return <section className="pv-card" aria-label="Replacement 360 preview"><h2>Replacement 360 review: assignment preview</h2>
    <p>Preview automatic assignments for a separate peer-review round. Existing assignments, drafts, submitted responses and results stay unchanged. This step does not reopen reviews or notify staff.</p>
    <form onSubmit={async event=>{event.preventDefault();setBusy(true);setError('');try{const response=await api.previewPeerRound(cycle,{starts_on:start,due_on:due,cap:cap===''?null:Number(cap)});setPlan(response.data);}catch(err){setError(errorText(err));}finally{setBusy(false);}}}>
      <div className="pv-grid"><label>Review cycle<select required disabled={busy} value={cycle} onChange={async e=>{const id=e.target.value;setCycle(id);setPlan(null);setError('');setStart('');setDue('');setCap('');if(!id)return;setBusy(true);try{const response=await api.getPeerRoundPreview(id);const saved=response?.data;if(saved){setPlan(saved);setStart(saved.starts_on);setDue(saved.due_on);setCap(saved.requested_cap??'');}}catch(err){setError(errorText(err));}finally{setBusy(false);}}}><option value="">Choose cycle</option>{cycles.filter(c=>c.workflow_version===3&&!['Archived','Cancelled'].includes(c.status)).map(c=><option key={c.id} value={c.id}>{c.cycle_type.replaceAll('_',' ')} {c.cycle_year}</option>)}</select></label>
      <label>Proposed peer-review start<input required disabled={busy} type="date" value={start} onChange={e=>{setStart(e.target.value);setPlan(null);}}/></label>
      <label>Proposed peer-review deadline<input required disabled={busy} type="date" min={start||undefined} value={due} onChange={e=>{setDue(e.target.value);setPlan(null);}}/></label>
      <label>Cross-functional cap (optional)<input disabled={busy} type="number" min="1" max="10000" step="1" value={cap} placeholder="Calculate automatically" onChange={e=>{setCap(e.target.value);setPlan(null);}}/></label></div>
      <p>The cap applies to cross-functional picks. Mandatory reporting-line reviews are always included. The preview reports any cap relaxation or assignment shortfall.</p>
      <button className="primary" disabled={busy}>{busy?'Preparing preview...':'Preview balanced assignments'}</button>
    </form>
    {error&&<p role="alert">{error}</p>}
    {plan&&<div><h3>Preview only - not activated</h3><p>This is a planning preview. No replacement round is active. Existing reviews remain unchanged.</p>
      <p>Planned reviews received: minimum {plan.summary.minimum_received}, maximum {plan.summary.maximum_received}, average {plan.summary.average_received}. Cross-functional share: {plan.summary.cross_functional_percent}%.</p>
      <p>Cap: proposed {plan.summary.proposed_cap}, effective {plan.summary.effective_cap}. Unfilled assignment slots: {plan.summary.shortfalls}. Employees below three planned incoming reviews: {plan.summary.below_three.length}.</p>
      <p>These counts describe assignments, not submitted responses. At least three submitted responses will still be required for results.</p>
      <p>Preserved current records: {plan.preserved.assignments} assignments, {plan.preserved.submitted_assignments} submitted tasks, {plan.preserved.draft_assignments} drafts and {plan.preserved.responses} responses.</p>
      {!!plan.issues.length&&<div role="alert"><h4>Reporting data to correct before activation</h4>{plan.issues.map((issue,i)=><p key={i}>{issue.employee_name?`${issue.employee_name}: `:''}{issue.message}</p>)}</div>}
      {!!plan.warnings.length&&<details><summary>Eligibility exceptions ({plan.warnings.length})</summary>{plan.warnings.map((warning,i)=><p key={i}>{warning.employee_name}: {warning.message}</p>)}</details>}
      <div className="pv-manager-table-wrap"><table className="pv-manager-table"><thead><tr>{['Employee','Reporting-line assignments','Total assigned','Incoming assignments','Shortfall','Assigned colleagues (HR only)'].map(title=><th key={title}>{title}</th>)}</tr></thead><tbody>{plan.employees.map(person=><tr key={person.employee_id}><th scope="row">{person.employee_name}</th><td>{person.reporting_line_count}</td><td>{person.assigned_count}</td><td>{person.eligible_reviewee?person.received_count:'Not eligible in this cycle'}</td><td>{person.shortfall}</td><td><details><summary>View assignment list</summary>{person.reviewees.map(subject=><p key={subject.employee_id}>{subject.employee_name} - {subject.relationship.replaceAll('_',' ')}</p>)}</details></td></tr>)}</tbody></table></div>
      <p>Seed: {plan.seed}. Preview reference: {plan.id}. This preview does not contain individual feedback, scores or comments.</p>
    </div>}
  </section>;
}
