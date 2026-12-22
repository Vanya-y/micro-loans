import React,{useEffect,useState} from 'react'
const hex=b=>Array.from(new Uint8Array(b),x=>x.toString(16).padStart(2,'0')).join('')
const money=v=>Number(v).toLocaleString('en-IN',{style:'currency',currency:'INR'})
export async function download(api,path,name){
 const link=document.createElement('a')
 link.download=name
 link.href=URL.createObjectURL(await api(path))
 link.click()
 setTimeout(()=>URL.revokeObjectURL(link.href),30000)
}
export function Agreement({loan,role,api,run,post,refresh}){
 const a=loan.agreement, base='/loans/'+loan.id
 const canSign=loan.status==='APPROVED'&&((role==='lender'&&a?.state==='DRAFT')||(role==='borrower'&&a?.state==='OFFERED'))
 const sign=()=>run(async()=>{
  const pdf=await api(base+'/agreement')
  const digest=hex(await crypto.subtle.digest('SHA-256',await pdf.arrayBuffer()))
  if(digest!==a.sha256)throw Error('Document changed. Signature cancelled.')
  const pair=await crypto.subtle.generateKey({name:'ECDSA',namedCurve:'P-256'},false,['sign','verify'])
  const key=hex(await crypto.subtle.exportKey('raw',pair.publicKey))
  const text=['Credence','v1',loan.id,role,a.terms[role],digest].join('/')
  const signature=hex(await crypto.subtle.sign({name:'ECDSA',hash:'SHA-256'},pair.privateKey,new TextEncoder().encode(text)))
  await api(base+'/agreement/sign',{key,signature,digest})
  await refresh()
  return 'Signature recorded.'
 })
 const file=(path,title)=><button className="outline" onClick={()=>run(()=>download(api,base+'/'+path,path+'-'+loan.id+'.pdf'))}>{title}</button>
 return <section className="panel agreement"><h3>Loan agreement</h3>
 {a?<><p>{a.state} / {money(a.terms.principal)} at {a.terms.rate}% for {a.terms.months} months</p>
 <b>EMI {money(a.terms.emi)} / Total {money(a.terms.total)}</b>
 <p>Principal {money(a.terms.principal)} / Scheduled interest {money(a.terms.total-a.terms.principal)}</p>
 <p>First payment one month after funding. A payment 90 days overdue defaults the loan.</p>
 <details><summary>Monthly installments and proof</summary>
 {a.terms.schedule.map((v,i)=><div className="row" key={i}>Month {i+1}<b>{money(v)}</b></div>)}
 <code>SHA-256 {a.sha256}</code><code>CID {a.cid}</code>
 {['lender','borrower'].map(r=>a[r]&&<div key={r}>{r} signed {new Date(a[r].time).toLocaleString()}<code>{a[r].signature}</code></div>)}
 {a.receipt_cid&&<code>Signed receipt CID {a.receipt_cid}</code>}</details>
 {role!=='auditor'&&file('agreement','Download agreement PDF')}
 {canSign&&<><button className="primary" onClick={sign}>{role==='lender'?'Sign and offer terms':'Accept and sign'}</button>
 {role==='borrower'&&<button className="outline" onClick={()=>{if(confirm('Decline these terms and cancel this loan?'))post(base+'/agreement/sign',{decline:true,digest:a.sha256})}}>Decline terms</button>}</>}
 </>:loan.status==='APPROVED'&&role==='lender'?<button className="outline" onClick={()=>post(base+'/agreement/prepare',{})}>Prepare agreement</button>:<p>No agreement issued.</p>}
 {loan.status==='CLOSED'&&file('certificate','Closure certificate')}
 {['admin','auditor'].includes(role)&&file('audit','Download audit report')}
 </section>
}
export function Credential({proof,api,run}){
 const [result,set]=useState('')
 const check=alter=>run(async()=>{
  const s=proof.signature
  const signature=alter?(s[0]==='0'?'1':'0')+s.slice(1):s
  const response=await api('/identity/check',{signature})
  set((alter?'Modified copy':'Original proof')+(response.valid?' verified':' rejected'))
 })
 return <details className="panel agreement"><summary>Identity certificate / {proof.valid?'Verified':proof.credential?.revoked?'Revoked':'Pending'}</summary>
 {proof.credential&&<p>Expires {new Date(proof.credential.expires*1000).toLocaleDateString()}</p>}
 <code>Issuer public key {proof.issuer}</code><code>{proof.payload}</code>
 {proof.signature&&<><code>Signature {proof.signature}</code><button className="outline" onClick={()=>check(false)}>Check proof</button>
 <button className="outline" onClick={()=>check(true)}>Test modified proof</button><p>{result}</p></>}</details>
}
export function UsersPanel({rows,post}){
 return <section className="panel"><h3>Borrower and lender credentials</h3>
 {rows.map(u=><div className="row installment" key={u.id}><div>#{u.id} / {u.role} / {u.name}<small>{u.email}</small></div>
 {u.issued?<><b>{u.verified?'Verified':'Signed'}</b><button className="outline" onClick={()=>{if(confirm('Revoke this identity proof?'))post('/identity/'+u.id+'/revoke',{})}}>Revoke</button></>:
 <form onSubmit={e=>{e.preventDefault();const reference=e.currentTarget.elements.reference.value;post('/identity/'+u.id+'/issue',reference?{reference}:{})}}>
 <input aria-label="Synthetic identity reference" name="reference" required placeholder="DEMO-1234"/>
 <button className="primary">Issue proof</button></form>}</div>)}</section>
}
export function Alerts({api,rows}){
 const [alerts,set]=useState([])
 useEffect(()=>{api('/notifications').then(set).catch(()=>set([]))},[rows])
 return alerts.length?<section className="panel agreement"><h3>Repayment reminders</h3>{alerts.map((r,i)=><p key={i}>Loan #{r.loan} / {money(r.amount)} / {r.days<0?'Overdue':'Due'} {r.due}</p>)}</section>:null
}
export function Reset({api,close}){
 const [email,set]=useState(''),[message,show]=useState('')
 async function action(fn){try{await fn()}catch(err){show(err.message)}}
 return <main className="auth-form-wrap" style={{minHeight:'100vh'}}><div className="auth-form">
 <h2>Reset password</h2><p>Confirm your email and a fresh code from the registered phone.</p>
 <form onSubmit={e=>{e.preventDefault();const fields=Object.fromEntries(new FormData(e.currentTarget));action(async()=>{await api('/auth/reset',fields);close()})}}>
 <label>Email<input name="email" type="email" required value={email} onChange={e=>set(e.target.value)}/></label>
 <button className="outline" type="button" onClick={()=>action(async()=>{await api('/auth/reset-code',{email});show('Check the mailbox for an enrolled account.')})}>Send reset code</button>
 <label>Email verification code<input name="code" pattern="[0-9]{8}" required/></label>
 <label>Authenticator code<input name="otp" pattern="[0-9]{6}" required/></label>
 <label>New password<input type="password" name="password" required minLength="12" maxLength="64"/></label>
 <p>{message}</p><button className="primary">Update password</button><button className="text-btn" type="button" onClick={close}>Back to login</button></form></div></main>
}
