import ActionButton from './ActionButton';
import React, { useEffect, useRef, useState } from 'react';
import * as api from '../services/api';
import './PerformanceV3.css';

const blank = () => ({ scores: Array(5).fill(''), retain: '', relationship: 'Peer', strengthens_team: '', more_effective: '', late_reason:'' });
const VALUE_NAMES = ['Integrity', 'Hard Work & Ownership', 'Teamwork & Decency', 'Solution Orientation', 'Timeliness'];
export default function PeerReviewSelector({ initialTaskId = '', onSubmitted }) {
  const [tasks, setTasks] = useState(null); const [taskId, setTaskId] = useState(initialTaskId);
  const [questions, setQuestions] = useState([]); const [values, setValues] = useState(blank);
  const [automaticCycles,setAutomaticCycles]=useState([]);
  const [choices, setChoices] = useState([]); const [cycleId, setCycleId] = useState(''); const [colleagueId, setColleagueId] = useState('');
  const openedInitialTask = useRef('');
  const formRef=useRef(null);const statusRef=useRef(null);
  useEffect(()=>{if(initialTaskId){statusRef.current?.scrollIntoView?.({block:'center'});}},[initialTaskId]);
  const [error, setError] = useState(''); const [message, setMessage] = useState(''); const [busy, setBusy] = useState(false); const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const response = await api.getPerformanceV3Tasks();
        const initial = response.data.peers?.find(task => task.id === initialTaskId && task.can_submit);
        let opened = false;
        if (initial && active && openedInitialTask.current !== initialTaskId) {
          const started = await api.performanceV3Action('peers', initial.id, 'start', {});
          if (started?.data?.status !== 'Started') throw new Error('Review start not confirmed');
          initial.can_remove = false; initial.started = true;
          openedInitialTask.current = initialTaskId; opened = true;
        }
        if (active) {
          setTasks(response.data.peers);setAutomaticCycles(response.data.automatic_peer_cycles||[]); setChoices(response.data.peer_choices || []); setQuestions(response.data.peer_questions); setError('');
          setCycleId(old => old || response.data.peers?.find(task => task.id === initialTaskId)?.cycle_id || response.data.peers?.find(task=>task.can_submit&&task.selection_mode==='automatic')?.cycle_id || response.data.peer_choices?.find(choice=>choice.review_id)?.cycle_id || response.data.peers?.find(task=>task.can_submit)?.cycle_id || response.data.peer_choices?.[0]?.cycle_id || response.data.peers?.[0]?.cycle_id || response.data.automatic_peer_cycles?.[0]?.id || '');
          if (opened) setValues({ ...blank(), ...initial.draft });
        }
      } catch { if (active) setError('Unable to load eligible colleagues. Please retry.'); }
    })();
    return () => { active = false; };
  }, [attempt, initialTaskId]);
  const cycleTasks = (tasks || []).filter(task => !cycleId || task.cycle_id === cycleId);
  const available = cycleTasks.filter(t => t.can_submit);
  const selected = available.find(t => t.id === taskId);
  useEffect(()=>{if(selected?.id){formRef.current?.scrollIntoView?.({block:'start'});formRef.current?.focus({preventScroll:true});}},[selected?.id]);
  const cycleChoices = choices.filter(choice => choice.cycle_id === cycleId);
  const unchosen = cycleChoices.filter(choice => !cycleTasks.some(task => task.employee_id === choice.employee_id));
  const cycles = [...new Map([...automaticCycles.map(cycle=>[cycle.id,cycle.title]),...choices.map(choice => [choice.cycle_id, choice.cycle_title]), ...(tasks || []).map(task => [task.cycle_id, choices.find(choice => choice.cycle_id === task.cycle_id)?.cycle_title || automaticCycles.find(cycle=>cycle.id===task.cycle_id)?.title || 'Review cycle'])]).entries()].filter(([id]) => id);
  const automatic=cycleTasks.some(task=>task.selection_mode==='automatic')||automaticCycles.some(cycle=>cycle.id===cycleId);
  const minimumChosen = automatic ? cycleTasks.length>0 : cycleTasks.length >= 5;
  const peerPayload=()=>Object.fromEntries(Object.entries(values).filter(([key])=>(selected?.is_late||key!=='late_reason')&&(selected?.selection_mode!=='automatic'||key!=='relationship')));
  const chooseTask = async task => {
    setBusy(true); setError(''); setMessage('');
    try {
      const response = await api.performanceV3Action('peers', task.id, 'start', {});
      if (response?.data?.status !== 'Started') throw new Error('Review start not confirmed');
      setTaskId(task.id); setValues({ ...blank(), ...task.draft });
      setTasks(old => old.map(item => item.id === task.id ? { ...item, can_remove: false, started: true } : item));
    } catch (err) { setError(typeof err.response?.data?.detail === 'string' ? err.response.data.detail : 'This review could not be opened. Please retry.'); }
    finally { setBusy(false); }
  };
  const changeList = async (reference, action) => {
    setBusy(true); setError(''); setMessage('');
    try { const response = await api.performanceV3Action('peers', reference, action, {}); if (response?.data?.status !== (action === 'choose' ? 'Selected' : 'Removed')) throw new Error('List update not confirmed'); setAttempt(old => old + 1); }
    catch (err) { setError(typeof err.response?.data?.detail === 'string' ? err.response.data.detail : 'Your colleague list could not be updated. Please retry.'); }
    finally { setBusy(false); }
  };
  const saveDraft = async () => {
    if (!selected) return;
    setBusy(true); setError(''); setMessage('');
    try {
      const response = await api.performanceV3Action('peers', selected.id, 'draft', peerPayload());
      if (response?.data?.status !== 'Draft saved') throw new Error('Draft not confirmed');
      setTasks(old => old.map(task => task.id === selected.id ? { ...task, draft: values, can_remove: false } : task));
      setMessage('Peer review draft saved.');
    } catch (err) { setError(typeof err.response?.data?.detail === 'string' ? err.response.data.detail : 'Draft could not be saved. Your answers have been kept.'); }
    finally { setBusy(false); }
  };
  const submit = async event => {
    event.preventDefault(); if (!selected) { setError('Choose an eligible colleague.'); return; }
    if (!minimumChosen) { setError('Choose at least five colleagues for this cycle before submitting.'); return; }
    if(selected.is_late&&!values.late_reason?.trim()){setError('Enter a reason for submitting this peer review late.');return;}
    setBusy(true); setError(''); setMessage('');
    try {
      const response = await api.performanceV3Action('peers', selected.id, 'submit', peerPayload());
      if (response?.data?.status !== 'Submitted') throw new Error('Submission not confirmed');
      setTasks(old => old.map(t => t.id === selected.id ? { ...t, status: 'Submitted', can_submit: false } : t));
      setTaskId(''); setValues(blank()); setMessage(`Peer review for ${selected.employee_name} submitted successfully.`);
      onSubmitted?.();
    } catch (err) { if(typeof err.response?.data?.detail==='string'&&err.response.data.detail.includes('Reason for late peer review'))setTasks(old=>old.map(task=>task.id===selected.id?{...task,is_late:true}:task));setError(typeof err.response?.data?.detail === 'string' ? err.response.data.detail : 'Submission was not confirmed. Your answers have been kept; refresh your assignments before retrying.'); }
    finally { setBusy(false); }
  };
  return <section className="performance-v3" aria-label="Choose colleague for 360 peer review">
    <h2>Review your colleagues</h2>{automatic?<p>HR has assigned these colleagues for a replacement 360 round. Complete each assigned review. Earlier submissions remain preserved; you cannot add or remove colleagues.</p>:<p>Choose at least 5 colleagues to review from anyone in the company. You can add as many more as you like. You cannot review yourself. Each colleague needs an open review in the selected cycle. Reviews use the approved 0–10 values scale.</p>}
    {error && <p ref={statusRef} role="alert">{error} <button type="button" disabled={busy} onClick={() => setAttempt(n => n + 1)}>Refresh eligible colleagues</button></p>}
    {message && <p role="status">{message}</p>}
    {!tasks && !error && <p ref={statusRef} role="status" aria-live="polite">Loading peer review…</p>}
    {tasks && <section className="pv-card" aria-label="My colleagues to review"><h3>My colleagues to review</h3>
      {cycles.length > 1 && <label>Review cycle<select disabled={busy} value={cycleId} onChange={event => { setCycleId(event.target.value); setTaskId(''); setColleagueId(''); setValues(blank()); }}>{cycles.map(([id, title]) => <option key={id} value={id}>{title}</option>)}</select></label>}
      <p aria-live="polite">{cycleTasks.filter(task => task.status === 'Submitted').length} of {cycleTasks.length} submitted · {automatic ? 'Assigned by HR' : minimumChosen ? 'Minimum of 5 chosen' : `${Math.max(0, 5 - cycleTasks.length)} more colleagues needed`}</p>
      {!automatic && <div className="pv-peer-add"><label>Add a colleague (anyone in the company)<select aria-label="Add colleague to review" value={colleagueId} disabled={busy} onChange={event => setColleagueId(event.target.value)}><option value="">Choose a colleague…</option>{unchosen.map(choice => <option key={choice.employee_id} value={choice.review_id || choice.employee_id} disabled={!choice.review_id}>{[choice.employee_name, choice.role_title].filter(Boolean).join(' · ')}{!choice.review_id ? ` — ${choice.unavailable_reason}` : ''}</option>)}</select></label><ActionButton type="button" disabled={busy || !colleagueId} onClick={async () => { await changeList(colleagueId, 'choose'); setColleagueId(''); }} disabledReason={!colleagueId ? 'Choose a colleague above, then click Add to my list.' : ''}>+ Add to my list</ActionButton></div>}
      <div className="pv-peer-list">{cycleTasks.map(task => <div className="pv-peer-list-item" data-selected={task.id === taskId ? 'true' : undefined} key={task.id}><ActionButton type="button" disabled={busy || !task.can_submit} onClick={() => chooseTask(task)} disabledReason={!task.can_submit ? (task.status==='Submitted'?'This review has already been submitted.':task.unavailable_reason||'This review is not open. Contact HR to check the cycle dates.') : ''}>{task.employee_name}<span>{task.role_title}</span><span>{task.status === 'Submitted' ? 'Submitted' : task.started || task.draft ? 'In progress' : task.can_submit ? 'To do' : 'Closed'}</span></ActionButton>{task.can_remove && <button type="button" disabled={busy} aria-label={`Remove ${task.employee_name} from my list`} onClick={() => changeList(task.id, 'remove')}>Remove</button>}</div>)}</div>
      {automatic?<p>Assignments are managed by HR. Save your draft before opening another assigned review. Submitted versions remain preserved if HR requests a correction.</p>:<p>You can remove an unstarted review from your list. Save your draft before changing colleagues. Submitted reviews are final.</p>}
    </section>}
    {tasks && !available.length && <p>No peer reviews are currently open for you. Contact HR to confirm the cycle dates and reviewer assignments.</p>}
    {!!available.length && <form ref={formRef} tabIndex={-1} aria-label={selected?`Peer review for ${selected.employee_name}`:'Peer review form'} className="pv-peer-form" style={{scrollMarginTop:24}} onSubmit={submit}>
      {!automatic && <label>Colleague to review<select required aria-label="Colleague to review" disabled={busy} value={selected ? taskId : ''} onChange={e => { const task = available.find(item => item.id === e.target.value); if (task) chooseTask(task); else { setTaskId(''); setValues(blank()); } }}>
        <option value="">Select a colleague…</option>{available.map(t => <option key={t.id} value={t.id}>{[t.employee_name, t.role_title, t.department].filter(Boolean).join(' — ')}</option>)}
      </select></label>}{!automatic && <p>Changing the colleague clears unsaved ratings.</p>}
      {selected && <fieldset disabled={busy}><legend>Reviewing {selected.employee_name} · Due {selected.due_on}</legend>{selected.returned_reason&&<p className="pv-note">HR requested a correction: {selected.returned_reason}. Your earlier submission is preserved; check the restored answers and submit this correction when ready.</p>}
        {selected.is_late&&<p className="pv-note" role="note">The original peer-review deadline has passed. Late feedback is accepted with a reason until HR finalizes or freezes the results. Enter a reason below before submitting.</p>}
        <p>Score 0–10: 10 = exemplary, 0 = never observed. Answers are confidential. Only averages from at least three responses are shared; individual responses are not shown to HR or the manager.</p>
        {questions.map((question, index) => <fieldset className="peer-rating" key={question}>
          <legend><strong>{VALUE_NAMES[index]}</strong><br />{question} <span aria-hidden="true">*</span></legend>
          <div className="peer-rating-options">
            {Array.from({ length: 11 }, (_, score) => <label className="peer-rating-choice" key={score}>
              <input type="radio" required name={`peer-value-${index}`} aria-label={`${question}: ${score} out of 10`} value={score} checked={values.scores[index] === score} onChange={() => setValues(old => ({ ...old, scores: old.scores.map((value, i) => i === index ? score : value) }))} />
              <span className="peer-rating-card"><strong>{score}</strong><span>{values.scores[index] === score ? 'Selected' : 'out of 10'}</span></span>
            </label>)}
          </div>
        </fieldset>)}
        {selected.selection_mode!=='automatic' && <label>Working relationship<select value={values.relationship} onChange={e => setValues(old => ({ ...old, relationship: e.target.value }))}><option value="Peer">Peer</option><option value="Direct_Report">Direct report</option><option value="Cross_Functional">Cross-functional colleague</option></select></label>}
        <label>Would you fight to keep this person on the team?<select required value={values.retain} onChange={e => setValues(old => ({ ...old, retain: e.target.value === '' ? '' : Number(e.target.value) }))}><option value="">Choose</option><option value={10}>Yes</option><option value={5}>Maybe</option><option value={0}>No</option></select></label><p>Seen by HR only. Not part of anyone’s score.</p>
        <label>What does this person do that most strengthens the team? (optional)<textarea maxLength={4000} value={values.strengthens_team} onChange={e => setValues(old => ({ ...old, strengthens_team: e.target.value }))} /></label>
        <label>What is one thing that would make this person more effective? (optional)<textarea maxLength={4000} value={values.more_effective} onChange={e => setValues(old => ({ ...old, more_effective: e.target.value }))} /></label>
        {selected.is_late&&<label>Reason for late peer review<textarea aria-label="Reason for late peer review" required value={values.late_reason||''} onChange={event=>setValues(old=>({...old,late_reason:event.target.value}))}/><span>This reason is recorded privately with your completion record and is not included in the anonymous feedback or shared comments.</span></label>}
        <p>Do not name yourself or other reviewers in comments. You can submit once per colleague.</p><button type="button" disabled={busy} onClick={saveDraft}>Save draft</button><ActionButton className="primary" disabled={busy || !minimumChosen} disabledReason={!minimumChosen ? `Add ${Math.max(0,5-cycleTasks.length)} more ${5-cycleTasks.length===1?'colleague':'colleagues'} to My colleagues to review before submitting. At least five are required. You can save a draft now.` : ''}>{busy ? 'Submitting…' : 'Submit peer review'}</ActionButton>
      </fieldset>}
    </form>}
  </section>;
}
