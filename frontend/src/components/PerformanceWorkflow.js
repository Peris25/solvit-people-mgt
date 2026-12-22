import ActionButton from './ActionButton';
import { MAX_REVIEW_KPIS } from './performanceLimits';
import React, { useState } from 'react';
import * as api from '../services/api';
import PerformanceV3Review from './PerformanceV3Review';
import ProbationReview from './ProbationReview';

const localMeetingTime = value => { const date = new Date(value); return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16); };

const field = { display: 'grid', gap: 5, marginBottom: 12 };
const button = { minHeight: 44, padding: '8px 14px', cursor: 'pointer' };

export function CycleConfiguration({ cycles, onUpdated, expanded = false }) {
  const [values, setValues] = useState({ cycle_type: 'Year_End', cycle_year: new Date().getFullYear(), starts_on: '', self_due_on: '', manager_due_on: '', policy: 'handbook_frd', approval_reference: '' });
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [launchId, setLaunchId] = useState('');
  const [distribution, setDistribution] = useState(null);
  const change = (key, value) => setValues(previous => ({ ...previous, [key]: value }));
  return <details open={expanded} style={{ background: '#fff', padding: 20, marginBottom: 20 }}><summary>Configure review cycle (HR)</summary>
    <p>Optional team setup: configure a shared cycle to distribute reviews to the team. For one employee, use the Create Review popup above.</p>
    <p role="note">Policy conflict: Handbook/FRD specify 50/30/20 with Client Feedback; the Developer Brief specifies 60/25/15 with Alignment. Record HR approval before using either for a new cycle. Historical scores stay unchanged.</p>
    {error && <p role="alert">{error}</p>}
    <form onSubmit={async e => { e.preventDefault(); setBusy(true); setError(''); try { const response = await api.configureReviewCycle(values); if (!response?.data?.id) throw new Error(); await onUpdated(); } catch (err) { setError(typeof err.response?.data?.detail === 'string' ? err.response.data.detail : 'Unable to configure the cycle.'); } finally { setBusy(false); } }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 12 }}>
        <label style={field}>Cycle<select value={values.cycle_type} onChange={e => change('cycle_type', e.target.value)}><option value="Mid_Year">Mid-year</option><option value="Year_End">Year-end</option></select></label>
        <label style={field}>Year<input required type="number" min="2000" max="2100" value={values.cycle_year} onChange={e => change('cycle_year', Number(e.target.value))} /></label>
        {[['starts_on', 'Cycle start'], ['self_due_on', 'Self-assessment deadline'], ['manager_due_on', 'Manager deadline']].map(([key, label]) => <label key={key} style={field}>{label}<input required type="date" value={values[key]} onChange={e => change(key, e.target.value)} /></label>)}
      </div>
      <p>Each cycle lasts four weeks. HR review is due on its final day.</p>
      <label style={field}>Approved policy<select value={values.policy} onChange={e => change('policy', e.target.value)}><option value="handbook_frd">Handbook / FRD: 50 / 30 / 20</option><option value="developer_brief">Developer Brief: 60 / 25 / 15</option></select></label>
      <label style={field}>HR approval reference<input required maxLength={300} value={values.approval_reference} onChange={e => change('approval_reference', e.target.value)} /></label>
      <label style={field}><span><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)} /> HR has approved this policy and the meaning of Section C for this cycle.</span></label>
      <ActionButton style={button} disabled={busy || !confirmed} disabledReason={!confirmed ? 'Confirm the scoring policy above before configuring the cycle.' : ''}>Configure cycle</ActionButton>
    </form>
    <ul>{cycles.map(cycle => <li key={cycle.id} style={{ margin: '16px 0' }}>{cycle.cycle_type?.replaceAll('_', ' ')} {cycle.cycle_year}: {cycle.starts_on} to {cycle.ends_on}
      <button type="button" style={button} disabled={busy} onClick={() => setLaunchId(cycle.id)}>Send reviews to employees</button>
      {launchId === cycle.id && <div><p>Send to eligible FTEs with valid managers. Existing reviews remain unchanged. Employees with missing links or restricted reviews will be listed for HR follow-up.</p>
        <button type="button" style={button} disabled={busy} onClick={async () => { setBusy(true); setError(''); try { const response = await api.launchReviewCycle(cycle.id); if (!response.data) throw new Error(); setDistribution(response.data); setLaunchId(''); await onUpdated(); } catch { setError('Review distribution could not finish. Retry safely; existing reviews will not be duplicated.'); } finally { setBusy(false); } }}>Confirm send reviews</button>
        <button type="button" style={button} onClick={() => setLaunchId('')}>Cancel sending</button></div>}
    </li>)}</ul>
    {distribution && <div role="status"><p>{distribution.created.length} reviews sent · {distribution.existing.length} already assigned · {distribution.needs_review.length} need HR attention</p><ul>{distribution.needs_review.map((row, index) => <li key={row.employee_id + index}>{row.name}: {row.reason}</li>)}</ul></div>}
  </details>;
}

export default function PerformanceWorkflow({ review, onUpdated }) {
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [goal, setGoal] = useState({ objective: '', metric: '', target: '', due_on: '' });
  const [self, setSelf] = useState({ summary: review.self_assessment?.summary || '', achievements: review.self_assessment?.achievements || '', support_needed: review.self_assessment?.support_needed || '' });
  const [managerSummary, setManagerSummary] = useState('');
  const probation = review.cycle_type === 'Probation';
  const [probationValues, setProbationValues] = useState({ delivery_rating:'', values_rating:'', specific_examples:'', areas_for_improvement:'', recommendation:'' });
  const [scores, setScores] = useState({});
  const [hr, setHr] = useState({ section_b_score: '', section_c_score: '', evidence_reference: '', summary: '' });
  const [legacyReference, setLegacyReference] = useState('');
  const [progress, setProgress] = useState({});
  const [evidence, setEvidence] = useState({});
  const [meeting, setMeeting] = useState({ scheduled_at: review.review_meeting?.scheduled_at ? localMeetingTime(review.review_meeting.scheduled_at) : review.meeting_proposal?.scheduled_at ? localMeetingTime(review.meeting_proposal.scheduled_at) : '', location: review.review_meeting?.location || '' });
  const [dateOptions, setDateOptions] = useState(null);
  const goals = review.section_a_kpis || [];
  const perform = async action => { setBusy(true); setError(''); try { await action(); await onUpdated(); } catch (err) { setError(typeof err.response?.data?.detail === 'string' ? err.response.data.detail : 'The assessment could not be saved.'); } finally { setBusy(false); } };
  if (review.workflow_version === 3) return <PerformanceV3Review review={review} onUpdated={onUpdated} />;
  if (review.manager_led_probation) return <ProbationReview key={review.id} review={review} onUpdated={onUpdated} />;
  if (review.workflow_version !== 1) return <section><p>Historical review. Existing scores are preserved; updates require an approved reconciliation process.</p>
    {error && <p role="alert">{error}</p>}
    {review.can_hr_review && ['Completed', 'Imported'].includes(review.status) && !review.scores_released && <form onSubmit={e => { e.preventDefault(); perform(() => api.submitReviewAssessment(review.id, 'legacy-release', { approval_reference: legacyReference })); }}>
      <label style={field}>Historical publication approval reference<input required value={legacyReference} onChange={e => setLegacyReference(e.target.value)} /></label>
      <button style={button} disabled={busy}>Release original historical scores</button></form>}
  </section>;
  return <section style={{ borderTop: '2px solid #FF353F', paddingTop: 16 }}>
    <h3>Review workflow</h3>
    <p>Self-assessment: {review.self_due_on || 'Awaiting HR'} · Manager: {review.manager_due_on || 'Awaiting HR'} · HR: {review.review_due_on || 'Awaiting HR'}</p>
    {!review.scores_released && <p>{probation ? 'Review outcome remains private until HR releases it.' : 'Final scores remain private until HR releases this review.'}</p>}
    {error && <p role="alert">{error}</p>}
    {!probation && <><h4>Agreed goals / KPIs / OKRs</h4>
    {goals.length === 0 && <p>No goals assigned. Your manager must agree measurable targets with you.</p>}
    {goals.map(item => <article key={item.id} style={{ border: '1px solid #ddd', padding: 12, marginBottom: 12 }}>
      <strong>{item.objective}</strong><p>{item.metric}: {item.target}</p><p>Due {item.due_on} · {item.progress}% · {item.status}</p>
      {review.can_update_goal_progress && item.status !== 'Completed' && <div>
        <label style={field}>Progress (%)<input type="number" min="0" max="100" value={progress[item.id] ?? item.progress} onChange={e => setProgress(previous => ({ ...previous, [item.id]: Number(e.target.value) }))} /></label>
        <label style={field}>Progress evidence<input value={evidence[item.id] || ''} onChange={e => setEvidence(previous => ({ ...previous, [item.id]: e.target.value }))} /></label>
        <button style={button} disabled={busy} onClick={() => perform(() => api.updateReviewGoals(review.id, { action: 'progress', goal_id: item.id, progress: progress[item.id] ?? item.progress, evidence: evidence[item.id] }))}>Save progress</button>
      </div>}
      {(review.can_manage || review.can_hr_review) && item.status === 'Pending_Review' && <button style={button} disabled={busy} onClick={() => perform(() => api.updateReviewGoals(review.id, { action: 'review', goal_id: item.id }))}>Verify goal completion</button>}
    </article>)}
    {(review.can_manage || review.can_hr_review) && ['Draft', 'Self_Draft'].includes(review.status) && !review.goals_acknowledged_at && <form onSubmit={e => { e.preventDefault(); perform(async () => { await api.updateReviewGoals(review.id, { action: 'assign', ...goal }); setGoal({ objective: '', metric: '', target: '', due_on: '' }); }); }}>
      <h4>Assign an agreed goal</h4>{[['objective','Objective'],['metric','Measurement'],['target','Target'],['due_on','Due date']].map(([key, label]) => <label key={key} style={field}>{label}<input required type={key === 'due_on' ? 'date' : 'text'} value={goal[key]} onChange={e => setGoal(previous => ({ ...previous, [key]: e.target.value }))} /></label>)}
      <ActionButton style={button} disabled={busy || goals.length >= MAX_REVIEW_KPIS} disabledReason={goals.length>=MAX_REVIEW_KPIS ? `This review already has the maximum of ${MAX_REVIEW_KPIS} KPIs.` : ''}>Assign goal</ActionButton>
    </form>}
    {review.goals_acknowledged_at && <p>Goals acknowledged: {review.goals_acknowledged_at.slice(0, 10)}</p>}
    {review.can_self_assess && !review.goals_acknowledged_at && goals.length >= 3 && <button style={button} disabled={busy} onClick={() => perform(() => api.updateReviewGoals(review.id, { action: 'acknowledge' }))}>Acknowledge agreed goals</button>}
    </>}
    {review.self_assessment && <div><h4>Employee self-assessment</h4><p>{review.self_assessment.summary}</p><p>{review.self_assessment.achievements}</p><p>{review.self_assessment.support_needed}</p></div>}
    {review.can_self_assess && <form onSubmit={e => { e.preventDefault(); perform(() => api.submitReviewAssessment(review.id, 'self', { ...self, submit: true })); }}>
      <h4>My self-assessment</h4>{[['summary','Summary'],['achievements','Achievements'],['support_needed','Support needed']].map(([key, label]) => <label key={key} style={field}>{label}<textarea required maxLength={4000} value={self[key]} onChange={e => setSelf(previous => ({ ...previous, [key]: e.target.value }))} /></label>)}
      <button style={button} type="button" disabled={busy} onClick={() => perform(() => api.submitReviewAssessment(review.id, 'self', { ...self, submit: false }))}>Save self-assessment draft</button>
      <ActionButton style={button} disabled={busy || (!probation && (goals.length < 3 || !review.goals_acknowledged_at))} disabledReason={!probation&&goals.length<3 ? 'Ask HR or your manager to assign at least three KPIs first.' : !probation&&!review.goals_acknowledged_at ? 'Acknowledge your assigned KPIs above before submitting.' : ''}>Submit self-assessment</ActionButton>
    </form>}
    {!probation && review.can_manage && review.status === 'Self_Submitted' && <form onSubmit={e => { e.preventDefault(); perform(() => api.submitReviewAssessment(review.id, 'manager', { summary: managerSummary, kpi_scores: goals.map(item => ({ goal_id: item.id, score: Number(scores[item.id]?.score), evidence: scores[item.id]?.evidence })) })); }}>
      <h4>Manager assessment</h4><label style={field}>Assessment summary<textarea required value={managerSummary} onChange={e => setManagerSummary(e.target.value)} /></label>
      {goals.map(item => <div key={item.id}><strong>{item.objective}</strong><label style={field}>Score (1–3)<input required type="number" min="1" max="3" step="0.1" value={scores[item.id]?.score || ''} onChange={e => setScores(previous => ({ ...previous, [item.id]: { ...previous[item.id], score: e.target.value } }))} /></label><label style={field}>Evidence<textarea required value={scores[item.id]?.evidence || ''} onChange={e => setScores(previous => ({ ...previous, [item.id]: { ...previous[item.id], evidence: e.target.value } }))} /></label></div>)}
      <button style={button} disabled={busy}>Approve and send to HR</button>
    </form>}
    {probation && review.can_manage && review.status === 'Self_Submitted' && <form onSubmit={e=>{e.preventDefault();perform(()=>api.submitReviewAssessment(review.id,'manager',{summary:managerSummary,...probationValues}));}}>
      <h4>Probation manager assessment - Month {review.review_month}</h4>
      <label style={field}>Assessment summary<textarea required value={managerSummary} onChange={e=>setManagerSummary(e.target.value)} /></label>
      {[['delivery_rating','Delivery against role expectations',['Exceeds','Meets','Approaching','Below']],['values_rating','Values alignment',['Strong','Adequate','Concerns']],['recommendation','Manager recommendation',review.review_month===3?['Confirm','Extend by 1 month','Fail']:['Continue probation']]].map(([key,title,options])=><label key={key} style={field}>{title}<select required aria-label={title} value={probationValues[key]} onChange={e=>setProbationValues(v=>({...v,[key]:e.target.value}))}><option value="">Select</option>{options.map(o=><option key={o}>{o}</option>)}</select></label>)}
      {[['specific_examples','Specific examples'],['areas_for_improvement','Areas for improvement / support (enter None if none)']].map(([key,title])=><label style={field} key={key}>{title}<textarea required value={probationValues[key]} onChange={e=>setProbationValues(v=>({...v,[key]:e.target.value}))} /></label>)}
      <button style={button} disabled={busy}>Approve and send to HR</button>
    </form>}
    {review.manager_assessment && <div><h4>Manager assessment</h4><p>{review.manager_assessment.summary}</p>{probation&&<><p>{review.manager_assessment.delivery_rating} / {review.manager_assessment.values_rating}</p><p>{review.manager_assessment.specific_examples}</p><p>{review.manager_assessment.areas_for_improvement}</p><p>Recommendation: {review.manager_assessment.recommendation}</p></>}</div>}
    {review.meeting_proposal && !review.review_meeting && <aside role="status"><h4>Awaiting HR confirmation</h4><p>Manager-proposed date: {new Date(review.meeting_proposal.scheduled_at).toLocaleString()}</p></aside>}
    {review.review_meeting && <aside><h4>Review meeting</h4><p>{new Date(review.review_meeting.scheduled_at).toLocaleString()} · {review.review_meeting.location}</p></aside>}
    {((review.can_hr_review && ['Manager_Submitted', 'HR_Reviewed'].includes(review.status)) || (review.can_manage && review.status === 'Manager_Submitted' && !review.review_meeting)) && <form onSubmit={e => { e.preventDefault(); perform(async () => { const payload = { scheduled_at: new Date(meeting.scheduled_at).toISOString() }; const response = review.can_hr_review ? await api.scheduleReviewMeeting(review.id, { ...payload, location: meeting.location }) : await api.proposeReviewMeeting(review.id, payload); if (!response?.data?.id) throw new Error('The meeting could not be saved.'); }); }}>
      <h4>{review.can_hr_review ? (review.review_meeting ? 'Reschedule review meeting' : 'Confirm review meeting') : 'Propose review meeting'}</h4>
      <p>{review.can_hr_review ? 'Arrange the meeting manually, then click Meeting set to notify the employee and line manager.' : 'Choose a proposed date and time. HR and the employee will be notified; HR confirms the final meeting.'}</p>
      <button type="button" style={button} disabled={busy} onClick={async () => { setBusy(true); setError(''); try { const response = await api.getReviewMeetingOptions(review.id); if (!Array.isArray(response?.data?.dates)) throw new Error('Date options are unavailable.'); setDateOptions(response.data); } catch { setError('Suggested dates could not be loaded. Enter a date manually.'); } finally { setBusy(false); } }}>Show suggested meeting dates</button>
      {dateOptions && <div><p>{dateOptions.notice}</p><div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>{dateOptions.dates.map(day => <button type="button" style={button} key={day} onClick={() => setMeeting(v => ({ ...v, scheduled_at: day + 'T' + (v.scheduled_at.split('T')[1] || '') }))}>{day}</button>)}</div>{dateOptions.dates.length === 0 && <p>No suggested dates found. Confirm availability manually.</p>}</div>}
      <p>Proposed dates await HR confirmation. Confirmed meetings appear in the portal calendar.</p>
      <label style={field}>Meeting date<input required type="date" aria-label="Review meeting date" value={meeting.scheduled_at.split('T')[0]} onChange={e => setMeeting(v => ({ ...v, scheduled_at: e.target.value + 'T' + (v.scheduled_at.split('T')[1] || '') }))} /></label>
      <label style={field}>Meeting time (your local time)<input required type="time" aria-label="Review meeting time" value={meeting.scheduled_at.split('T')[1] || ''} onChange={e => setMeeting(v => ({ ...v, scheduled_at: (v.scheduled_at.split('T')[0] || '') + 'T' + e.target.value }))} /></label>
      {review.can_hr_review && <label style={field}>Location or meeting link<input required maxLength={500} aria-label="Review meeting location" value={meeting.location} onChange={e => setMeeting(v => ({ ...v, location: e.target.value }))} /></label>}
      <button style={button} disabled={busy}>{review.can_hr_review ? 'Meeting set' : 'Propose review meeting'}</button>
    </form>}
    {review.can_hr_review && review.status === 'Self_Submitted' && ['failed', 'skipped'].includes(review.manager_email_status) && <p role="note">The review is submitted, but the manager email was not sent. Check Email Delivery configuration/logs; the manager’s in-app notification remains available.</p>}
    {!probation && review.can_hr_review && review.status === 'Manager_Submitted' && <form onSubmit={e => { e.preventDefault(); perform(() => api.submitReviewAssessment(review.id, 'hr', { ...hr, section_b_score: Number(hr.section_b_score), section_c_score: Number(hr.section_c_score) })); }}>
      <h4>HR review</h4><p>Approved policy: {review.scoring_policy?.weights?.join(' / ')} · Section C: {review.scoring_policy?.section_c}. Use verified normalized evidence; do not infer missing feedback.</p>
      {[['section_b_score','Section B score'],['section_c_score','Section C score']].map(([key, label]) => <label key={key} style={field}>{label}<input required type="number" min="1" max="3" step="0.1" value={hr[key]} onChange={e => setHr(previous => ({ ...previous, [key]: e.target.value }))} /></label>)}
      {[['evidence_reference','Verified score-source reference'],['summary','Internal HR summary']].map(([key, label]) => <label key={key} style={field}>{label}<textarea required value={hr[key]} onChange={e => setHr(previous => ({ ...previous, [key]: e.target.value }))} /></label>)}
      <button style={button} disabled={busy}>Approve HR review</button>
    </form>}
    {probation && review.can_hr_review && review.status==='Manager_Submitted' && <form onSubmit={e=>{e.preventDefault();perform(()=>api.submitReviewAssessment(review.id,'hr',{summary:hr.summary}));}}><h4>HR probation review</h4><p>Review the manager recommendation. Employment status remains unchanged.</p><label style={field}>HR summary<textarea required value={hr.summary} onChange={e=>setHr(v=>({...v,summary:e.target.value}))} /></label><button style={button} disabled={busy}>Approve HR review</button></form>}
    {review.can_hr_review && review.status === 'HR_Reviewed' && <button style={button} disabled={busy} onClick={() => perform(() => api.submitReviewAssessment(review.id, 'release', {}))}>{probation?'Release probation outcome to employee':'Release scores to employee'}</button>}
    {review.can_view_internal_performance&&review.hr_summary&&!/^results ready to be released[.!]?$/i.test(review.hr_summary.trim())&&<p>{review.hr_summary}</p>}
  </section>;
}
