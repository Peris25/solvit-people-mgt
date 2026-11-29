import PasswordInput from '../components/PasswordInput';
import React, { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import * as api from '../services/api';

const inputStyle = { width: '100%', boxSizing: 'border-box', padding: '12px', margin: '6px 0 18px', border: '1px solid #aaa', fontSize: '14px' };
const buttonStyle = { width: '100%', padding: '12px', background: '#FF353F', color: '#fff', border: 0, fontWeight: 700, cursor: 'pointer' };
function RecoveryPage({ title, children }) {
  const navigate=useNavigate();
  return <main style={{ minHeight: '100vh', display: 'flex', justifyContent: 'center', alignItems: 'center', background: '#F5F5F5', fontFamily: 'Arial, Helvetica, sans-serif', padding: '20px', boxSizing: 'border-box' }}>
    <section style={{ width: '100%', maxWidth: '440px', background: '#fff', padding: '28px', border: '1px solid #ddd' }}>
      <img src="/solvit-logo.png" alt="Solvit" style={{ width: '120px', marginBottom: '20px' }} />
      <h1 style={{ fontSize: '26px', marginTop: 0 }}>{title}</h1>{children}
      <div style={{ marginTop: 16 }}><button type="button" onClick={() => navigate('/login')} style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', minHeight: 40, padding: '8px 14px', border: '1px solid #FF353F', borderRadius: 6, background: '#FF353F', color: '#fff', fontSize: 13, fontWeight: 600, cursor: 'pointer' }}>Back to sign in</button></div>
    </section>
  </main>;
}
const safeError = (error, fallback) => typeof error.response?.data?.detail === 'string' ? error.response.data.detail : fallback;

export function ForgotPassword() {
  const [email, setEmail] = useState('');
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const [cooldown,setCooldown]=useState(0),[retryAt,setRetryAt]=useState(0);
  useEffect(()=>{
    if(!retryAt){setCooldown(0);return undefined;}
    const update=()=>{const remaining=Math.max(0,Math.ceil((retryAt-Date.now())/1000));setCooldown(remaining);if(!remaining){setRetryAt(0);setError('');}};
    update();const timer=setInterval(update,1000);window.addEventListener('focus',update);
    return()=>{clearInterval(timer);window.removeEventListener('focus',update);};
  },[retryAt]);
  const [error, setError] = useState('');
  const submit = async event => {
    event.preventDefault(); if(busy||cooldown)return;setBusy(true); setError('');
    try {
      const response = await api.forgotPassword(email);
      if (!response.data?.message || response._serverError) throw new Error('Unavailable');
      setSent(true);
    } catch(failure) {
      if(failure?.response?.status===429){const retry=Number(failure.response.headers?.['retry-after']);const seconds=Number.isFinite(retry)&&retry>0?Math.min(900,Math.ceil(retry)):900;setCooldown(seconds);setRetryAt(Date.now()+seconds*1000);setError('Too many reset requests. Use the email from your most recent request, or wait before requesting another link.');}
      else setError('Could not confirm the reset request. Check your email first. Please retry or contact IT if needed.');
    }
    finally { setBusy(false); }
  };
  return <RecoveryPage title="Forgot password?">
    {sent && <p role="status">If an eligible account exists, a reset link will be sent to your work email. The link expires in 15 minutes. Check junk mail if it has not arrived. You can request another link below; only the most recently requested link works.</p>}
    <p>Enter the email you use to sign in. Up to three requests are allowed per email in a 15-minute window: the first request plus two resends.</p>
    <form onSubmit={submit}>
      <label htmlFor="recovery-email">Work email</label>
      <input id="recovery-email" type="email" autoComplete="email" required maxLength={254} value={email} onChange={event=>setEmail(event.target.value)} style={inputStyle} disabled={busy||sent}/>
      {error && <p role="alert">{error}</p>}
      {cooldown>0&&<p role="status">Try again in {Math.floor(cooldown/60)}m {cooldown%60}s. The countdown also applies if the shared office connection has reached its limit.</p>}
      <button disabled={busy||cooldown>0} type="submit" style={buttonStyle}>{busy?'Requesting...':cooldown>0?'Please wait before resending':sent?'Resend reset link':'Send reset link'}</button>
      {sent&&<button type="button" disabled={busy} onClick={()=>{setSent(false);setEmail('');setError('');}} style={{...buttonStyle,background:'#fff',color:'#191919',border:'1px solid #aaa',marginTop:12}}>Use a different email</button>}
    </form>
  </RecoveryPage>;
}

export function ResetPassword() {
  const [token, setToken] = useState(() => new URLSearchParams(window.location.hash.slice(1)).get('token') || '');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => { window.history.replaceState(null, '', window.location.pathname); }, []);
  const submit = async event => {
    event.preventDefault(); setError('');
    if (password !== confirmation) { setError('The passwords do not match.'); return; }
    setBusy(true);
    try {
      const response = await api.resetPassword(token, password);
      if (!response.data?.message || response._serverError) throw new Error('Unavailable');
      setDone(true); setToken('');
    } catch (failure) { setError(safeError(failure, 'Could not reset your password. Retry or request a new link.')); }
    finally { setBusy(false); setPassword(''); setConfirmation(''); }
  };
  return <RecoveryPage title="Choose a new password">
    {done ? <p role="status">Password updated. Sign in again using your new password. Previous sessions have ended.</p> : !token ? <p role="alert">This reset link is missing or invalid. <Link to="/forgot-password">Request a new link</Link>.</p> : <>
      <p>Use at least 12 characters and choose a password you have not used before. This does not change your account permissions or MFA requirements.</p>
      <form onSubmit={submit}>
        <label htmlFor="recovery-password">New password</label>
        <PasswordInput id="recovery-password" type="password" autoComplete="new-password" required minLength={12} maxLength={72} value={password} onChange={event => setPassword(event.target.value)} style={inputStyle} disabled={busy} />
        <label htmlFor="recovery-confirmation">Confirm new password</label>
        <PasswordInput id="recovery-confirmation" type="password" autoComplete="new-password" required minLength={12} maxLength={72} value={confirmation} onChange={event => setConfirmation(event.target.value)} style={inputStyle} disabled={busy} />
        {error && <p role="alert">{error}</p>}
        <button type="submit" disabled={busy} style={buttonStyle}>{busy ? 'Updating...' : 'Reset password'}</button>
      </form>
    </>}
  </RecoveryPage>;
}
