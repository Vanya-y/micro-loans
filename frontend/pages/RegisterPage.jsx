import React,{useState} from 'react'
import AuthShell from './AuthShell'
import {RoleNotes} from './LoginPage'
import {Field,PasswordField} from './fields'
import {IconUser,IconMail,IconLock} from './icons'

export default function RegisterPage({onSubmit,sendCode,sending,message,busy,setError}){
  const [role,setRole]=useState('Borrower')
  const [fields,set]=useState({name:'',email:'',password:'',confirm:'',email_code:''})
  const bind=name=>({name,value:fields[name],onChange:e=>set({...fields,[name]:e.target.value})})
  function submit(e){
    e.preventDefault()
    const {confirm,...account}=fields
    if(account.password!==confirm)return setError('Passwords must match.')
    onSubmit(e,{...account,role:role.toLowerCase()})
  }
  return <AuthShell topAction={<a className="top-pill" href="#/login">Login</a>}>
    <section className="login-card login-card-wide">
      <h2 className="card-heading">Create your account</h2>
      <p className="card-sub">Verify your email and set up an authenticator. Lending requires a signed demo identity from the admin. Use synthetic details only.</p>
      <RoleNotes role={role} setRole={setRole}/>
      <form className="login-form" onSubmit={submit}>
        <Field icon={IconUser}><input {...bind('name')} maxLength={100} required placeholder="Display name" aria-label="Display name"/></Field>
        <Field icon={IconMail}><input {...bind('email')} type="email" required placeholder="Email address" aria-label="Email address" autoComplete="username"/></Field>
        <div className="field-row">
          <Field icon={IconLock}><input {...bind('email_code')} required pattern="[0-9]{8}" inputMode="numeric" placeholder="8-digit email code" aria-label="Email code"/></Field>
          <button type="button" className="link-btn" disabled={busy} onClick={()=>sendCode(fields.email)}>{sending?'Sending...':'Send email code'}</button>
        </div>
        <PasswordField {...bind('password')} icon={IconLock} minLength={12} placeholder="Password (12 to 64 characters)" label="Password" autoComplete="new-password"/>
        <PasswordField {...bind('confirm')} icon={IconLock} placeholder="Confirm password" label="Confirm password" autoComplete="new-password"/>
        <label className="check terms"><input name="consent" type="checkbox" required/>I will use synthetic data and simulated funds only.</label>
        {message}
        <button disabled={busy} className="primary auth-submit login-submit">Create demo account</button>
      </form>
    </section>
  </AuthShell>
}
