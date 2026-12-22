import React, { useState } from 'react';
import AuthShell from './AuthShell.jsx';
import { loginRoles } from './roles.js';
import { Field, PasswordField } from './fields.jsx';
import { IconMail, IconLock } from './icons.jsx';

export default function LoginPage({login,setLogin,onSubmit,sendCode,sending,reset,busy,message}) {
  const [remember,rememberEmail]=useState(!!localStorage.credenceEmail)
  function submit(e){
    if(remember)localStorage.credenceEmail=login.email
    else localStorage.removeItem('credenceEmail')
    onSubmit(e)
  }
  const change=k=>e=>setLogin({...login,[k]:e.target.value})
  return <AuthShell topAction={<a className="top-pill" href="#/register">Register</a>}>
    <section className="login-card">
      <h2 className="card-heading">Welcome back</h2>
      <p className="card-sub">Sign in to your Credence account</p>
      <RoleNotes role={login.role} setRole={role=>setLogin({...login,role})}/>
      <button type="button" className="link-btn staff" aria-pressed={!login.role} onClick={()=>setLogin({...login,role:''})}>Automatic role / Admin / Auditor</button>
      <form className="login-form" onSubmit={submit}>
        <Field icon={IconMail}><input type="email" name="email" required value={login.email} onChange={change('email')} placeholder="Email address" aria-label="Email address" autoComplete="username"/></Field>
        <PasswordField name="password" icon={IconLock} value={login.password} onChange={change('password')} placeholder="Password" label="Password" autoComplete="current-password"/>
        <Field icon={IconLock}><input name="code" aria-label="Authenticator code" autoComplete="one-time-code" maxLength={16} placeholder="Authenticator or recovery code"/></Field>
        <button type="button" className="link-btn" disabled={busy} onClick={()=>sendCode(login.email)}>{sending?'Sending...':'Send code for first setup'}</button>
        <div className="remember-row">
          <label className="check"><input type="checkbox" checked={remember} onChange={e=>rememberEmail(e.target.checked)}/>Remember email</label>
          <button type="button" className="link-btn" onClick={reset}>Forgot password?</button>
        </div>
        {message}
        <button disabled={busy} className="primary login-submit" type="submit">Sign in securely</button>
        <a href="#/register" className="link-btn">Create demo profile</a>
      </form>
    </section>
  </AuthShell>
}

export function RoleNotes({ role, setRole }) {
  return (
    <div className="role-buttons" role="radiogroup" aria-label="Continue as">
      {loginRoles.map(r => (
        <button key={r.id} type="button" role="radio" aria-checked={role === r.id}
          className={`role-note ${r.cls}${role === r.id ? ' active' : ''}`} onClick={() => setRole(r.id)}>
          <span className="note-wind" aria-hidden="true"><i /><i /><i /></span>
          <span className="note-face">
            <span className="note-corner tl" aria-hidden="true">&#8377;</span>
            <span className="note-corner br" aria-hidden="true">&#8377;</span>
            <span className="note-coin" aria-hidden="true">&#8377;</span>
            <b>{r.label}</b>
          </span>
          <span className="note-check" aria-hidden="true">✓</span>
        </button>
      ))}
    </div>
  );
}
