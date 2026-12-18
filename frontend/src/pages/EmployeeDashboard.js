import ReviewCompletionOverview from '../components/ReviewCompletionOverview';
/**
 * EmployeeDashboard — FTE personal action surface.
 * Shows only what is relevant to the individual: tasks, performance, leave, recognition.
 * Uses a horizontal top tab bar (no sidebar nav inside the page).
 */
import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import * as api from '../services/api';
import { Bell, ClipboardList, CalendarDays } from 'lucide-react';
import { DashboardAttention, DashboardMetric } from '../components/DashboardOverview';
import WorkspaceSkeleton from '../components/WorkspaceSkeleton';
import useMyTaskQueue from '../hooks/useMyTaskQueue';

const TABS = [
  { key: 'dashboard', label: 'My Dashboard' },
  { key: 'reviews',   label: 'My Reviews' },
  { key: 'dev',       label: 'My Development' },
  { key: 'recog',     label: 'My Recognition' },
  { key: 'leave',     label: 'Leave' },
];

const RATING_LABEL = (rating) => {
  if (!rating) return '—';
  if (typeof rating === 'string') return rating;
  return rating;
};
const scoreLabel = value => value != null && Number.isFinite(Number(value)) ? Number(value).toFixed(1) : '—';

export default function EmployeeDashboard() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [tab, setTab] = useState('dashboard');
  const taskQueue=useMyTaskQueue();
  const tasks=taskQueue.data?.items||[];
  const [reviews, setReviews] = useState([]);
  const [leaveBalance, setLeaveBalance] = useState(null);
  const [recognitions, setRecognitions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [home, setHome] = useState(null);
  const [error, setError] = useState('');
  const homeData = home?.accountId === user?.id ? home.data : null;

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      setLoading(true);
      setError(''); setHome(null);
      setReviews([]); setRecognitions([]); setLeaveBalance(null);
      try {
        const response = await api.getStaffHome();
        if (cancelled) return;
        if (!response.data?.employee) throw new Error('Home unavailable');
        const data = response.data;
        setHome({ accountId: user.id, data });
        setReviews(data.reviews || []);
        setLeaveBalance(data.leave_balance); setRecognitions(data.recognitions || []);
      } catch (_) {
        if (!cancelled) setError('Your Staff Home is unavailable. Please retry or ask HR to check your account link.');
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    if (user) load();
    return () => { cancelled = true; };
  }, [user]);

  const greeting = (() => {
    const h = Number(new Intl.DateTimeFormat('en-GB', { timeZone: 'Africa/Nairobi', hour: 'numeric', hourCycle: 'h23' }).format(new Date()));
    if (h < 12) return 'Good morning';
    if (h < 17) return 'Good afternoon';
    return 'Good evening';
  })();
  const firstName = homeData?.employee?.full_name || user?.full_name || 'Welcome';
  const links = homeData?.quick_links || [];

  const latestReview = reviews?.[0];
  const overdueTasks = tasks.filter(t => t.due_date && new Date(t.due_date) < new Date());
  const sortedTasks = [...tasks].sort((a, b) => {
    if (!a.due_date) return 1;
    if (!b.due_date) return -1;
    return new Date(a.due_date) - new Date(b.due_date);
  });
  const reviewActions = reviews.filter(review => review.can_self_assess);
  const annualAvailable = leaveBalance && Object.prototype.hasOwnProperty.call(leaveBalance, 'annual_available_to_request')
    ? leaveBalance.annual_available_to_request : leaveBalance?.annual_days_remaining;

  return (
    <div data-testid="employee-dashboard" className="dashboard-page" style={{ fontFamily: 'Arial, Helvetica, sans-serif', minHeight: '100vh' }}>
      {/* Top bar / greeting */}
      <div className="portal-welcome" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: '20px' }}>
        <div>
          <h1 data-testid="emp-greeting" style={{ fontSize: '28px', fontWeight: 900, letterSpacing: '-0.04em', margin: 0, color: '#191919' }}>
            {greeting}, {firstName}
          </h1>
          <p style={{ color: '#525252', fontSize: '12px', margin: '4px 0 0' }}>
            {new Date().toLocaleDateString('en-KE', { timeZone: 'Africa/Nairobi', weekday: 'long', day: '2-digit', month: 'long', year: 'numeric' })} · EAT
          </p>
          {homeData && <p data-testid="staff-role-department" style={{ color: '#525252', fontSize: '13px', marginTop: '8px' }}>
            {homeData.employee.role_title || 'Role not recorded'} · {homeData.employee.department || 'Department not recorded'}
          </p>}
        </div>
      </div>

      {/* Top tab bar */}
      <div data-testid="emp-tabs" style={{ display: 'flex', flexWrap: 'wrap', gap: '0', borderBottom: '1px solid rgba(25,25,25,0.08)', marginBottom: '24px' }}>
        {TABS.filter(t => t.key === 'dashboard' || (t.key === 'reviews' && homeData?.reviews != null) || (t.key === 'recog' && homeData?.recognitions != null) || (t.key === 'leave' && homeData?.pending_leave != null) || (t.key === 'dev' && links.some(l => l.path === '/lnd'))).map(t => (
          <button
            key={t.key}
            data-testid={`emp-tab-${t.key}`}
            onClick={() => setTab(t.key)}
            style={{
              padding: '12px 20px', background: 'none', border: 'none',
              borderBottom: tab === t.key ? '2px solid #FF353F' : '2px solid transparent',
              color: tab === t.key ? '#191919' : '#525252',
              fontSize: '13px', fontWeight: tab === t.key ? 700 : 500,
              cursor: 'pointer', fontFamily: 'Arial', letterSpacing: '-0.01em',
              transition: 'all 0.15s'
            }}
          >
            {t.label}
          </button>
        ))}
      </div>

      {error ? <div role="alert" style={{ padding: '24px', backgroundColor: '#FEE2E2', color: '#7F1D1D' }}>{error}<button onClick={() => window.location.reload()} style={{ marginLeft: '12px', minHeight: '44px' }}>Retry</button></div> : loading || !homeData ? (
        <WorkspaceSkeleton label="Loading your dashboard..." />
      ) : tab === 'dashboard' ? (
        <>
          <div className="dashboard-summary-grid" aria-label="My summary">
            <DashboardMetric label="Open tasks" value={taskQueue.count} sub={overdueTasks.length ? `${overdueTasks.length} overdue` : 'Your assigned work'} Icon={ClipboardList} onClick={() => navigate('/my-tasks')} />
            {links.some(link => link.path === '/leave') && <DashboardMetric label="Annual leave available" value={annualAvailable} unit="days" sub={annualAvailable == null ? 'Needs HR review' : 'Available to request'} Icon={CalendarDays} onClick={() => navigate('/leave')} />}
            <DashboardMetric label="Unread updates" value={homeData.unread_notifications} sub="In your notification centre" Icon={Bell} onClick={() => navigate('/notifications')} />
          </div>
          <DashboardAttention items={[
            { key: 'tasks', label: 'Tasks to complete', count: taskQueue.count, detail: overdueTasks.length ? `${overdueTasks.length} overdue · Open your task list` : 'Review your assigned tasks and deadlines', Icon: ClipboardList, urgent: overdueTasks.length > 0, onClick: () => navigate('/my-tasks') },
            ...(homeData.reviews == null ? [] : [{ key: 'review', label: 'Performance review to complete', count: reviewActions.length, detail: 'Your self-assessment is ready to open', onClick: () => navigate(reviewActions.length === 1 ? '/performance?review=' + encodeURIComponent(reviewActions[0].id) : '/performance') }]),
            { key: 'updates', label: 'Unread notifications', count: homeData.unread_notifications, detail: 'Check your latest updates and requests', Icon: Bell, onClick: () => navigate('/notifications') },
          ]} />
          {['hr_admin','hr_manager','general_manager'].includes(user?.role)&&<ReviewCompletionOverview key={user.id}/>}
          <nav className="dashboard-quick-links" aria-label="Staff quick links" style={{ display: 'flex', flexWrap: 'wrap', gap: '12px', marginBottom: '20px' }}>
            {links.map(link => <button key={link.path} onClick={() => navigate(link.path)} style={{ minHeight: '44px', padding: '10px 16px', background: '#191919', color: '#fff', border: 'none', cursor: 'pointer' }}>{link.label}</button>)}
          </nav>
          <div data-testid="staff-pending-leave" style={{ background: '#fff', border: '1px solid rgba(25,25,25,0.08)', padding: '20px', marginBottom: '20px' }}>
            <h2 style={{ fontSize: '14px', marginTop: 0 }}>Pending leave requests</h2>
            {homeData.pending_leave == null ? <p>Leave information is unavailable for this account.</p> : homeData.pending_leave.length === 0 ? <p>No pending leave requests.</p> : <>
              <p>{homeData.pending_leave.length} awaiting approval</p>
              {homeData.pending_leave.slice(0, 5).map(item => <div key={item.id} style={{ padding: '8px 0' }}>{item.leave_type || 'Leave'} · {item.start_date || 'Date not recorded'} — {item.end_date || 'Date not recorded'} · {(item.status || '').replace(/_/g, ' ')}</div>)}
            </>}
          </div>
          <div data-testid="staff-notifications" style={{ background: '#fff', border: '1px solid rgba(25,25,25,0.08)', padding: '20px', marginBottom: '20px' }}>
            <h2 style={{ fontSize: '14px', marginTop: 0 }}>Recent notifications <span style={{ color: '#FF353F' }}>({homeData.unread_notifications || 0} unread)</span></h2>
            <button onClick={() => navigate('/notifications')} style={{ minHeight: '44px', padding: '10px 16px', marginBottom: '12px', border: '1px solid #D9D9D9', background: '#fff', cursor: 'pointer' }}>Open Notification Centre</button>
            {(homeData.notifications || []).length === 0 ? <p>No notifications yet.</p> : homeData.notifications.slice(0, 3).map(item => <article key={item.id} style={{ padding: '10px 0', borderBottom: '1px solid #eee' }}>
              <strong>{item.title || 'Notification'}</strong>{!item.is_read && <span> · Unread</span>}
              {item.link&&<button onClick={async()=>{try{await api.markNotificationRead(item.id);navigate(item.link);}catch(_){navigate('/notifications');}}} style={{float:'right'}}>Open</button>}
              {item.created_at && <small>{new Date(item.created_at).toLocaleString('en-KE', { timeZone: 'Africa/Nairobi' })} EAT</small>}
            </article>)}
          </div>
          {reviews.filter(r => r.workflow_version === 1 && ['Draft', 'Self_Draft'].includes(r.status)).map(r => <section key={r.id} data-testid="staff-review-trigger" style={{ background: '#fff', borderLeft: '4px solid #FF353F', borderRadius: 12, padding: 20, marginBottom: 20 }}>
            <h2 style={{ marginTop: 0 }}>Your performance review is ready</h2>
            <p>{r.cycle_type?.replaceAll('_', ' ')} {r.cycle_year} · Submit by <strong>{r.self_due_on || 'Deadline awaiting HR confirmation'}</strong></p>
            <button onClick={() => navigate('/performance?review=' + encodeURIComponent(r.id))} style={{ minHeight: 44, padding: '10px 18px', background: '#d92336', color: '#fff', border: 0, borderRadius: 8 }}>Open performance review</button>
          </section>)}
          {/* Zone 1 — My Tasks */}
          <div data-testid="my-tasks-zone" style={{ backgroundColor: '#fff', border: '1px solid rgba(25,25,25,0.08)', marginBottom: '20px' }}>
            <div style={{ padding: '14px 20px', borderBottom: '1px solid rgba(25,25,25,0.08)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span style={{ fontSize: '12px', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.18em', color: '#191919' }}>My Tasks</span>
              {overdueTasks.length > 0 && <span style={{ fontSize: '11px', color: '#FF353F', fontWeight: 700 }}>{overdueTasks.length} overdue</span>}
            </div>
            {taskQueue.loading ? <p style={{padding:20}}>Loading your tasks…</p> : taskQueue.error||taskQueue.data?.errors?.length ? <p role="alert" style={{padding:20}}>Task information is unavailable or incomplete. <button onClick={taskQueue.reload}>Retry tasks</button></p> : tasks.length === 0 ? (
              <div data-testid="emp-no-tasks" style={{ padding: '32px 20px', textAlign: 'center', color: '#22C55E', fontWeight: 700 }}>
                ✓ You are up to date
              </div>
            ) : (
              <div>
                {sortedTasks.slice(0, 8).map(t => {
                  const overdue = t.due_date && new Date(t.due_date) < new Date();
                  return (
                    <div key={`${t.kind}-${t.id}`} data-testid={`emp-task-${t.id}`} style={{ padding: '12px 20px', borderBottom: '1px solid rgba(25,25,25,0.05)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '16px' }}>
                      <div style={{ flex: 1 }}>
                        <div style={{ fontSize: '13px', fontWeight: 600, color: '#191919' }}>{t.form_title || t.title || 'Form Task'}</div>
                        <div style={{ fontSize: '11px', color: overdue ? '#FF353F' : '#525252', marginTop: '3px' }}>
                          {t.form_id || t.module || ''} {t.due_date && `· Due ${new Date(t.due_date).toLocaleDateString('en-GB')}`}
                        </div>
                      </div>
                      {(t.kind === 'assigned' || t.kind === 'form' || t.path) && <button
                        onClick={() => navigate(t.path || '/my-tasks')}
                        style={{ padding: '6px 14px', backgroundColor: '#FF353F', color: '#fff', border: 'none', cursor: 'pointer', fontSize: '11px', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.1em', fontFamily: 'Arial' }}
                      >
                        Open
                      </button>}
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 280px), 1fr))', gap: '20px' }}>
            {/* Zone 2 — My Performance */}
            <div data-testid="my-performance-zone" style={{ backgroundColor: '#fff', border: '1px solid rgba(25,25,25,0.08)', padding: '20px 24px' }}>
              <div style={{ fontSize: '11px', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.2em', color: '#525252', marginBottom: '12px' }}>My Performance</div>
              {latestReview && latestReview.overall_score != null ? (
                <>
                  <div style={{ fontSize: '48px', fontWeight: 900, letterSpacing: '-0.05em', color: '#191919', lineHeight: 1 }}>
                    {scoreLabel(latestReview.overall_score)}
                  </div>
                  <div style={{ fontSize: '14px', fontWeight: 700, color: '#FF353F', marginTop: '4px' }}>
                    {RATING_LABEL(latestReview.rating)}
                  </div>
                  <div style={{ marginTop: '16px', display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '8px' }}>
                    {[
                      { l: 'Section A', v: latestReview.section_a_score },
                      { l: 'Section B', v: latestReview.section_b_score },
                      { l: 'Section C', v: latestReview.section_c_score },
                    ].map(s => (
                      <div key={s.l} style={{ padding: '8px', backgroundColor: '#F9FAFB' }}>
                        <div style={{ fontSize: '9px', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.15em', color: '#525252' }}>{s.l}</div>
                        <div style={{ fontSize: '16px', fontWeight: 900, color: '#191919' }}>{scoreLabel(s.v)}</div>
                      </div>
                    ))}
                  </div>
                  {latestReview.nine_box_placement && (
                    <div style={{ marginTop: '12px', fontSize: '11px', color: '#525252' }}>
                      9-Box · <strong style={{ color: '#191919' }}>{latestReview.nine_box_placement.replace(/_/g, ' ')}</strong>
                    </div>
                  )}
                </>
              ) : (
                <div style={{ fontSize: '13px', color: '#525252' }}>First review pending</div>
              )}
            </div>

            {/* Zone 3 — My Leave + My Recognition */}
            <div style={{ display: 'grid', gridTemplateRows: '1fr 1fr', gap: '20px' }}>
              <div data-testid="my-leave-zone" style={{ backgroundColor: '#fff', border: '1px solid rgba(25,25,25,0.08)', padding: '20px 24px' }}>
                <div style={{ fontSize: '11px', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.2em', color: '#525252', marginBottom: '8px' }}>My Leave</div>
                <div style={{ display: 'flex', gap: '24px', alignItems: 'flex-end' }}>
                  <div>
                    <div style={{ fontSize: '32px', fontWeight: 900, color: '#191919' }}>{leaveBalance && Object.prototype.hasOwnProperty.call(leaveBalance, 'annual_available_to_request') ? leaveBalance.annual_available_to_request ?? 'Needs HR review' : leaveBalance?.annual_days_remaining ?? '—'}</div>
                    <div style={{ fontSize: '10px', color: '#525252', textTransform: 'uppercase', letterSpacing: '0.15em' }}>Annual</div>
                  </div>
                  <div>
                    <div style={{ fontSize: '32px', fontWeight: 900, color: '#191919' }}>{leaveBalance?.sick_days_remaining ?? '—'}</div>
                    <div style={{ fontSize: '10px', color: '#525252', textTransform: 'uppercase', letterSpacing: '0.15em' }}>Sick</div>
                  </div>
                </div>
                {!leaveBalance && <p style={{ color: '#525252', fontSize: '12px' }}>Leave balance not available. Ask HR to check your leave information.</p>}
                {links.some(link => link.path === '/leave') && <button
                  data-testid="emp-request-leave-btn"
                  onClick={() => navigate('/leave')}
                  style={{ marginTop: '12px', padding: '8px 16px', backgroundColor: '#191919', color: '#fff', border: 'none', cursor: 'pointer', fontSize: '11px', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.1em' }}
                >Request Leave</button>}
              </div>

              <div data-testid="my-recog-zone" style={{ backgroundColor: '#fff', border: '1px solid rgba(25,25,25,0.08)', padding: '20px 24px' }}>
                <div style={{ fontSize: '11px', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.2em', color: '#525252', marginBottom: '8px' }}>My Recognition</div>
                {recognitions.length === 0 ? (
                  <div style={{ fontSize: '12px', color: '#9CA3AF' }}>No recognitions yet</div>
                ) : (
                  recognitions.slice(0, 3).map(r => (
                    <div key={r.id} style={{ padding: '6px 0', borderBottom: '1px solid rgba(25,25,25,0.05)', fontSize: '11px' }}>
                      <div style={{ fontWeight: 700, color: '#191919' }}>{r.recognition_type || r.values_demonstrated?.[0] || 'Recognition'}</div>
                      <div style={{ color: '#525252', fontSize: '10px' }}>
                        {r.nominator_name || r.is_anonymous ? 'Anonymous' : ''} · {r.created_at ? new Date(r.created_at).toLocaleDateString('en-GB') : ''}
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        </>
      ) : tab === 'reviews' ? (
        <div style={{ backgroundColor: '#fff', border: '1px solid rgba(25,25,25,0.08)', padding: '20px' }}>
          <div style={{ fontSize: '13px', fontWeight: 700, marginBottom: '12px' }}>My Review History</div>
          {reviews.length === 0 ? <div style={{ color: '#9CA3AF', fontSize: '12px' }}>No reviews yet</div> : reviews.map(r => (
            <div key={r.id} style={{ padding: '10px 0', borderBottom: '1px solid rgba(25,25,25,0.05)', display: 'flex', justifyContent: 'space-between' }}>
              <div>
                <div style={{ fontWeight: 700, fontSize: '13px' }}>{r.cycle_type?.replace('_', ' ')} {r.cycle_year}</div>
                <div style={{ fontSize: '11px', color: '#525252' }}>{r.status}</div>
                {r.self_due_on && <div>Self-assessment deadline: {r.self_due_on}</div>}
                <button onClick={() => navigate('/performance?review=' + encodeURIComponent(r.id))}>Open review</button>
              </div>
              <div style={{ textAlign: 'right' }}>
                <div style={{ fontWeight: 900, fontSize: '20px' }}>{scoreLabel(r.overall_score)}</div>
                <div style={{ fontSize: '10px', color: '#525252' }}>{r.rating || ''}</div>
              </div>
            </div>
          ))}
        </div>
      ) : tab === 'dev' ? (
        <div style={{ backgroundColor: '#fff', border: '1px solid rgba(25,25,25,0.08)', padding: '20px', textAlign: 'center' }}>
          <button onClick={() => navigate('/lnd')} style={{ padding: '12px 24px', backgroundColor: '#FF353F', color: '#fff', border: 'none', fontSize: '12px', fontWeight: 700, textTransform: 'uppercase', cursor: 'pointer' }}>Open Learning & Development</button>
        </div>
      ) : tab === 'recog' ? (
        <div style={{ backgroundColor: '#fff', border: '1px solid rgba(25,25,25,0.08)', padding: '20px' }}>
          <div style={{ fontSize: '13px', fontWeight: 700, marginBottom: '12px' }}>All Recognition</div>
          {recognitions.length === 0 ? <div style={{ color: '#9CA3AF', fontSize: '12px' }}>No recognitions yet</div> : recognitions.map(r => (
            <div key={r.id} style={{ padding: '10px 0', borderBottom: '1px solid rgba(25,25,25,0.05)' }}>
              <div style={{ fontWeight: 700 }}>{r.recognition_type}</div>
              <div style={{ fontSize: '11px', color: '#525252' }}>{r.specific_behaviour}</div>
            </div>
          ))}
        </div>
      ) : (
        <div style={{ backgroundColor: '#fff', border: '1px solid rgba(25,25,25,0.08)', padding: '20px', textAlign: 'center' }}>
          <button onClick={() => navigate('/leave')} style={{ padding: '12px 24px', backgroundColor: '#FF353F', color: '#fff', border: 'none', fontSize: '12px', fontWeight: 700, textTransform: 'uppercase', cursor: 'pointer' }}>Open Leave Management</button>
        </div>
      )}
    </div>
  );
}
