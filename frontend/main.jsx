import LoginPage from './pages/LoginPage'
import RegisterPage from './pages/RegisterPage'
import {Agreement,Credential,UsersPanel,Reset,Alerts,download} from './Lifecycle'
import Authenticator,{Enrollment} from './Authenticator'
import {Products,Terms,Workflow} from './Review'
import React,{useState,useEffect} from 'react'
import {createRoot} from 'react-dom/client'
import {ArrowDownToLine,Clock3,FileText,Users} from 'lucide-react'
import { Activity, ArrowUpRight, BadgeCheck, Banknote, Blocks, BriefcaseBusiness, Check, CircleAlert, ClipboardList, FileCheck2, Fingerprint, Gauge, Landmark, LayoutDashboard, LogOut, Menu, Plus, RefreshCw, Shield, ShieldCheck, Sparkles, Wallet, X } from 'lucide-react'
import '@fontsource-variable/manrope/index.css'
import './style.css'
import './credence.css'

const money=n=>Number(n).toLocaleString('en-IN',{style:'currency',currency:'INR',minimumFractionDigits:Number.isInteger(+n)?0:2,maximumFractionDigits:2})
const label=s=>s==='RISK_ASSESSED'?'Awaiting decision':s.replaceAll('_',' ').toLowerCase().replace(/^./,c=>c.toUpperCase())
const form=e=>Object.fromEntries(new FormData(e.currentTarget))
const date=s=>new Date(s).toLocaleDateString('en-GB',{day:'numeric',month:'short',year:'numeric'})
async function api(path,body,method=body===undefined?'GET':'POST'){
 const headers={}, token=sessionStorage.token
 if(token) headers.Authorization='Bearer '+token
 if(body instanceof File) headers['Content-Type']='application/octet-stream'
 else if(body!==undefined && !(body instanceof URLSearchParams)){headers['Content-Type']='application/json'; body=JSON.stringify(body)}
 const r=await fetch(path,{method,headers,body})
 if(r.ok && /octet-stream|application\/pdf/.test(r.headers.get('Content-Type'))) return r.blob()
 const d=await r.json().catch(()=>({detail:'Server error. Please retry.'}))
 if(!r.ok){
  if(r.status===401 && token){sessionStorage.removeItem('token');location.reload()}
  throw Error(Array.isArray(d.detail)?d.detail.map(x=>x.loc.at(-1)+' '+x.msg).join(', '):typeof d.detail==='string'?d.detail:JSON.stringify(d.detail))
 }
 return d
}
const riskTone = v => String(v||'pending').toLowerCase().includes('low') ? 'green' : String(v||'').toLowerCase().includes('high') ? 'red' : 'amber'
const initials = s => (s||'User').split(' ').map(x=>x[0]).join('').slice(0,2).toUpperCase()
function Auth({login,setLogin,onSubmit,busy,error,register,setError}){
 const [reset,setReset]=useState(false)
 const [sent,setSent]=useState('')
 const [sending,setSending]=useState(false)
 if(reset)return <Reset api={api} close={()=>{setReset(false);setLogin({email:'',password:''})}}/>
 async function sendCode(email){
   if(sending||busy)return
   setError('');setSent('')
   if(!email.trim())return setError('Enter your email address first.')
   setSending(true)
   try{
     await api('/auth/email-code',{email})
     setSent(email.toLowerCase().endsWith('.test')||email.toLowerCase().endsWith('@local.demo')
       ?'Code sent. Check the private demo mailbox within 10 minutes.'
       :'Check your inbox and spam folder for the eight-digit code. It expires in 10 minutes.')
   }catch(e){setError(e.message)}
   finally{setSending(false)}
 }
 const Page=register?RegisterPage:LoginPage
 const message=error?<p className="login-error" role="alert">{error}</p>:sent&&<p className="login-success" role="status">{sent}</p>
 return <Page {...{login,setLogin,onSubmit,busy:busy||sending,message,setError,sendCode,sending}} reset={()=>setReset(true)}/>
}

const sections=['AI assessment','Documents','Repayments','Loan passport']
function eligible(rows,target){
 return target==='Repayments'?rows.filter(a=>a.loan_id&&a.status!=='REJECTED'):rows
}

function LoanTable({loans,onSelect}){
 if(!loans?.length)return <div className="empty"><div className="empty-icon"><ClipboardList/></div><b>No loan records found</b><span>New applications will appear here once submitted.</span></div>
 return <div className="table-wrap"><table><thead><tr><th>APPLICATION</th><th>REQUESTED</th><th>AI RISK</th><th>STATUS</th><th>SUBMITTED</th><th/></tr></thead><tbody>{loans.map(l=><tr key={l.id}><td><b>LN-{String(l.id)}</b><small>{l.purpose||l.loan_purpose||'Personal credit'}</small></td><td className="amount">{money(l.amount||l.requested_amount)}</td><td><span className={`tag ${riskTone(l.risk?.risk_band)}`}>{l.risk?.risk_band||'Pending'}</span></td><td><span className={`status ${String(l.status||'pending').toLowerCase()}`}>{label(l.status)}</span></td><td>{date(l.created_at||l.submitted_at)}</td><td><button aria-label={"Open application "+l.id} className="row-open" onClick={()=>onSelect(l)}><ArrowUpRight size={16}/></button></td></tr>)}</tbody></table></div>
}

function Application({submit,products,run}){
 const [preview,show]=useState(null)
 const [choice,select]=useState('')
 const product=products.find(p=>String(p.id)===choice)
 const [amount,A]=useState(12000),[months,N]=useState(6)
 const rate=Number(product?.annual_rate||12)/1200, emi=+amount*rate/(1-(1+rate)**(-Math.max(1,+months)))
 
 const fields=[['amount','Loan amount (₹)',12000,1,1000000],['tenure_months','Term (months)',6,1,60],['monthly_income','Monthly income (₹)',30000,1,1e7],['monthly_debt','External monthly debt payments (₹)',4000,0,1e7],['employment_years','Employment (years)',2.5,0,60,.1],['bill_payment_rate','Bills paid on time (%)',92,0,100,.1],['topup_regularity','Regular mobile top-ups (%)',85,0,100,.1],['savings_ratio','Income saved (%)',12,0,100,.1]]
 return <div className="form-layout"><div className="panel form-panel"><div className="panel-head"><h3>Loan request</h3><Banknote/></div><form onInput={e=>{show(null);if(e.target.name==='amount')A(e.target.value);if(e.target.name==='tenure_months')N(e.target.value)}} onSubmit={e=>{e.preventDefault();const {purpose,amount,tenure_months,...profile}=form(e)
 if(!profile.attestation)delete profile.attestation
 for(const k of ['bill_payment_rate','topup_regularity','savings_ratio'])profile[k]=(+profile[k]/100).toFixed(3)
 const application={purpose,amount,tenure_months,product_id:product?.id,product_version:product?.version}
 if(e.nativeEvent.submitter?.value==='preview'){
   run(async()=>show(await api('/applications/preview',{profile,application})))
 }else submit(profile,application)}}>
 <p>Edit the synthetic example below. Submitting also updates your financial profile.</p>
 <label>Loan product<select aria-label="Loan product" value={choice} onChange={e=>select(e.target.value)}>
 <option value="">Custom request · lender sets rate</option>{products.map(p=><option key={p.id} value={p.id}>{p.name} · {p.annual_rate}%</option>)}</select></label>
 <Terms product={product}/>
 <label>Previous loan repayment history<select name="repayment_history" defaultValue="none">
 <option value="none">No previous loan history</option><option value="on_time">All payments on time</option><option value="late">Late payments</option><option value="missed">Missed payments</option></select></label>
 <label>Purpose<input name="purpose" required maxLength="255" defaultValue="Shop inventory"/></label>
 <label>Issuer profile signature (if provided)<input name="attestation" maxLength="128"/></label><div className="fields">{fields.map(([key,title,v,min,max,step])=><label key={key}>{title}<input name={key} type="number" min={(key==='amount'?product?.min_amount:key==='tenure_months'?product?.min_months:null)??min}
 max={(key==='amount'?product?.max_amount:key==='tenure_months'?product?.max_months:null)??max} step={step||1} defaultValue={v} required/></label>)}</div>
 <button className="outline" type="submit" value="preview">Preview AI assessment</button>
 {preview&&<section className="box" role="status"><h3>Unsaved risk estimate</h3>
 <b>{preview.risk_band} risk / {(+preview.risk_score*100).toFixed(2)}% estimated default probability</b>
 <p>{preview.model_version} / {label(preview.recommendation)}</p>
 <p>EMI {money(preview.financials.emi)} / FOIR {(preview.financials.foir*100).toFixed(1)}%</p>
 {preview.explanation.map(f=><p key={f.feature}>{f.text}</p>)}</section>}
 <button className="primary">Submit for risk assessment <ArrowUpRight size={16}/></button></form></div>
 <div className="panel side-info"><div className="side-info-icon"><Gauge/></div><span className="eyebrow">ESTIMATED REPAYMENT</span>
 <h2 className="big-number">{money(emi)}<small>/ month</small></h2>
 <p>{product?'Product rate '+product.annual_rate+'%':'Sample 12% annual rate'}</p>
 <Line name="Principal" value={money(amount)}/><Line name="Total repayment" value={money(emi*months)}/><Line name="Interest" value={money(emi*months-amount)}/>
 <div className="tip">{product?'The selected rate is fixed at submission.':'The lender sets the final rate.'} The repayment schedule appears after disbursement.</div><h3>What happens next?</h3><ol><li><b>Application logged</b><span>Your request receives a unique record.</span></li><li><b>AI risk assessment</b><span>The trained model returns a category and influential factors.</span></li><li><b>Lender review</b><span>A lender records a decision and reason.</span></li><li><b>Contract workflow</b><span>Disbursement and repayment rules are checked.</span></li></ol></div></div>
}
function EvidenceRequest({app,events,post,isReviewer}){
 if(app.status!=='RISK_ASSESSED')return null
 const last=events.findLast(e=>['INFO_REQUESTED','DOCUMENT_ADDED'].includes(e.event_type))
 const categories={income:'income summary',repayment:'repayment history',purpose:'loan purpose statement'}
 if(last?.event_type==='INFO_REQUESTED'){
   let category
   try{category=JSON.parse(last.payload).category}catch{return <p>Unreadable request. Verify ledger integrity.</p>}
   return <section className="panel"><h3>Supporting evidence requested</h3>
    <p>Requested sample / {categories[category]||'supporting evidence'}</p>
    <small>The borrower can upload a synthetic file in Documents. The next upload is available for lender review.</small></section>
 }
 if(!isReviewer)return null
 return <section className="panel"><h3>Request information</h3>
   <form onSubmit={e=>{e.preventDefault();post('/applications/'+app.id+'/request-info',form(e))}}>
     <label>Sample evidence<select name="category">{Object.entries(categories).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
     <button className="outline">Request info</button>
   </form></section>
}
function Decision({save,terms}){
 const [approve,set]=useState(true)
 return <section className="panel"><h3><Landmark/> Lender decision</h3><form onSubmit={e=>{e.preventDefault();save({note:form(e).note,annual_rate:form(e).annual_rate,approve})}}>
 <label>Decision<select name="decision" value={String(approve)} onChange={e=>set(e.target.value==='true')}><option value="true">Approve</option><option value="false">Reject</option></select></label>
 {approve&&<label>Annual interest (%)<input required type="number" name="annual_rate" min=".01" max="60" step=".01" readOnly={!!terms} defaultValue={terms?.annual_rate||12}/></label>}
 <label>Reason<textarea required name="note" maxLength="255" placeholder="Explain your decision to the borrower"/></label>
 <button className="primary full top-gap">{approve?'Approve loan':'Reject application'}</button></form></section>
}
function Schedule({loan:l,role,post,balance,verified}){
 const b=l.breakdown, quote=b.quote
 const settled=l.schedule.some(x=>x.status==='SETTLED')
 const next=l.schedule.find(x=>x.status==='PENDING')
 const paid=l.schedule.filter(x=>['PAID','LATE'].includes(x.status)).length
 const canFund=l.agreement?.state==='ACCEPTED'&&l.status==='APPROVED'&&role==='lender'&&verified
 const canPay=next&&['FUNDED','REPAYING'].includes(l.status)&&role==='borrower'
 const due=canFund?l.principal:next?.amount_due
 return <section className="panel"><h3><Wallet/> {l.status==='REJECTED'?'Decision':'Loan & repayments'}</h3>
 {l.decision_note&&<p>Decision reason · {l.decision_note}</p>}
 {l.status!=='REJECTED'&&<><p>{l.annual_rate}% annual interest · {money(l.emi_amount)} monthly</p>
 <div className="allocation">
 <Line name={l.disbursed_at?'Principal disbursed':'Principal to disburse'} value={money(l.principal)}/>
 <Line name="Scheduled interest" value={money(b.scheduled_interest)}/>
 <Line name="Original total" value={money(+l.principal + +b.scheduled_interest)}/>
 <small>Only the principal moves from lender to borrower at disbursement.</small>
 </div>
 {l.schedule.length>0&&<>
 <div className="allocation">
 <h3>{settled?'Closed early':role==='lender'?'Payments received':'Payments made'}</h3>
 <Line name="Principal repaid" value={money(b.principal_paid)}/>
 <Line name="Interest paid" value={money(b.interest_paid)}/>
 {settled&&<><Line name="Early closure fee" value={money(b.fees)}/><Line name="Interest waived" value={money(b.waived)}/></>}
 <Line name="Total paid" value={money(+b.principal_paid + +b.interest_paid + +b.fees)}/>
 <Line name="Outstanding principal" value={money(b.outstanding)}/>
 </div>
 <div className="row"><strong>{settled?paid+' EMIs + full payoff':paid+' of '+l.schedule.length+' paid'}</strong><span>{money(l.amount_remaining)} left</span></div>
 <progress max={l.schedule.length} value={settled?l.schedule.length:paid}/>
 <details><summary>Installment schedule</summary>
 {settled&&<small>Settled rows show how one early payment was allocated. Dates are the original due dates.</small>}
 {l.schedule.map(x=><div className="allocation" key={x.installment_no}>
 <Line name={'#'+x.installment_no+' / '+date(x.due_date)+' / '+label(x.status)} value={money(x.amount_due)}/>
 <Line name="Principal" value={money(x.principal)}/><Line name="Interest" value={money(x.interest)}/>
 {+x.fee>0&&<Line name="Closure fee" value={money(x.fee)}/>}
 {x.status!=='SETTLED'&&<Line name="Principal after EMI" value={money(x.balance)}/>}
 </div>)}</details>
 {next&&canPay&&<p>Next EMI includes {money(next.principal)} principal and {money(next.interest)} interest.</p>}
 </>}
 {(canPay||canFund)&&<><button className="primary full top-gap" disabled={+balance<+due} onClick={()=>post('/loans/'+l.id+(canFund?'/disburse':'/repay'),canFund?{}:{amount:due})}>{canFund?'Disburse':'Pay installment'} · {money(due)}</button>
 {+balance<+due&&<p>Insufficient funds. Add demo money to your wallet first.</p>}</>}
 {quote?<div className="allocation payoff">
   <h3>Early closure</h3>
   <Line name="Remaining principal" value={money(quote.principal)}/>
   <Line name={b.percent+'% closure fee'} value={money(quote.fee)}/>
   <Line name="Future interest waived" value={money(quote.waived)}/>
   <Line name="Payoff today" value={money(quote.amount)}/>
   <p>{+quote.amount>+l.amount_remaining?'Closing now costs '+money(quote.amount-l.amount_remaining)+' more than the remaining EMIs.':'Savings compared with remaining EMIs / '+money(l.amount_remaining-quote.amount)}</p>
   {role==='borrower'&&<>
   <button className="primary full" disabled={+balance<+quote.amount} onClick={()=>{
     if(confirm('Close loan #'+l.id+' now? Pay '+money(quote.principal)+' principal plus '+money(quote.fee)+' fee ('+b.percent+'%). Total '+money(quote.amount)+'. No further EMIs.'))
       post('/loans/'+l.id+'/payoff',{amount:quote.amount,paid_count:quote.paid_count})
   }}>Pay in full and close</button>
   {+balance<+quote.amount&&<p>Add {money(quote.amount-balance)} to your wallet to close early.</p>}
   </>}
 </div>:['APPROVED','FUNDED','REPAYING'].includes(l.status)&&l.tenure_months>1&&<p>After one EMI, pay the remaining principal plus a {b.percent}% fee to close early. Clear any due installments first. Future interest is waived.</p>}
</>}</section>
}
function Documents({items,upload,run,auditor}){
 const [checks,update]=useState({})
 return <section className="panel"><h3><FileText/> Documents</h3><p>Local IPFS storage · Synthetic files only · 2 MB max</p>
 {upload&&<label className="file upload-area">Upload document<input type="file" onChange={e=>{const file=e.target.files[0];if(file)upload(file);e.target.value=''}}/></label>}
 {!items.length&&<small>No documents uploaded.</small>}
 {items.map(d=><div className="document" key={d.document_id}><div className="row"><b>Document #{d.document_id}</b>{!auditor&&<button className="link" onClick={()=>run(async()=>{
 const blob=await api('/documents/'+d.document_id),a=document.createElement('a')
 a.href=URL.createObjectURL(blob);a.download='document-'+d.document_id+'.bin';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000)
 })}><ArrowDownToLine/> Retrieve</button>}</div>
 <button className="outline" onClick={()=>run(async()=>{
   const verdict=await api('/documents/'+d.document_id+'/integrity')
   update(old=>({...old,[d.document_id]:verdict}))
 })}>Verify stored hash</button>
 {checks[d.document_id]&&<div className={checks[d.document_id].valid?'verified-banner':'danger'}>{checks[d.document_id].valid?'IPFS bytes match ledger':'Document mismatch'}<code>{checks[d.document_id].actual}</code></div>}
 <small>{d.uploaded&&new Date(d.uploaded).toLocaleString()} / {d.encrypted?'Encrypted':'Legacy'}</small>
 {d.encrypted&&!auditor&&<button className="link" onClick={()=>run(()=>download(api,'/documents/'+d.document_id+'?replica=true','replica.bin'))}>Retrieve replica</button>}
 <code>CID · {d.cid}</code><code>SHA-256 · {d.sha256}</code>
 <label>Check a copy<input type="file" onChange={e=>{const f=e.target.files[0];e.target.value='';if(f)run(async()=>{const r=await api('/documents/'+d.document_id+'/verify',f);if(!r.valid)throw Error('Hash mismatch. File has changed.');return 'Verified · File matches the ledger.'})}}/></label></div>)}</section>
}
function Evidence({events,admin,loan,run}){
 const [v,V]=useState(),[chain,C]=useState(),[contract,K]=useState(),[tamper,T]=useState()
 const verify=()=>run(async()=>{
  V(await api('/ledger/verify'));C(null);K(null)
  C(await api('/blockchain/verify'))
  if(loan)K(await api('/blockchain/loans/'+loan.id))
 })
 return <section className="panel ledger-panel"><div className="section-heading"><div><span className="eyebrow">BLOCKCHAIN AUDIT TRAIL</span><h2>Tamper-evident ledger</h2><p>SHA-256 / Local Hardhat</p></div></div>
 <div className="actions"><button className="primary" onClick={verify}>Verify records</button>{admin&&<button className="outline" onClick={()=>run(async()=>{C(await api('/blockchain/sync',{}));K(null);return 'Synced. Verify again to inspect contract rules.'})}>Sync Hardhat</button>}</div>
 {v&&<div className={v.valid?"verified-banner":"danger"}>Ledger · {v.valid?v.entries_checked+' entries verified':'Invalid entry #'+v.first_invalid_id}</div>}
 {chain&&<><p>Hardhat · {chain.anchored} anchored · {chain.valid?'All hashes match':chain.first_mismatch?'Mismatch at '+chain.first_mismatch:chain.pending+' pending sync'}</p><code>{chain.address}</code></>}
 {contract&&<div className="box"><strong>Solidity simulation · {label(contract.status)}</strong><p>Disbursement {contract.disburse?'allowed':'blocked'}<br/>Repayment {contract.repay?'allowed':'blocked'}</p><p>Contract paid {money(+contract.paid/100)} / Outstanding {money(+contract.remaining/100)}</p><small>Last synced state. Funding and payment simulations assume enough funds.</small>
 {contract.receipts?.map((r,i)=><details key={i}><summary>{r.status} · Block #{r.block}</summary><code>Transaction {r.transaction}</code><code>Digest {r.digest}</code></details>)}</div>}
 {admin&&events.length>0&&<button className="link" onClick={()=>run(async()=>T(await api('/ledger/simulate-tamper/'+events[0].id,{})))}>Simulate ledger tampering</button>}
 {tamper&&<p>Test copy · {tamper.reason} at #{tamper.first_invalid_id}. Original unchanged.<code>Original {tamper.original_hash}</code><code>Modified {tamper.modified_hash}</code></p>}
 <h3 className="events-head"><Clock3/> Event timeline</h3>
 {[...events].reverse().map(h=><details className="event" key={h.id}><summary>{label(h.event_type)}<small>#{h.id} · {new Date(+h.ts*1000).toLocaleString('en-GB')}</small></summary><code>Hash · {h.hash}</code><code>Previous · {h.prev_hash}</code></details>)}</section>
}
function Data({label,value}){return <div className="data-item"><small>{label}</small><b>{value||'—'}</b></div>}
function TrustPage({loans,onSelect,busy,onVerify}){
 return <><div className="trust-banner"><div className="trust-banner-icon"><ShieldCheck size={25}/></div><div><b>Integrity is part of the workflow.</b><p>Review a loan's event trail and request server-side hash-chain verification. A valid result must be computed by the backend ledger verifier.</p></div><span className="tag green">VERIFICATION READY</span></div><section className="panel"><div className="panel-head"><div><h3>Loan records & verification</h3><p>Choose a record to inspect its timeline, hashes and integrity checks.</p></div><Blocks/></div>{loans.length?<div className="trust-list">{loans.map(l=><div className="trust-row" key={l.id}><div className="trust-row-icon"><FileCheck2/></div><div className="trust-row-copy"><b>LN-{String(l.id)} · {l.purpose||l.loan_purpose||'Loan record'}</b><small>{money(l.amount||l.requested_amount)} · {l.status||'Pending'} · {date(l.created_at)}</small></div><button className="outline small-btn" disabled={busy} onClick={()=>onVerify(l.id)}><ShieldCheck size={14}/> Verify</button><button aria-label={"Open application "+l.id} className="row-open" onClick={()=>onSelect(l)}><ArrowUpRight size={16}/></button></div>)}</div>:<div className="empty">No records available for verification.</div>}</section><div className="info-grid"><div className="info-tile"><Fingerprint/><b>Demo identity</b><p>Role-based access and token-authenticated API requests.</p></div><div className="info-tile"><Blocks/><b>Append-only ledger</b><p>Application, risk, decision and repayment events should be hash-linked.</p></div><div className="info-tile"><FileCheck2/><b>Decentralized documents</b><p>Agreement files are uploaded through the backend and referenced by CID.</p></div></div></>
}
function Latest({row,onSelect,verify}){
 const [record,set]=useState(null)
 useEffect(()=>{
   let active=true
   Promise.all([api('/applications/'+row.id+'/history'),row.loan_id?api('/loans/'+row.loan_id):null])
     .then(([events,loan])=>{if(active)set({events,loan})})
     .catch(e=>{if(active)set({error:e.message})})
   return ()=>{active=false}
 },[row])
 const {events=[],loan,error}=record||{}
 const last=events.findLast(e=>['INFO_REQUESTED','DOCUMENT_ADDED'].includes(e.event_type))
 return <div className="dashboard-grid">
   <section className="panel"><div className="eyebrow">LATEST APPLICATION / LN-{row.id}</div>
    <h3>{label(row.status)}</h3><p>{row.purpose}</p>
    <Line name="Principal" value={money(row.amount)}/>
    <Line name="Tenure" value={row.tenure_months+' months'}/>
    {loan?.schedule.length>0&&<Line name="Remaining" value={money(loan.amount_remaining)}/>}
    {last?.event_type==='INFO_REQUESTED'&&row.status==='RISK_ASSESSED'&&<p>Supporting evidence requested</p>}
    <button className="outline full top-gap" onClick={()=>onSelect(row)}>View application</button>
   </section>
   <section className="panel"><div className="eyebrow">MACHINE LEARNING</div><h3>AI credit risk</h3>
    {row.risk?<><b className={'tag '+riskTone(row.risk.risk_band)}>{row.risk.risk_band} / {(+row.risk.risk_score*100).toFixed(2)}%</b>
    <p>Estimated default probability</p>{row.risk.explanation.slice(0,2).map(f=><p key={f.feature}>{f.text}</p>)}</>:<p>Awaiting assessment</p>}
   </section>
   <section className="panel"><div className="eyebrow">AUDIT TRAIL</div><h3>Ledger events</h3>
    {error?<p role="alert">{error}</p>:events.slice(-3).reverse().map(e=><p key={e.id}>#{e.id} / {label(e.event_type)}</p>)}
    <button className="outline full top-gap" onClick={()=>verify(row.id)}>Verify ledger</button>
   </section>
 </div>
}
function Line({name,value}){return <div className="row"><span>{name}</span><b>{value}</b></div>}
function App(){
 const [user,setUser]=useState(null),[page,P]=useState('Overview'),[mobile,setMobile]=useState(false)
 const [loans,setLoans]=useState([]),[detail,D]=useState(null),[wallet,W]=useState(null)
 const [busy,B]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('')
 const [login,setLogin]=useState({email:localStorage.credenceEmail||'',password:''}),[register,setRegister]=useState(location.hash==='#/register')
 useEffect(()=>{
   const route=()=>{setRegister(location.hash==='#/register');setError('');window.scrollTo(0,0)}
   window.addEventListener('hashchange',route)
   return ()=>window.removeEventListener('hashchange',route)
 },[])
 const [flagsOnly,filterFlags]=useState(false)
 const [pending,U]=useState([]),[activity,H]=useState([]),[proof,S]=useState(null)
 const [products,storeProducts]=useState([])
 const auditor=user?.role==='auditor'
 const role=user?.role, isAdmin=role==='admin',isLender=role==='lender',borrower=role==='borrower'
 const review=loans.filter(a=>a.status==='RISK_ASSESSED')
 const logout=async()=>{try{await api("/auth/logout",{})}finally{sessionStorage.removeItem('token');location.reload()}}
 async function run(action){
  if(busy)return
  B(true);setError('');setNotice('')
  try{const message=await action();if(typeof message==='string')setNotice(message)}
  catch(e){setError(e.message)}
  finally{B(false)}
 }
 async function bootstrap(){
   const me=await api('/auth/me')
   const [rows,signature]=await Promise.all([api('/applications'),['borrower','lender'].includes(me.role)?api('/identity/proof'):null])
   setUser(me);setLoans(rows);S(signature);setLogin({email:'',password:''})
 }
 useEffect(()=>{if(sessionStorage.token)run(bootstrap)},[])
 const [setup,setSetup]=useState(null),[codes,setCodes]=useState(null)
 function doLogin(e,account){
   const code=account?"":form(e).code
   e.preventDefault()
   run(async()=>{
    if(account){
     const created=await api('/auth/register',account)
     setLogin({email:account.email,password:account.password})
     history.replaceState(null,"",location.pathname);setRegister(false)
     setSetup(created.setup)
     return
    }
    const {email,password}=login
    const result=await api('/auth/login',new URLSearchParams({username:email,password,code,workspace:login.role?.toLowerCase()||"",challenge:setup?.challenge||''}))
    if(result.challenge){setSetup(result);return}
    if(!result.access_token)throw Error('Sign in failed')
    if(result.codes){
     sessionStorage.token=result.access_token
     setLogin({email:'',password:''})
     setSetup(null);setCodes(result.codes);return
    }
    sessionStorage.token=result.access_token
    await bootstrap()
   })
 }
 async function loadSelected(id){
   const path='/applications/'+id
   const app=await api(path)
   const [events,loan,docs,balance]=await Promise.all([api(path+'/history'),
      app.loan_id?api('/loans/'+app.loan_id):null,
      isLender&&!user.kyc_verified?[]:api(path+'/documents'),isAdmin||auditor?null:api('/wallet')])
   W(balance);D({app,events,loan,docs})
   setLoans(rows=>[app,...rows.filter(a=>a.id!==id)].sort((a,b)=>b.id-a.id).slice(0,100))
 }
 async function openPage(target){
   if(sections.includes(target)){
     const rows=await api('/applications')
     const options=eligible(rows,target)
     const current=options.find(a=>a.id===detail?.app.id)||options[0]
     if(current)await loadSelected(current.id)
     else D(null)
     setLoans(rows)
   }
   if(['Fraud alerts','Applications','Review queue','Trust & ledger','Overview','Model monitoring'].includes(target))setLoans(await api('/applications'))
   if(['Products','New application'].includes(target))storeProducts(await api('/products'))
   if(target==='Users')U(await api('/identity/pending'))
   if(target==='Platform activity')H(await api('/ledger'))
   if(target==='Wallet')W(await api('/wallet'))
   P(target);setMobile(false);window.scrollTo(0,0)
 }
 const setPage=target=>run(()=>openPage(target))
 async function refresh(){
   if(page==='Loan details'||(sections.includes(page)&&detail))return loadSelected(detail.app.id)
   if([...sections,'Users','Platform activity','Wallet','Products','New application'].includes(page))return openPage(page)
   await bootstrap()
 }
 const choose=a=>run(async()=>{await loadSelected(a.id);await openPage('Loan details')})
 const post=(path,body)=>run(async()=>{
    await api(path,body)
    if(path==='/identity/verify')await bootstrap()
    else await refresh()
    return 'Saved successfully.'
 })
 const submit=(profile,body)=>run(async()=>{
    await api('/profile',profile,'PUT')
    const a=await api('/applications',body)
    await loadSelected(a.id);await openPage('Loan details')
    return 'Application submitted and assessed.'
 })
 const verify=id=>run(async()=>{
   const result=await api('/ledger/verify')
   if(!result.valid)throw Error('Changed ledger entry #'+result.first_invalid_id)
   await loadSelected(id);await openPage('Loan details')
   return 'Ledger verified across '+result.entries_checked+' entries.'
 })
 const identity=(borrower||isLender)&&!user.kyc_verified&&<section className="panel identity"><h3>Verify identity</h3>{proof?.external?<form onSubmit={e=>{e.preventDefault();post('/identity/verify',form(e))}}><p>Have your independent issuer verify and sign this claim.</p><code style={{overflowWrap:'anywhere'}}>{proof.payload}</code><label>Issuer signature<input required name="signature" pattern="[a-f0-9]{128}"/></label><button className="primary">Verify identity</button></form>:<><p>{proof?.signature?'Confirm the issuer signature to enable loan actions.':'Ask the admin to review your account #'+user.id+' in Users, then refresh.'}</p>{proof?.signature&&<button className="primary" onClick={()=>post('/identity/verify',proof)}>Verify identity</button>}</>}</section>
 const funds=wallet&&!isAdmin&&<section className="panel"><h3>Simulated wallet</h3><h2>{money(wallet.balance)}</h2><form className="deposit" onSubmit={e=>{e.preventDefault();post('/wallet/deposit',form(e))}}><label>Amount (₹)<input type="number" min=".01" max="1000000" step=".01" defaultValue="50000" name="amount" required/></label><button className="primary">Add funds</button></form></section>
  const stats=[{label:'Total requested',value:money(loans.reduce((s,l)=>s+Number(l.amount||l.requested_amount||0),0)),icon:Wallet},{label:'Applications',value:loans.length,icon:ClipboardList},{label:'Approved',value:loans.filter(l=>['APPROVED','FUNDED','REPAYING','CLOSED','DEFAULTED'].includes(l.status)).length,icon:BadgeCheck},{label:'Needs review',value:review.length,icon:Activity}]
  const nav = [{name:'Overview',icon:LayoutDashboard},{name:'Applications',icon:ClipboardList},...(isAdmin||auditor?[]:isLender?[{name:'Review queue',icon:BriefcaseBusiness}]:[{name:'New application',icon:Plus}]),{name:'Trust & ledger',icon:ShieldCheck}] 
 nav.push({name:'AI assessment',icon:Gauge},{name:'Repayments',icon:Clock3})
 if(!isLender||user.kyc_verified)nav.push({name:'Documents',icon:FileText})
 if(borrower)nav.push({name:'Loan passport',icon:BadgeCheck})
 if(isLender)nav.push({name:'Fraud alerts',icon:CircleAlert})
 nav.push({name:'Products',icon:Banknote})
 if(isAdmin)nav.push({name:'Users',icon:Users},{name:'Contract demo',icon:Blocks})
 if(isAdmin||auditor)nav.push({name:'Platform activity',icon:Activity},{name:'Model monitoring',icon:Gauge})
 else nav.push({name:'Wallet',icon:Wallet})
 if(!user&&(setup||codes))return <Enrollment {...{setup,codes,busy,error}} confirm={e=>doLogin(e)} finish={()=>run(bootstrap)} cancel={()=>location.reload()}/>
 if(!user)return <Auth key={String(register)} {...{login,setLogin,onSubmit:doLogin,busy,error,register,setError}}/>
 const {app,events,loan,docs}=detail||{}
 const vault=app&&(!isLender||user.kyc_verified)&&<Documents auditor={auditor} items={docs} run={run} upload={borrower&&app.status==='RISK_ASSESSED'?f=>post('/applications/'+app.id+'/documents',f):null}/>
 const request=app&&<EvidenceRequest {...{app,events,post}} isReviewer={isLender&&user.kyc_verified}/>
 const payments=app&&loan&&<Schedule loan={loan} role={role} balance={wallet?.balance} verified={user.kyc_verified} post={post}/>
 const passport=app&&borrower&&<section className="panel"><h3>Digital loan passport</h3><Line name="Reference" value={'LN-'+app.id}/><Line name="Identity" value={user.kyc_verified?'Verified':'Pending'}/><Line name="Status" value={label(app.status)}/><Line name="Documents" value={docs.length}/><small>Latest ledger hash</small><code>{events.at(-1)?.hash}</code><small>Private summary for this account only.</small></section>
 const assessment=app&&<section className="panel risk-panel"><div className="panel-head"><div><h3>AI risk intelligence</h3><p>Estimated default probability · Synthetic training data</p></div><Sparkles/></div>
 {app.risk?<><div className="risk-result"><span className={'risk-circle '+riskTone(app.risk.risk_band)}>{(+app.risk.risk_score*100).toFixed(2)}%</span><div><span className="eyebrow">Model estimate / {app.risk.risk_band} RISK</span><h2>{label(app.risk.recommendation)}</h2><small>{app.risk.model_version}</small></div></div>
 {app.risk.financials&&<div className="data-grid"><Data label={app.risk.financials.estimated?'Estimated EMI at 12%':'Monthly EMI'} value={money(app.risk.financials.emi)}/><Data label="FOIR" value={(app.risk.financials.foir*100).toFixed(1)+'%'}/><Data label="After commitments" value={money(app.risk.financials.remaining)}/></div>}
 <div className="factor-list">{app.risk.explanation.map(f=><div key={f.feature}><Activity size={15}/>{f.text}</div>)}</div></>:<p>No assessment recorded.</p>}</section>
 const alerts=review.map(a=>({a,flags:a.risk?.explanation.filter(f=>f.feature.startsWith('policy'))||[]})).filter(x=>x.flags.length)
 return <fieldset disabled={busy}>  <div className="shell app-shell">
    <aside className={`sidebar ${mobile?'open':''}`}>
      <div className="brand"><div className="brand-mark">C</div><div><b>Credence</b><small>INTELLIGENT LENDING</small></div><button aria-label="Close menu" className="mobile-close" onClick={()=>setMobile(false)}><X/></button></div>
      <div className="workspace-label">WORKSPACE</div>
      <div className="profile-mini"><div className="avatar">{initials(user?.name||user?.full_name||user?.email)}</div><div className="profile-copy"><b>{user?.name||user?.full_name||user?.email}</b><small>{role} account</small></div></div>
      <nav>{nav.map(n=><button aria-label={n.name} key={n.name} className={page===n.name?'nav-item active':'nav-item'} onClick={()=>{setPage(n.name);setMobile(false);setError('');setNotice('')}}><n.icon size={18}/>{n.name}{n.name==='Review queue'&&<span className="nav-count">{review.length}</span>}</button>)}</nav>
      <div className="sidebar-bottom"><div className="secure-note"><Shield size={17}/><div><b>Protected workspace</b><small>Local demo · simulated funds</small></div></div><button className="logout" onClick={logout}><LogOut size={17}/> Sign out</button><small className="version">CREDENCE PLATFORM</small></div>
    </aside>
    <main className="main">
      <header className="topbar"><button aria-label="Menu" className="mobile-menu" onClick={()=>setMobile(true)}><Menu/></button><div className="crumb">Workspace <span>/</span> <b>{page}</b></div><div className="top-actions"><span className="env"><i/> TEST ENVIRONMENT</span><button className="icon-btn" aria-label="Refresh workspace" title="Refresh" onClick={()=>run(refresh)}><RefreshCw size={17}/></button><div className="top-avatar">{initials(user?.name||user?.email)}</div></div></header>
      <div className="content">
        <div className="welcome-row"><div><div className="eyebrow">{new Date().toLocaleDateString('en-IN',{weekday:'long',day:'numeric',month:'long',year:'numeric'}).toUpperCase()} <span>•</span> {role.toUpperCase()} PORTAL</div><h1>{page==='Overview'?label(role)+' overview':page}</h1><p>{page==='Overview'?'A clear view of credit applications, decisions and verified activity.':page==='Trust & ledger'?'Trace every important action. Verify the integrity of the loan record.': 'Manage lending activity with explainable decisions and transparent records.'}</p></div><div className="welcome-actions">{page==='Overview'&&borrower&&user.kyc_verified&&<button className="primary" onClick={()=>setPage('New application')}><Plus size={17}/> Start an application</button>}</div></div>
        {error&&<div className="alert error"><CircleAlert size={18}/>{error}<button onClick={()=>setError('')}><X size={16}/></button></div>}
        {notice&&<div className="alert success"><Check size={18}/>{notice}<button onClick={()=>setNotice('')}><X size={16}/></button></div>}
        {page==='Overview'&&<>{identity}<Authenticator api={api}/>{borrower&&<Alerts api={api} rows={loans}/>}{proof&&<Credential proof={proof} api={api} run={run}/>}<div className="stats-grid">{stats.map((s,i)=><div className="stat-card" key={s.label}><div className={`stat-icon i${i}`}><s.icon size={19}/></div><span>{s.label}</span><strong>{s.value}</strong><small>{i===0?'Across visible applications':i===1?'In your workspace':i===2?'Successful decisions':'Awaiting lender action'}</small></div>)}</div><div className="progress-strip">{['Identity','Application','AI risk model','Lender decision','Smart contract','IPFS storage','Ledger proof'].map((name,i)=><button key={name} onClick={()=>setPage([isAdmin?'Users':'Overview','Applications','AI assessment',isLender?'Review queue':'Applications',isAdmin?'Contract demo':'Repayments',isLender&&!user.kyc_verified?'Overview':'Documents','Trust & ledger'][i])}>{i+1}. {name}</button>)}</div>{loans.length>0&&<Latest key={loans[0].id} row={loans[0]} onSelect={choose} verify={verify}/>}<div className="grid-main"><section className="panel"><div className="panel-head"><div><h3>Recent applications</h3><p>Your latest loan activity</p></div><button className="text-btn" onClick={()=>setPage('Applications')}>View all <ArrowUpRight size={15}/></button></div><LoanTable loans={loans.slice(0,5)} onSelect={choose}/></section><section className="panel trust-card"><div className="trust-top"><div className="trust-icon"><ShieldCheck size={21}/></div><span className="tag green">DEMO LEDGER</span></div><h3>Trust layer</h3><p>Application events are recorded in a verifiable sequence. Document references and contract actions can be checked from one place.</p><div className="trust-metrics"><div><b>{loans.length}</b><small>Loan records</small></div><div><b>SHA-256</b><small>Hash method</small></div></div><button className="outline full" onClick={()=>setPage('Trust & ledger')}>Explore trust centre <ArrowUpRight size={15}/></button></section></div></>}
        {(page==='Applications'||page==='Review queue')&&<section className="panel"><div className="panel-head"><div><h3>{page==='Review queue'?'Applications awaiting review':'Latest applications (up to 100)'}</h3><p>{page==='Review queue'?'Review risk insights and record a decision.':'Track status, amount and repayment progress.'}</p></div><button className="outline" onClick={()=>run(refresh)}><RefreshCw size={15}/> Refresh</button></div>{page==='Review queue'&&<label className="flag-filter"><input type="checkbox" checked={flagsOnly} onChange={e=>filterFlags(e.target.checked)}/>High-risk flags only</label>}<LoanTable loans={(page==='Review queue'?(flagsOnly?review.filter(a=>a.risk?.risk_band==='HIGH'):review):loans)} onSelect={choose}/></section>}
 {page==='Products'&&<Products admin={isAdmin} items={products} save={(id,body,done)=>run(async()=>{
   await api(id?'/products/'+id:'/products',body,id?'PUT':'POST')
   done?.();storeProducts(await api('/products'));return 'Product saved.'
 })}/>}
 {page==='Contract demo'&&isAdmin&&<Workflow execute={set=>run(async()=>set(await api('/blockchain/workflow',{})))}/>}
 {page==='New application'&&(identity||<Application run={run} products={products} submit={submit}/>)}
 {page==='Trust & ledger'&&<><TrustPage loans={loans} onSelect={choose} onVerify={verify} busy={busy}/><Evidence events={[]} admin={isAdmin} run={run}/></>}
 {sections.includes(page)&&<div className="stack" key={app?.id}>
   {app?<><div className="panel"><label>Application<select aria-label="Application" value={app.id} onChange={e=>run(()=>loadSelected(+e.target.value))}>
   {eligible(loans,page).map(a=><option key={a.id} value={a.id}>LN-{a.id} / {a.purpose} / {money(a.amount)} / {label(a.status)}</option>)}</select></label>
   <button className="text-btn" onClick={()=>choose(app)}>Open full application</button></div>
   {{'AI assessment':assessment,'Repayments':payments,'Documents':<>{request}{vault}</>,'Loan passport':passport}[page]}
   {page==='Repayments'&&funds}</>:<div className="panel">{page==='Repayments'?'No approved loans yet.':'No applications available.'}</div>}
 </div>}
 {page==='Fraud alerts'&&isLender&&<section className="panel">
   <h3>Applications requiring evidence review</h3>
   <p>These checks flag self-reported information, unusual model inputs or repayment limits. They do not establish fraud.</p>
   {!alerts.length&&<p>No outstanding review flags.</p>}
   {alerts.map(({a,flags})=><div key={a.id} className="box"><button className="text-btn" onClick={()=>choose(a)}>LN-{a.id} / {a.purpose} <ArrowUpRight size={16}/></button>
     {flags.map(f=><p key={f.feature}>{f.text}</p>)}</div>)}
 </section>}
 {page==='Loan details'&&app&&<div key={app.id}>
 <div className="detail-head"><div><button className="back-link" onClick={()=>setPage('Applications')}>← Applications</button><h2>Application LN-{app.id}</h2><p>{app.purpose} · {date(app.created_at)}</p></div><span className={'status large '+app.status.toLowerCase()}>{label(app.status)}</span></div>
 <div className="detail-grid">
 <section className="panel"><div className="panel-head"><h3>Application summary</h3><Banknote/></div><div className="summary-amount">{money(app.amount)}<small>Requested principal</small></div>
 <div className="data-grid"><Data label="Previous repayments" value={app.repayment_history?label(app.repayment_history):'Not recorded'}/><Data label="Product" value={app.product_terms?.name||'Custom'}/><Data label="Tenure" value={app.tenure_months+' months'}/><Data label="Borrower" value={'#'+app.borrower_id}/><Data label="Loan reference" value={loan?'#'+loan.id:'Awaiting decision'}/><Data label="Ledger events" value={events.length}/></div><Terms product={app.product_terms}/></section>
 {assessment}</div>
 <div className="detail-grid lower"><div className="stack">
 {isLender&&identity}
 {request}
 {isLender&&user.kyc_verified&&app.status==='RISK_ASSESSED'&&<Decision terms={app.product_terms} save={b=>post('/applications/'+app.id+'/decision',b)}/>}
 {passport}
 {loan&&<Agreement key={loan.id} loan={loan} role={role} run={run} api={api} post={post} refresh={refresh}/>}
 {payments}
 {vault}
 {funds}</div>
 <Evidence key={events.length} events={events} admin={isAdmin} loan={loan} run={run}/></div></div>}
 {page==='Users'&&<UsersPanel rows={pending} post={post}/>}
 {page==='Wallet'&&wallet&&<div className="stack">{funds}<section className="panel"><h3>Recent transactions</h3>{!wallet.transactions.length&&<p>No transactions yet.</p>}{wallet.transactions.map(t=><Line key={t.id} name={label(t.type)+' · '+date(t.created_at)} value={(t.to_user===user.id?'+':'−')+money(t.amount)}/>)}</section></div>}
 {page==='Model monitoring'&&<section className="panel"><h3>Risk bands across visible applications</h3>{['LOW','MEDIUM','HIGH'].map(b=><Line key={b} name={b} value={loans.filter(a=>a.risk?.risk_band===b).length}/>)}<a className="outline top-gap" href="/model-report.html" target="_blank" rel="noopener">Open evaluation report ↗</a></section>}
 {page==='Platform activity'&&<section className="panel"><h3>Recent ledger activity</h3><div className="timeline">{activity.map(x=><div key={x.id} className="timeline-item"><i/><div><b>#{x.id} · {label(x.event_type)}</b><small>{x.entity_type} #{x.entity_id}</small><span>{new Date(+x.ts*1000).toLocaleString()}</span><code>{x.hash}</code></div></div>)}</div></section>}
 </div><footer><span>Credence Financial Trust Platform</span><span><i/> Local demo · Synthetic inputs only</span></footer>
 </main></div></fieldset>
}
createRoot(document.getElementById('root')).render(<App/>)
