import React, {useState} from 'react'

const amount=x=>Number.isFinite(x)?x.toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2}):'—'
const describe={down:'Down',up:'Up',skip:'No call'}
const color=s=>s==='Correct'||s==='up'?'sd-up':s==='Incorrect'||s==='down'?'sd-down':''
export const scored=r=>['Correct','Incorrect'].includes(r.status)
export const rate=(a,b)=>b?(100*a/b).toFixed(1)+'%':'—'

export function Checkpoint({row:r}) {
  if(!r)return <section><h3>Intraday research</h3><p>The first checkpoint is at 09:45 IST. No directional assessment is available for this snapshot.</p></section>
  return <section>
    <div className="sd-row"><h3>{r.at?r.at+' IST':'Intraday'} · <span className={color(r.direction)}>{describe[r.direction]}</span></h3><small>{r.version} · Experimental</small></div>
    <p>{r.reason}</p>
    {r.tests.map(t=><div key={t.label} className="sd-row" style={{borderTop:'1px solid var(--sd-line)',padding:'10px 0'}}><span>{t.label}</span><b className={t.sign>0?'sd-up':t.sign<0?'sd-down':''}>{t.value}</b></div>)}
    {r.tests.length>0&&<small>Range {amount(r.low)} – {amount(r.high)}　·　Close {amount(r.price)}</small>}
    {r.invalidation&&<div className="sd-banner">{r.invalidation}</div>}
    {r.direction!=='skip'&&<p>Evaluation window　<b>{r.start}–{r.end} IST</b></p>}
    {r.seen&&<small>Captured at {r.seen.slice(11,19)} IST</small>}
    {r.status&&<div className="sd-fact"><div className="sd-row"><b className={color(r.status)}>{r.status}</b><b>{Number.isFinite(r.move)?(r.move>0?'+':'')+r.move.toFixed(3)+'%':''}</b></div>
      {Number.isFinite(r.from_price)&&<small>{amount(r.from_price)} → {amount(r.to_price)}</small>}</div>}
  </section>
}

export function SessionLog({rows,day,initial,archive=false}){
  const [chosen,select]=useState(initial||rows.at(-1)?.at)
  const [filter,setFilter]=useState('All')
  const matches=rows.filter(r=>filter==='All'||r.status===filter)
  const active=matches.find(r=>r.at===chosen)||matches.at(-1)
  const done=rows.filter(scored),hits=done.filter(r=>r.status==='Correct').length
  return <div className="sd-grid"><section>
    <div className="sd-row"><div><h3>{day} · {archive?'Historical replay':'Recorded checks'}</h3><small>{hits} of {done.length} correct　·　{rows.filter(r=>r.status==='Skipped').length} skipped</small></div>
      <select style={{width:'auto'}} value={filter} aria-label="Outcome" onChange={e=>setFilter(e.target.value)}>
        {['All','Correct','Incorrect','Skipped','Pending','Flat','Missing'].map(k=><option key={k}>{k}</option>)}</select></div>
    <div className="sd-scroll" style={{maxHeight:400,marginTop:12}}><table><thead><tr><th>Time</th><th>Call</th><th>Move</th><th>Result</th></tr></thead>
      <tbody>{matches.map(r=><tr key={r.at} style={{background:active===r?'#38cfbb13':''}}>
        <td><button style={{padding:'4px 8px'}} onClick={()=>select(r.at)} aria-pressed={active===r}>{r.at}</button></td><td>{describe[r.direction]}</td>
        <td>{Number.isFinite(r.move)?r.move.toFixed(3)+'%':'—'}</td><td className={color(r.status)}>{r.status}</td>
      </tr>)}</tbody></table>{matches.length===0&&<p>No matching checkpoints.</p>}</div>
  </section><div>{active&&<Checkpoint row={active}/>}</div></div>
}

export default function Intraday({data,replay}){
  const s=data.snapshot, rows=data.ledger||[]
  const point=s.intraday
  const saved=rows.find(r=>r.at===point?.at&&data.ledger_day===s.day)
  return <>
    <div className="sd-grid"><section>
      <h3>Independent intraday check</h3>
      <p>Every 15 minutes from 09:45 to 15:00 IST, the model checks the first 15-minute range, the most recent 15-minute move and the move from the open. It skips conflicting signals.</p>
      <p>The test starts five minutes after each checkpoint and lasts 15 minutes. An opening forecast never enters this calculation.</p>
      <div className="sd-banner">{replay?'Replay shows only what was captured at the selected time.':saved?'The original recorded observation is shown. Later revisions cannot change it.':'Snapshot calculation only. The log below counts checks the app captured on time.'}</div>
      <p>When a bar is missing or delayed, the app can withhold an assessment. Flat results and missing outcomes do not enter the hit rate.</p>
    </section><div><Checkpoint row={saved||point}/></div></div>
    {!replay&&(rows.length?<SessionLog key={data.ledger_day} day={data.ledger_day} rows={rows}/>:<section><h3>Awaiting the first saved observation</h3><p>Leave the app running during a trading session. Refresh to see the latest recorded checkpoints.</p></section>)}
  </>
}
