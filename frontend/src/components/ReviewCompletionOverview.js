import React, {useEffect, useState} from 'react';
import {CheckCircle2, Clock3, Users, RefreshCw} from 'lucide-react';
import * as api from '../services/api';
import './ReviewCompletionOverview.css';

export default function ReviewCompletionOverview(){
 const [data,setData]=useState(null),[error,setError]=useState(false),[busy,setBusy]=useState(false),[cycle,setCycle]=useState(''),[filter,setFilter]=useState('all');
 const load=async()=>{setBusy(true);setError(false);try{const r=await api.getReviewCompletionOverview();setData(r.data);}catch(_){setError(true);}finally{setBusy(false);}};
 useEffect(()=>{let active=true;api.getReviewCompletionOverview().then(r=>{if(active)setData(r.data);}).catch(()=>{if(active)setError(true);});return()=>{active=false;};},[]);
 const selected=cycle||data?.cycles?.[0]?.id;
 const rows=(data?.rows||[]).filter(r=>r.cycle_id===selected);
 const complete=r=>r.required_submissions>0&&r.submitted>=r.required_submissions&&!r.below_chosen_minimum;
 const done=rows.filter(complete).length;
 const shown=rows.filter(r=>filter==='all'||(filter==='done'?complete(r):!complete(r)));
 return <section className="review-completion" aria-label="360 completion tracker"><header><div><span className="review-eyebrow">PERFORMANCE</span><h2>360 review progress</h2></div><button aria-label="Refresh review progress" disabled={busy} onClick={load}><RefreshCw size={16}/>{busy?'Refreshing':'Refresh'}</button></header>
 {error?<p role="alert">Progress unavailable. <button onClick={load}>Retry</button></p>:!data?<p role="status">Loading progress...</p>:!data.cycles?.length?<p>No active review cycle.</p>:<>
 <div className="review-completion-tools"><select aria-label="Review progress cycle" value={selected} onChange={e=>setCycle(e.target.value)}>{data.cycles.map(c=><option key={c.id} value={c.id}>{c.title}</option>)}</select><span>Assigned reviews only</span></div>
 <div className="review-completion-stats"><button onClick={()=>setFilter('all')} aria-pressed={filter==='all'}><Users size={20}/><strong>{rows.length}</strong><span>Staff</span></button><button onClick={()=>setFilter('done')} aria-pressed={filter==='done'}><CheckCircle2 size={20}/><strong>{done}</strong><span>Completed</span></button><button onClick={()=>setFilter('pending')} aria-pressed={filter==='pending'}><Clock3 size={20}/><strong>{rows.length-done}</strong><span>Pending</span></button></div>
 <div className="review-completion-list">{shown.map(r=>{const completed=complete(r),total=r.required_submissions||0;return <div className="review-completion-person" key={r.employee_id}><span className="review-avatar" aria-hidden="true">{(r.employee_name||'?').split(' ').slice(0,2).map(n=>n[0]).join('')}</span><strong>{r.employee_name}</strong><span className="review-completion-bar"><progress aria-label={`${r.employee_name} submissions`} max={Math.max(total,1)} value={r.submitted}/><small>{r.submitted} / {total}</small></span><span className={completed?'review-status complete':'review-status'}>{completed?<CheckCircle2 size={14}/>:<Clock3 size={14}/>} {completed?'Completed':total?'Pending':'Not assigned'}</span></div>;})}{!shown.length&&<p>No staff in this view.</p>}</div><footer>Completion status only. Peer answers remain confidential.</footer></>}
 </section>;
}
