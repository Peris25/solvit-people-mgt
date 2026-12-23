import CompanyPerformanceOverview from '../components/CompanyPerformanceOverview';
import ReviewPdfButton from '../components/ReviewPdfButton';
import ActionButton from '../components/ActionButton';
import TalentDensityCard from '../components/TalentDensityCard';
import React, { useState, useEffect, useCallback } from 'react';
import StatusBadge from '../components/StatusBadge';
import DeleteReviewDialog from '../components/DeleteReviewDialog';
import { useNotifications } from '../context/NotificationContext';
import CreateReviewDialog from '../components/CreateReviewDialog';
import KpiTemplate from '../components/KpiTemplate';
import MyRoleKpis from '../components/MyRoleKpis';
import PerformanceV3Panel from '../components/PerformanceV3Panel';
import PerformanceWorkflow from '../components/PerformanceWorkflow';
import EmployeeSelfReviewDialog from '../components/EmployeeSelfReviewDialog';
import * as api from '../services/api';
import { useAuth } from '../context/AuthContext';

const fmtDate = (d) => d ? new Date(d).toLocaleDateString('en-GB') : '—';

export default function Performance() {
  const { user } = useAuth();
  const notifications=useNotifications();
  const [deleting,setDeleting]=useState([]);
  const [selected,setSelected]=useState([]);
  const isHR=["hr_admin","hr_manager","general_manager"].includes(user?.role);
  const [reviews, setReviews] = useState([]);
  const [error, setError] = useState('');
  const [cycle, setCycle] = useState(null);
  const [nineBox, setNineBox] = useState(null);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState('reviews');
  const [employees, setEmployees] = useState([]);
  const [showCreate, setShowCreate] = useState(false);
  const [talentDensity, setTalentDensity] = useState(null);
  const [viewReview, setViewReview] = useState(null);
  const [viewEmpName, setViewEmpName] = useState('');



  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [revRes, cycleRes] = await Promise.all([api.getReviews(), api.getActiveCycle()]);
      const linkedId = new URLSearchParams(window.location.search).get('review');
      let linkedReview = null;
      if (linkedId && !revRes.data.some(row => row.id === linkedId)) {
        try {
          const response = await api.getReview(linkedId);
          if (response?.data?.id !== linkedId) throw new Error('Review unavailable');
          linkedReview = response.data;
        } catch { setError('The review in this link could not be opened. It may be unavailable or not assigned to this account. Your own available reviews are shown below.'); }
      }
      const availableReviews = linkedReview ? [linkedReview, ...revRes.data] : revRes.data;
      setViewReview(previous => availableReviews.find(row => row.id === (previous?.id || linkedId)) || null);
      setReviews(availableReviews);
      setSelected([]);
      setCycle(cycleRes.data);
      if (['hr_admin', 'hr_manager', 'general_manager'].includes(user?.role)) {
        const empRes = await api.getEmployees();
        setEmployees(empRes.data);
      }
    } catch { setError('Unable to load performance information. Please retry.'); } finally { setLoading(false); }
  }, [user?.role]);

  const ownReferences = [user?.employee_id, ...(user?.employee_reference_ids || [])].filter(Boolean).map(String);
  const ownReviews = reviews.filter(review => ownReferences.includes(String(review.employee_id)) && !['Archived', 'Cancelled'].includes(review.status));
  const ownEditableReview = viewReview?.can_self_assess && ownReferences.includes(String(viewReview.employee_id));

  useEffect(() => { load(); if (['hr_admin', 'hr_manager', 'general_manager', 'executive'].includes(user?.role)) api.getTalentDensity().then(r => setTalentDensity(r.data)).catch(() => {}); }, [load, user?.role]);

  const loadNineBox = async () => {
    try { const res = await api.getNineBoxMatrix(); setNineBox(res.data); }
    catch { setError('Unable to load the HR matrix.'); }
  };

  useEffect(() => {
    let collapsed=[];
    const prepare=()=>{collapsed=[...document.querySelectorAll('.solvit-print-area details:not([open])')];collapsed.forEach(section=>{section.open=true;});};
    const restore=()=>{collapsed.forEach(section=>{section.open=false;});collapsed=[];};
    window.addEventListener('beforeprint',prepare);window.addEventListener('afterprint',restore);
    return ()=>{restore();window.removeEventListener('beforeprint',prepare);window.removeEventListener('afterprint',restore);};
  }, []);

  const NINE_BOX_LABELS = { Stars: '#22C55E', Core_Contributor: '#3B82F6', Culture_Risk: '#F59E0B', Realignment_Needed: '#F97316', Exit_Track: '#EF4444' };

  const openView = async (r) => {
    try {
      const res = await api.getReview(r.id);
      setViewReview(res.data || r);
    } catch {
      setViewReview(null);
      setError('Unable to open this review. Please retry.');
    }
    const emp = employees.find(e => e.id === r.employee_id);
    setViewEmpName(r.employee_name || emp?.full_name || 'Employee unavailable');
  };

  // 9-box grid layout (rows = Values High→Low, cols = Performance Low→High)
  // Per FRD §2 correction: axes are Performance vs Values (NOT Potential)
  const NINE_BOX_GRID = [
    // Top row (High Values alignment)
    [{ key: 'Realignment_Needed', label: 'Realignment', sub: 'Strong values · low KPI — supportive intervention' },
     { key: 'Core_Contributor', label: 'Core Contributor', sub: 'Solid values · solid KPI', main: true },
     { key: 'Stars', label: 'Star', sub: 'High values · high KPI — promote / retain', main: true }],
    // Middle row (Solid Values)
    [{ key: 'Realignment_Needed', label: 'Realignment', sub: 'Solid values · low KPI' },
     { key: 'Core_Contributor', label: 'Core Player', sub: 'Solid values · solid KPI', main: true },
     { key: 'Core_Contributor', label: 'High Performer', sub: 'Solid values · high KPI', main: true }],
    // Bottom row (Low Values — values failure is non-negotiable)
    [{ key: 'Exit_Track', label: 'Exit Track', sub: 'Low values · low KPI — PIP or exit' },
     { key: 'Culture_Risk', label: 'Culture Risk', sub: 'Low values · solid KPI — values enforcement' },
     { key: 'Culture_Risk', label: 'Culture Risk', sub: 'Low values · high KPI — values overrule performance' }],
  ];

  const [draggedEmp, setDraggedEmp] = useState(null);

  const handleDrop = async (targetKey, e) => {
    e.preventDefault();
    if (!isHR || !draggedEmp || draggedEmp.fromKey === targetKey) { setDraggedEmp(null); return; }
    // Optimistically update UI
    setNineBox(prev => {
      const next = { ...prev };
      next[draggedEmp.fromKey] = (next[draggedEmp.fromKey] || []).filter(e => e.employee_id !== draggedEmp.emp.employee_id);
      next[targetKey] = [...(next[targetKey] || []), draggedEmp.emp];
      return next;
    });
    try {
      await api.updateNineBoxPlacement(draggedEmp.emp.employee_id, targetKey, cycle?.cycle_year);
    } catch (err) {
      // Rollback
      setNineBox(prev => {
        const next = { ...prev };
        next[targetKey] = (next[targetKey] || []).filter(e => e.employee_id !== draggedEmp.emp.employee_id);
        next[draggedEmp.fromKey] = [...(next[draggedEmp.fromKey] || []), draggedEmp.emp];
        return next;
      });
    }
    setDraggedEmp(null);
  };

  const renderNineBoxGrid = () => {
    const placementCells = {};
    Object.keys(NINE_BOX_LABELS).forEach(p => placementCells[p] = (nineBox?.[p] || []));
    return (
      <div style={{ display: 'flex', gap: '24px' }}>
        <div style={{ writingMode: 'vertical-rl', transform: 'rotate(180deg)', display: 'flex', alignItems: 'center', justifyContent: 'space-around', fontSize: '11px', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.2em', color: '#525252', minHeight: '420px' }}>
          <span>Low</span><span>VALUES (Section B) →</span><span>High</span>
        </div>
        <div style={{ flex: 1 }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '6px' }}>
            {NINE_BOX_GRID.map((row, ri) => (
              row.map((cell, ci) => {
                const employees = placementCells[cell.key] || [];
                const cellsOfKey = NINE_BOX_GRID.flat().filter(c => c.key === cell.key);
                const idx = cellsOfKey.findIndex((c) => c === cell);
                const totalCellsOfKey = cellsOfKey.length;
                const myEmps = employees.filter((_, i) => i % totalCellsOfKey === idx);
                const color = NINE_BOX_LABELS[cell.key];
                const isDropTarget = draggedEmp && draggedEmp.fromKey !== cell.key;
                return (
                  <div key={`${ri}-${ci}`} data-testid={`ninebox-${cell.key}-${ri}-${ci}`}
                    onDragOver={(e) => { if (isDropTarget) { e.preventDefault(); e.currentTarget.style.backgroundColor = `${color}25`; } }}
                    onDragLeave={(e) => { e.currentTarget.style.backgroundColor = cell.main ? `${color}15` : `${color}08`; }}
                    onDrop={(e) => { e.currentTarget.style.backgroundColor = cell.main ? `${color}15` : `${color}08`; handleDrop(cell.key, e); }}
                    style={{
                      border: `2px solid ${color}`,
                      backgroundColor: cell.main ? `${color}15` : `${color}08`,
                      padding: '12px',
                      minHeight: '130px',
                      display: 'flex',
                      flexDirection: 'column',
                      transition: 'background-color 0.15s'
                    }}>
                    <div style={{ fontSize: '11px', fontWeight: 900, color, textTransform: 'uppercase', letterSpacing: '0.08em' }}>{cell.label}</div>
                    <div style={{ fontSize: '10px', color: '#525252', marginBottom: '8px' }}>{cell.sub}</div>
                    <div style={{ flex: 1 }}>
                      {myEmps.map(emp => (
                        <div key={emp.employee_id}
                          draggable={isHR && emp.workflow_version !== 3}
                          onDragStart={() => { if (isHR && emp.workflow_version !== 3) setDraggedEmp({ emp, fromKey: cell.key }); }}
                          onDragEnd={() => setDraggedEmp(null)}
                          data-testid={`ninebox-emp-${emp.employee_id}`}
                          style={{ fontSize: '11px', padding: '4px 6px', borderTop: '1px solid rgba(25,25,25,0.06)', cursor: isHR ? 'grab' : 'default', userSelect: 'none', transition: 'background-color 0.1s' }}
                          onMouseEnter={(e) => e.currentTarget.style.backgroundColor = 'rgba(255,255,255,0.6)'}
                          onMouseLeave={(e) => e.currentTarget.style.backgroundColor = 'transparent'}
                        >
                          <strong style={{ color: '#191919' }}>{emp.name}</strong>
                          <span style={{ color: '#525252', marginLeft: '4px' }}>· {emp.score}</span>
                        </div>
                      ))}
                      {myEmps.length === 0 && <div style={{ fontSize: '10px', color: '#9CA3AF', fontStyle: 'italic' }}>{isDropTarget ? '↓ drop here' : 'No employees'}</div>}
                    </div>
                  </div>
                );
              })
            ))}
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: '10px', fontSize: '11px', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.2em', color: '#525252' }}>
            <span>Low (2.0+)</span><span>← KPI PERFORMANCE (Section A) →</span><span>High (1.0-1.49)</span>
          </div>
          <div style={{ marginTop: '12px', padding: '10px 14px', backgroundColor: '#FEF3C7', border: '1px solid #FCD34D', fontSize: '11px', color: '#78350F' }}>
            {!isHR ? 'Read-only company matrix. Placements are managed by HR.' : <>Tip: Drag an employee card between cells to reassign their 9-box placement. Y-axis = Section B values alignment (peer scores 7-10/4-7/&lt;4). X-axis = Section A KPI score. Values failure is non-negotiable — high KPI does NOT override low values.</>}
          </div>
        </div>
      </div>
    );
  };

  return (
    <div data-testid="performance-page" style={{ fontFamily: 'Arial, Helvetica, sans-serif' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: '24px' }}>
        <div>
          <h1 style={{ fontSize: '32px', fontWeight: 900, letterSpacing: '-0.05em', color: '#191919', margin: 0 }}>Performance Reviews</h1>
          {cycle?.is_active ? <p style={{ color: '#525252', fontSize: '13px', margin: 0, marginTop: '4px' }}>Active cycle: {cycle.cycle_type} {cycle.cycle_year}</p> : <p>{['hr_admin', 'hr_manager', 'general_manager'].includes(user?.role) ? 'Create an employee review with its own dates. Shared team cycles are optional.' : 'No review cycle currently active'}</p>}
        </div>
        {['hr_admin', 'hr_manager', 'general_manager'].includes(user?.role) && (
          <button data-testid="create-review-btn" disabled={loading} onClick={() => { setError(''); setShowCreate(true); }} style={{ padding: '10px 20px', backgroundColor: '#FF353F', color: '#fff', border: 'none', cursor: 'pointer', fontSize: '12px', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.1em', fontFamily: 'Arial' }}>+ Create Review</button>
        )}
      </div>

      {['hr_admin','hr_manager','general_manager','executive'].includes(user?.role)&&<CompanyPerformanceOverview key={user.id}/>}
      {user?.role==='executive'&&<TalentDensityCard data={talentDensity}/>}
      {error && <div role="alert">{error} <button onClick={load}>Retry</button></div>}
      {user?.employee_id && <section className="performance-v3" aria-label="My self-review"><div className="pv-card"><h2>My self-review</h2>
        {loading ? <p>Loading your reviews…</p> : ownReviews.length ? ownReviews.map(review => <div key={review.id} style={{marginBottom:12}}><strong>{review.cycle_type?.replaceAll('_', ' ') || 'Performance review'} {review.cycle_year}{review.review_month ? ` · Month ${review.review_month}` : ''}</strong><p>Status: {review.status?.replaceAll('_', ' ')}{review.self_due_on ? ` · Self-review due: ${fmtDate(review.self_due_on)}` : ''}</p><button type="button" className={review.can_self_assess ? 'primary' : ''} onClick={() => openView(review)}>{review.can_self_assess ? 'Complete my self-review' : 'View my review'}</button>{!review.can_self_assess && ['Self_Submitted', 'Manager_Submitted', 'HR_Reviewed'].includes(review.status) && <p>Your self-review has been submitted. You can view it here; contact HR if a correction is needed.</p>}</div>) : <p>No performance review has been sent to your account yet. HR must create and send your Annual or Probation review before you can complete the form. Your role KPIs below are reference information.</p>}
      </div></section>}
      {user?.employee_id && user?.role!=='executive' && <MyRoleKpis key={user.employee_id} />}
      {reviews.some(review => review.can_manage && review.status === 'Self_Submitted') && <section className="pv-card" aria-label="Reviews to assess"><h2>Reviews to assess</h2><p>Your employees have submitted their self-reviews. Open a review, enter manager scores and comments, then submit to HR.</p>{reviews.filter(review => review.can_manage && review.status === 'Self_Submitted').map(review => <div key={review.id}><strong>{review.employee_name}</strong><p>{review.cycle_type?.replaceAll('_', ' ')} {review.cycle_year} | Manager assessment due: {fmtDate(review.manager_due_on)}</p><button type="button" className="primary" onClick={() => openView(review)}>Complete manager review</button></div>)}</section>}
      {isHR && <KpiTemplate reviews={reviews} onUpdated={load} />}
      <PerformanceV3Panel user={user} onUpdated={load} createOpen={showCreate === true} onCloseCreate={() => setShowCreate(false)} onOpenReview={openView} />
      {isHR && <details><summary>Probation reviews</summary><p>Probation is a separate monthly assessment. Existing annual reviews remain accessible below.</p><button onClick={() => setShowCreate('legacy')}>Create probation review</button></details>}
      {['hr_admin', 'hr_manager', 'general_manager'].includes(user?.role) && <section style={{ background: '#fff', padding: 20, marginBottom: 20, borderRadius: 12 }}>
        <h2>Review meetings to arrange</h2>
        <p>Manager-approved assessments return to HR here. Open a review to arrange its meeting.</p>
        {reviews.filter(r => r.can_hr_review && r.status === 'Manager_Submitted' && !r.review_meeting).length === 0 ? <p>No review meetings awaiting scheduling.</p> :
          reviews.filter(r => r.can_hr_review && r.status === 'Manager_Submitted' && !r.review_meeting).map(r => <div key={r.id} style={{ display: 'flex', gap: 16, alignItems: 'center', padding: 12, borderBottom: '1px solid #eee' }}><strong>{r.employee_name || 'Employee unavailable'}</strong><span>{r.cycle_type?.replaceAll('_', ' ')} {r.cycle_year}</span><button onClick={() => openView(r)}>Arrange meeting</button></div>)}
      </section>}
      <p style={{ fontSize: '12px', color: '#525252' }}>Talent-density component weights below describe the aggregate dashboard metric, not an individual review score. Each review uses its approved cycle policy.</p>
      {/* Talent Density Score banner (correction §3) */}
      {user?.role!=='executive'&&<TalentDensityCard data={talentDensity} />}

      {isHR && <div style={{display:'flex',gap:12,alignItems:'center',marginBottom:16,flexWrap:'wrap'}}>
        <button type="button" onClick={()=>setSelected(reviews.filter(r=>r.can_delete).slice(0,100).map(r=>r.id))}>Select unsubmitted drafts</button>
        <ActionButton type="button" disabled={!selected.length} onClick={()=>setDeleting(reviews.filter(r=>selected.includes(r.id)&&r.can_delete))} disabledReason={!selected.length ? 'Select the eligible draft reviews you want to delete.' : ''}>Delete selected ({selected.length})</ActionButton>
        {!!selected.length&&<button type="button" onClick={()=>setSelected([])}>Clear selection</button>}
      </div>}
      {/* Tabs */}
      <div style={{ display: 'flex', gap: '0', borderBottom: '2px solid rgba(25,25,25,0.1)', marginBottom: '20px' }}>
        {(['hr_admin', 'hr_manager', 'general_manager', 'executive'].includes(user?.role) ? ['reviews', '9-box'] : ['reviews']).map(t => (
          <button key={t} onClick={() => { setTab(t); if (t === '9-box') loadNineBox(); }}
            style={{ padding: '10px 20px', backgroundColor: 'transparent', border: 'none', borderBottom: tab === t ? '2px solid #FF353F' : '2px solid transparent', marginBottom: '-2px', cursor: 'pointer', fontSize: '12px', fontWeight: tab === t ? 700 : 400, color: tab === t ? '#FF353F' : '#525252', fontFamily: 'Arial', textTransform: 'uppercase', letterSpacing: '0.1em' }}>
            {t === '9-box' ? '9-Box Matrix' : 'Reviews'}
          </button>
        ))}
      </div>

      {loading ? <div style={{ padding: '48px', textAlign: 'center' }}>Loading...</div> : tab === 'reviews' ? (
        <div style={{ backgroundColor: '#fff', border: '1px solid rgba(25,25,25,0.08)', overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '12px' }}>
            <thead>
              <tr style={{ backgroundColor: '#F5F5F5' }}>
                {['Employee', 'Cycle', 'Year', 'Section A', 'Section B', 'Section C', 'Overall', 'Rating', 'Status', 'Actions'].map(h => (
                  <th key={h} style={{ padding: '10px 14px', textAlign: 'left', fontWeight: 700, fontSize: '10px', textTransform: 'uppercase', letterSpacing: '0.12em', color: '#525252', borderBottom: '1px solid rgba(25,25,25,0.08)' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {reviews.map((r, i) => (
                <tr key={r.id} style={{ borderBottom: '1px solid rgba(25,25,25,0.05)', backgroundColor: i % 2 === 0 ? '#fff' : '#FAFAFA' }}>
                  <td style={{ padding: '10px 14px', fontWeight: 700, color: '#191919' }}>{r.employee_name || 'Employee unavailable'}</td>
                  <td style={{ padding: '10px 14px', color: '#525252' }}>{r.cycle_type?.replace('_', ' ') || r.cycle_label || 'Historical'}</td>
                  <td style={{ padding: '10px 14px', color: '#525252' }}>{r.cycle_year}</td>
                  <td style={{ padding: '10px 14px' }}>{r.section_a_score ?? '—'}</td>
                  <td style={{ padding: '10px 14px' }}>{r.section_b_score ?? '—'}</td>
                  <td style={{ padding: '10px 14px' }}>{r.section_c_score ?? '—'}</td>
                  <td style={{ padding: '10px 14px', fontWeight: 900, color: '#191919' }}>{r.overall_score ?? '—'}</td>
                  <td style={{ padding: '10px 14px' }}>{r.rating ? <StatusBadge status={r.rating} small /> : '—'}</td>
                  <td style={{ padding: '10px 14px' }}><StatusBadge status={r.status} small /></td>
                  <td style={{ padding: '10px 14px' }}>
                    {r.can_manage&&<ReviewPdfButton review={r}/>}
                    {isHR&&r.can_delete&&<input type="checkbox" aria-label={`Select review for ${r.employee_name||r.employee_id}`} checked={selected.includes(r.id)} onChange={e=>setSelected(ids=>e.target.checked?[...ids,r.id].slice(0,100):ids.filter(id=>id!==r.id))} style={{marginRight:10}}/>}
                    <button data-testid={`view-review-${r.id}`} onClick={() => openView(r)} style={{ padding: '4px 10px', fontSize: '10px', border: '1px solid rgba(25,25,25,0.2)', backgroundColor: 'transparent', cursor: 'pointer', fontFamily: 'Barlow', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.06em' }}>View</button>
                    {r.can_manage&&<ReviewPdfButton review={r}/>}
                    {isHR&&r.can_delete&&<button type="button" aria-label={`Delete draft review for ${r.employee_name||r.employee_id}`} onClick={()=>setDeleting([r])} style={{marginLeft:8,padding:'8px 12px',border:'1px solid #fecaca',borderRadius:8,background:'#fff1f2',color:'#b91c1c',cursor:'pointer'}}>Delete draft</button>}
                  </td>
                </tr>
              ))}
              {reviews.length === 0 && <tr><td colSpan={10} style={{ padding: '32px', textAlign: 'center', color: '#9CA3AF' }}>No reviews yet</td></tr>}
            </tbody>
          </table>
        </div>
      ) : (
        <div style={{ backgroundColor: '#fff', border: '1px solid rgba(25,25,25,0.08)', padding: '24px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: '20px' }}>
            <div>
              <h3 style={{ fontWeight: 900, fontSize: '16px', margin: 0, color: '#191919' }}>9-Box Talent Matrix — {cycle?.cycle_year}</h3>
              <p style={{ fontSize: '11px', color: '#525252', margin: '2px 0 0' }}>Performance × Values (per FRD Correction §1) — placements based on completed reviews</p>
            </div>
            {nineBox && (
              <div style={{ display: 'flex', gap: '12px', fontSize: '11px' }}>
                {Object.entries(NINE_BOX_LABELS).map(([k, c]) => {
                  const count = (nineBox[k] || []).length;
                  return <div key={k} style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                    <span style={{ width: '10px', height: '10px', backgroundColor: c, display: 'inline-block' }} />
                    <span style={{ fontWeight: 700, color: c }}>{count}</span>
                    <span style={{ color: '#525252' }}>{k.replace('_', ' ')}</span>
                  </div>;
                })}
              </div>
            )}
          </div>
          {nineBox ? renderNineBoxGrid() : <div style={{ textAlign: 'center', color: '#9CA3AF', padding: '32px' }}>Click "9-Box Matrix" to load data</div>}
        </div>
      )}

      {viewReview && (ownEditableReview||viewReview.manager_led_probation) && <EmployeeSelfReviewDialog review={viewReview} onUpdated={load} onClose={() => setViewReview(null)} />}
      {viewReview && !ownEditableReview && !viewReview.manager_led_probation && (
        <div className="solvit-print-host" style={{ position: 'fixed', inset: 0, backgroundColor: 'rgba(0,0,0,0.6)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 100, padding: '24px' }}>
          <div className="performance-review-dialog" role="dialog" aria-modal="true" aria-label="Performance Review" style={{ backgroundColor: '#fff', width: '100%', maxWidth: 'none', minWidth: 0, maxHeight: '96vh', overflowY: 'auto', border: '1px solid rgba(25,25,25,0.15)' }}>
            <div className="solvit-no-print" style={{ padding: '18px 24px', borderBottom: '1px solid rgba(25,25,25,0.08)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <h3 style={{ margin: 0, fontFamily: 'Barlow', fontWeight: 900, letterSpacing: '-0.02em' }}>Performance Review</h3>
              <div style={{ display: 'flex', gap: '8px' }}>
                <ReviewPdfButton review={viewReview} />
                <button onClick={() => setViewReview(null)} style={{ background: 'none', border: '1px solid rgba(25,25,25,0.2)', padding: '6px 12px', cursor: 'pointer', fontSize: '11px', fontFamily: 'Barlow', fontWeight: 700, textTransform: 'uppercase' }}>Close</button>
              </div>
            </div>
            <div className="solvit-print-area" data-testid="review-view-modal" style={{ padding: '24px', fontFamily: 'Nunito Sans, sans-serif', color: '#191919' }}>
              {viewReview.peer_reconciliation_required && <p role="note" aria-label="Replacement 360 result status">Replacement 360 pending: any existing scores shown here are historical results, preserved while HR reconciles the replacement feedback. They are not newly calculated replacement results.</p>}
              <div style={{ borderBottom: '3px solid #FF353F', paddingBottom: '12px', marginBottom: '20px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end' }}>
                  <div>
                    <div style={{ fontSize: '10px', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.2em', color: '#FF353F', fontFamily: 'Barlow' }}>SOLVIT · Performance Review</div>
                    <h2 style={{ margin: '6px 0 0', fontFamily: 'Barlow', fontWeight: 900, letterSpacing: '-0.03em', fontSize: '24px' }}>{viewReview.employee_name || viewEmpName}</h2>
                    <div style={{ fontSize: '12px', color: '#525252', marginTop: '2px' }}>{viewReview.cycle_type?.replace('_', ' ') || viewReview.cycle_label || 'Historical'} {viewReview.cycle_year}</div>
                  </div>
                  <div style={{ textAlign: 'right' }}>
                    <div style={{ fontSize: '10px', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.15em', color: '#525252' }}>Overall Score</div>
                    <div style={{ fontSize: '36px', fontWeight: 900, fontFamily: 'Barlow', letterSpacing: '-0.04em', color: '#FF353F' }}>{viewReview.overall_score ?? '—'}</div>
                    {viewReview.rating && <div style={{ fontSize: '11px', fontWeight: 700, color: '#191919' }}>{viewReview.rating}</div>}
                  </div>
                </div>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '14px', marginBottom: '20px' }}>
                {[
                  { label: 'Section A — KPI', value: viewReview.section_a_score, sub: 'Performance objectives' },
                  { label: 'Section B — Values', value: viewReview.section_b_score, sub: 'Peer 360° alignment' },
                  { label: `Section C - ${viewReview.scoring_policy?.section_c || 'Feedback'}`, value: viewReview.section_c_score, sub: viewReview.scoring_policy?.section_c || 'Historical source' },
                ].map(s => (
                  <div key={s.label} style={{ padding: '14px', backgroundColor: '#F5F5F5', borderLeft: '3px solid #191919' }}>
                    <div style={{ fontSize: '10px', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.12em', color: '#525252', fontFamily: 'Barlow' }}>{s.label}</div>
                    <div style={{ fontSize: '24px', fontWeight: 900, fontFamily: 'Barlow', letterSpacing: '-0.03em', color: '#191919', marginTop: '4px' }}>{s.value ?? '—'}</div>
                    <div style={{ fontSize: '10px', color: '#9CA3AF', marginTop: '2px' }}>{s.sub}</div>
                  </div>
                ))}
              </div>

              <PerformanceWorkflow key={viewReview.id + viewReview.status} review={viewReview} onUpdated={load} />
              {viewReview.can_hr_review && !ownReferences.includes(String(viewReview.employee_id)) && <p role="note">You are viewing this employee’s review as HR. The employee must sign in to their own account to complete and submit their self-review.{viewReview.cycle_type === 'Probation' ? ' This is a Probation review and uses the separate probation form.' : ''}</p>}
              {viewReview.section_a_kpis && viewReview.section_a_kpis.length > 0 && (
                <div style={{ marginBottom: '20px' }}>
                  <h4 style={{ margin: '0 0 8px', fontFamily: 'Barlow', fontWeight: 900, fontSize: '13px', letterSpacing: '-0.01em' }}>KPI Detail</h4>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '12px' }}>
                    <thead><tr style={{ backgroundColor: '#F5F5F5' }}>{['KPI','Weight','Score'].map(h => <th key={h} style={{ padding: '8px 12px', textAlign: 'left', fontSize: '10px', textTransform: 'uppercase', letterSpacing: '0.1em', color: '#525252', fontFamily: 'Barlow' }}>{h}</th>)}</tr></thead>
                    <tbody>
                      {viewReview.section_a_kpis.map((k, i) => (
                        <tr key={i} style={{ borderBottom: '1px solid rgba(25,25,25,0.06)' }}>
                          <td style={{ padding: '8px 12px' }}>{k.objective || k.name || k.kpi || '—'}</td>
                          <td style={{ padding: '8px 12px', color: '#525252' }}>{k.weight ? `${k.weight}%` : '—'}</td>
                          <td style={{ padding: '8px 12px', fontWeight: 700 }}>{k.score ?? '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '14px', fontSize: '12px' }}>
                <div><strong style={{ color: '#525252', textTransform: 'uppercase', fontSize: '10px', letterSpacing: '0.12em', fontFamily: 'Barlow' }}>Status:</strong> <span style={{ marginLeft: '6px' }}>{viewReview.status || '—'}</span></div>
                {viewReview.can_view_internal_performance&&(<div><strong style={{ color: '#525252', textTransform: 'uppercase', fontSize: '10px', letterSpacing: '0.12em', fontFamily: 'Barlow' }}>9-Box:</strong> <span style={{ marginLeft: '6px' }}>{(viewReview.nine_box_placement || '—').replace('_', ' ')}</span></div>)}
                {viewReview.manager_comments && <div style={{ gridColumn: '1 / -1' }}><strong style={{ color: '#525252', textTransform: 'uppercase', fontSize: '10px', letterSpacing: '0.12em', fontFamily: 'Barlow' }}>Manager Comments:</strong><p style={{ marginTop: '4px' }}>{viewReview.manager_comments}</p></div>}
                {viewReview.employee_comments && <div style={{ gridColumn: '1 / -1' }}><strong style={{ color: '#525252', textTransform: 'uppercase', fontSize: '10px', letterSpacing: '0.12em', fontFamily: 'Barlow' }}>Employee Comments:</strong><p style={{ marginTop: '4px' }}>{viewReview.employee_comments}</p></div>}
              </div>

              <div style={{ marginTop: '32px', paddingTop: '12px', borderTop: '1px solid rgba(25,25,25,0.08)', fontSize: '10px', color: '#9CA3AF', textAlign: 'center' }}>
                Generated from Solvit People Platform · {new Date().toLocaleDateString('en-GB')} · Confidential
              </div>
            </div>
          </div>
        </div>
      )}

      {deleting.length>0&&<DeleteReviewDialog reviews={deleting} onClose={()=>setDeleting([])} onDeleted={async()=>{setDeleting([]);await load();await notifications?.refresh?.();}}/>}
      {showCreate === 'legacy' && <CreateReviewDialog probationOnly employees={employees} onClose={() => setShowCreate(false)} onCreated={async () => { setShowCreate(false); await load(); }} />}

    </div>
  );
}
