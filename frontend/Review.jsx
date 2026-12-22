import React,{useState} from 'react'
const rupees = value => Number(value).toLocaleString('en-IN',{style:'currency',currency:'INR'})
export function Terms({product:p}){
 if(!p)return null
 return <div className="terms"><b>{p.name} · {p.annual_rate}% per year</b>
 <div>{rupees(p.min_amount)} – {rupees(p.max_amount)} · {p.min_months}–{p.max_months} months</div></div>
}

export function Products({items,admin,save}){
 const [edit,set]=useState(null)
 return <div className="stack">
 {admin&&!edit&&<div><button className="primary" onClick={()=>set({active:true})}>Create product</button></div>}
 {admin&&edit&&<section className="panel"><h3>{edit.id?'Edit product':'New product'}</h3>
 <form onSubmit={e=>{
    e.preventDefault()
    const values=Object.fromEntries(new FormData(e.target))
    save(edit.id,{...values,version:edit.version,active:e.target.elements.active.checked},()=>set(null))
 }}>
 <div className="fields"><label>Product name<input required maxLength="80" name="name" defaultValue={edit.name}/></label>
 {[['annual_rate','Annual interest (%)',.01,60,.01],['min_amount','Minimum amount (₹)',.01,1000000,.01],['max_amount','Maximum amount (₹)',.01,1000000,.01],['min_months','Minimum months',1,60,1],['max_months','Maximum months',1,60,1]].map(([key,title,min,max,step])=><label key={key}>{title}<input required type="number" min={min} max={max} step={step} name={key} defaultValue={edit[key]}/></label>)}
 </div>
 <label className="flag-filter"><input name="active" type="checkbox" defaultChecked={edit.active}/>Available for new requests</label>
 <p>Previously submitted applications keep their original terms.</p>
 <div className="actions"><button className="primary">Save product</button><button className="outline" type="button" onClick={()=>set(null)}>Cancel</button></div>
 </form></section>}
 {!items.length&&<section className="panel">No products available.</section>}
 {items.map(p=><section className="panel" key={p.id}>
 <div className="row"><div><span className={'tag '+(p.active?'green':'amber')}>{p.active?'Active':'Paused'} · v{p.version}</span><Terms product={p}/></div>
 {admin&&!edit&&<div className="actions"><button className="outline" onClick={()=>set(p)}>Edit</button>
 <button className="outline" onClick={()=>{const {id,...fields}=p;save(id,{...fields,active:!p.active})}}>{p.active?'Pause':'Activate'}</button></div>}</div>
 </section>)}</div>
}

export function Workflow({execute}){
 const [result,set]=useState()
 return <section className="panel"><div className="panel-head"><div><h3>Live Hardhat workflow</h3>
 <p>Deploy an isolated copy of LoanRegistry. Successful steps send test transactions. Invalid calls check for Solidity reverts without moving funds.</p></div></div>
 <button className="primary" onClick={()=>{set(null);execute(set)}}>Run contract demo</button>
 {result&&<><h3>Chain {result.chainId} · {result.steps.length} checks passed</h3><code>{result.address}</code>
 {result.steps.map((step,i)=><div className="row" key={i}><div>
 <b>Loan {step.loan} · {step.from} → {step.requested}</b>
 {step.block?<details><summary>Block #{step.block} · Transaction hash</summary><code>{step.transaction}</code></details>:<div>Solidity rejected the call ({step.reason}). State remains {step.state}.</div>}</div>
 <span className={'tag '+(step.blocked?'amber':'green')}>{step.blocked?'Blocked':'Confirmed'}</span></div>)}</>}
 </section>
}
