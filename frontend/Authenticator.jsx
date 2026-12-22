import React,{useState,useEffect} from 'react'

export function Enrollment({setup,codes,confirm,finish,cancel,busy,error}){
 return <main className="auth-form-wrap" style={{minHeight:'100vh'}}>
  <div className="auth-form">
   <div className="eyebrow">CREDENCE ACCOUNT SECURITY</div>
   {error&&<div className="alert error" role="alert">{error}</div>}
   {codes?<><h2>Save your recovery codes</h2>
    <p>Store these privately, away from your phone. Each code lets you set up a replacement authenticator once.</p>
    <pre style={{lineHeight:1.7,userSelect:'all'}}>{codes.join('\n')}</pre>
    <button className="primary auth-submit" disabled={busy} onClick={finish}>I saved my codes</button>
   </>:<><h2>Set up your authenticator</h2>
    <p>Scan this private QR code with Google Authenticator or Microsoft Authenticator within 10 minutes.</p>
    <img width="230" style={{maxWidth:'100%'}} src={'data:image/png;base64,'+setup.qr} alt="Authenticator setup QR code"/>
    <details><summary>Manual setup key</summary><code style={{overflowWrap:'anywhere'}}>{setup.secret}</code></details>
    <form onSubmit={confirm}>
     <label>Six-digit authenticator code<input name="code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" required maxLength="6"/></label>
     <button className="primary auth-submit" disabled={busy}>Verify and sign in</button>
    </form>
    <button className="text-btn" onClick={cancel} disabled={busy}>Back to sign in</button>
   </>}
  </div>
 </main>
}

export default function Authenticator({api}){
 const [status,setStatus]=useState(null)
 useEffect(()=>{api('/auth/authenticator').then(setStatus).catch(()=>setStatus(null))},[])
 return <details className="panel mfa">
  <summary>Authenticator app <span className="tag green">Required</span></summary>
  <p>Use a fresh six-digit code each time you sign in. To replace your phone, enter a recovery code at sign-in and scan the new QR code.</p>
  {status&&<p>{status.remaining} recovery codes remaining</p>}
 </details>
}
