import React,{useState} from 'react';
import * as api from '../services/api';
import {errorText} from './PerformanceV3Panel';

export default function PerformanceResultHistory({review}) {
  const [versions,setVersions]=useState(null);const [busy,setBusy]=useState(false);const [error,setError]=useState('');
  return <section className="pv-card"><p>Result version {review.result_revision}. {review.peer_reconciliation_note}</p>
    <button type="button" disabled={busy} onClick={async()=>{setBusy(true);setError('');try{const response=await api.getPerformanceResultHistory(review.id);setVersions(response.data.versions);}catch(err){setError(errorText(err));}finally{setBusy(false);}}}>View previous result versions</button>
    {error&&<p role="alert">{error}</p>}{versions&&<><p>Previous versions are read-only. Your current review is unchanged.</p>{!versions.length&&<p>No previous result versions are available.</p>}{versions.map(version=><details key={version.revision}><summary>Version {version.revision} - {version.was_released?'Previously released':'Not released'}</summary>{[['section_a_score','Section A'],['section_b_score','Section B'],['section_c_score','Section C'],['overall_score','Overall']].map(([key,label])=><p key={key}>{label}: {version[key]??'Not available'}</p>)}<p>Released: {version.released_at||'Not released'}</p><p>Acknowledged: {version.acknowledged_at||'Not recorded'}</p></details>)}</>}
  </section>;
}
