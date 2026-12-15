import React, { useState, useEffect } from 'react'
import './SessionDesk.css'
import Intraday from './Intraday'

const num = n => Number.isFinite(n) ? n.toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2}) : '—'
const pct = n => Number.isFinite(n) ? (n > 0 ? '+' : '') + num(n) + '%' : '—'
const tone = n => n > 0 ? 'sd-up' : n < 0 ? 'sd-down' : ''
const stamp = s => s.slice(0,10)+' · '+s.slice(11,19)+' IST'
const tag = s => s.slice(0,4)+'-'+s.slice(4,6)+'-'+s.slice(6,8)+'  '+s.slice(8,10)+':'+s.slice(10)
async function request(path, body){
  const response = await fetch(path,{cache:'no-store', ...(body ? {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)} : {})})
  if (!response.ok) throw Error(response.status===403?'Available to the portfolio owner only.':'Source unavailable. Please retry.')
  return response.json()
}

// Signed impact weights on saved standardized returns. No mutation of the official forecast.
export function scenario(rows, weights) {
  const scale = weights.reduce((s,w)=>s+Math.abs(w),0)
  if(!scale || rows.some((r,i)=>weights[i] && !Number.isFinite(r.z))) return null
  const raw = rows.reduce((s,r,i)=>s+(r.z||0)*weights[i],0)
  return Math.max(-100,Math.min(100,100*raw/scale))
}

export function exposure({rows,stocks,total}) {
  const positions = new Map()
  let skipped = 0, base = total || 0
  function add(id,name,field,value) {
    const r = positions.get(id)||{id,name,direct:0,via:0}
    r[field]+=value
    positions.set(id,r)
  }
  for (const r of rows) {
    if(r.fund || !/^INE[A-Z0-9]{9}$/.test(r.isin||'') || !(r.value>0)){skipped++;continue}
    base+=r.value
    add(r.isin,r.symbol,'direct',r.value)
  }
  for(const s of stocks) if(/^INE[A-Z0-9]{9}$/.test(s.isin||'') && s.pct>0 && total>0) add(s.isin,s.name,'via',total*s.pct/100)
  const list = [...positions.values()].map(r=>({...r,weight:100*(r.direct+r.via)/base})).sort((a,b)=>b.weight-a.weight)
  return {skipped,base,list}
}

function Exposure({load}) {
  const [d,set]=useState(),[err,error]=useState(''),[busy,wait]=useState(false)
  async function fetchPositions(){
    wait(true);error('')
    try{set(await load('/api/portfolio/session-exposure',{}))}catch(e){error(e.message)}finally{wait(false)}
  }
  const x=d&&exposure(d)
  return <section><h3>Direct shares and mutual funds</h3>
    <p>Match Indian shares by ISIN. Holdings stay outside the agent and the replay archive. Check for duplicate accounts before using this estimate.</p>
    <div className="sd-row">
      <button disabled={busy} onClick={fetchPositions}>{busy?'Reading holdings…':d?'Reload holdings':'Calculate exposure'}</button>
      {d&&<button disabled={busy} onClick={()=>set(null)}>Hide values</button>}
    </div>
    {d&&<>
      {d.unavailable?.length>0&&<p role="alert">Could not load {d.unavailable.join(' and ')}. Retry to check for missing positions.</p>}
      {x.base>0?<h3>Included value ₹{num(x.base)}</h3>:<div className="sd-banner">No valued holdings available. Add a source below, then reload holdings.</div>}
      <div className="sd-row">
        <p>Direct shares · {d.rows.length} broker rows · {x.skipped} excluded<br/><a href="#/portfolio">Open Portfolio to connect or sync a broker →</a></p>
        <p>Mutual funds · {d.period?'Statement through '+d.period:d.fund_status==='empty'?'No statement imported':'Statement unavailable'}<br/><a href="#/myfunds">Open My Funds to import a CAS →</a></p>
      </div>
      {x.skipped>0&&<p>Exclusions include fund rows, missing share ISINs and missing valuations.</p>}
      {(d.period||d.total>0)&&<p>Holdings {d.months.join(', ')||'unavailable'} · {d.coverage==null?'Coverage unavailable':d.coverage+'% fund coverage'} · {d.missing} missing valuations · {d.skipped||0} unmatched funds.</p>}
      {d.loading>0&&<p>{d.loading} fund disclosures are loading. Reload holdings in a moment.</p>}
      {x.list.length>0?<><p>Only the top 25 disclosed fund positions are available. Other exposures may be missing. A dash means unavailable.</p>
      <div className="sd-scroll"><table><thead><tr><th>Share</th><th>Direct ₹</th><th>Via funds ₹</th><th>Known weight</th></tr></thead>
        <tbody>{x.list.map(r=><tr key={r.id}><td>{r.name}<small>{r.id}</small></td><td>{num(r.direct)}</td><td>{r.via?num(r.via):'—'}</td><td>{num(r.weight)}%</td></tr>)}</tbody></table></div>
      </>:x.base>0&&<p>No matched Indian share disclosures are available yet.</p>}
    </>}{err&&<p role="alert">{err}</p>}</section>
}

function Score({model,rebuilt}){
  const rows=model?.factors||[], initial=rows.map(f=>f.w)
  const [weights,set]=useState(initial)
  if(!rows.length)return <section><h3>Overnight inputs unavailable</h3><p>This snapshot has no usable prior closes. Choose another saved time or refresh Latest capture. Score lab needs a return history for the S&amp;P 500, US VIX, Brent crude and USD/INR.</p></section>
  const score=scenario(rows,weights)
  return <section><div className="sd-row"><h3>Overnight score experiment</h3><button onClick={()=>set(initial)}>Reset</button></div>
    <p>Adjust the influence of each overnight input. Negative weights reverse its sign. Your changes apply to this view only.</p>
    <p>{rebuilt?'Reconstructed from prior closes after the open. Excluded from the forecast record.':(model.archive||'Session desk')+' · '+model.built+' IST'}</p>
    {rows.map((f,i)=><label key={i} className="sd-slider"><span>{f.name}<small>{f.date||'No close'} · {pct(f.ret)}</small></span><input type="range" min="-5" max="5" value={weights[i]} onChange={e=>set(weights.map((w,j)=>i===j?Number(e.target.value):w))}/><b>{weights[i]}</b></label>)}
    <div className="sd-banner">{rebuilt?'Reconstructed score':'Saved overnight score'} <b>{num(model.base)}</b>　 Scenario <b>{num(score)}</b></div>
    <p>100 × weighted sum of rounded z-scores divided by total absolute weight, capped at ±100. Rounding can change the result slightly. A missing active factor or zero total weight yields no score. No accuracy claim applies to this experiment.</p>
  </section>
}

function Chart({o,prev}){
  const points=[o.open,...o.bars]
  if(!o.bars.length)return null
  const all=[...points,prev,o.low,o.high].filter(Number.isFinite)
  const lo=Math.min(...all), hi=Math.max(...all), span=hi-lo||1
  const y=v=>20+(hi-v)*134/span, x=i=>12+i*585/(points.length-1)
  const color=o.move>=0?'var(--sd-pos)':'var(--sd-neg)'
  return <svg viewBox="0 0 690 188" role="img" aria-label={'Five minute closes from the open to '+o.end}>
    {Array.from({length:5},(_,i)=><path key={i} d={'M12 '+(20+i*33.5)+'H597'} stroke="var(--sd-line)"/>)}
    {Number.isFinite(o.low)&&<rect x="12" y={y(o.high)} width="585" height={y(o.low)-y(o.high)} fill="#589cf4" opacity=".11"/>}
    {[[o.high,'High'],[o.low,'Low']].map(([price,text])=>Number.isFinite(price)&&<g key={text}>
      <path d={'M12 '+y(price)+'H597'} stroke="#77a9ee" strokeDasharray="5 5"/>
      <text x="608" y={y(price)+4} fill="currentColor" fontSize="13">{num(price)}</text></g>)}
    {Number.isFinite(prev)&&<line x1="12" x2="597" y1={y(prev)} y2={y(prev)} stroke="#f5bb62" strokeDasharray="3 4"/>}
    <polyline points={points.map((p,i)=>x(i)+','+y(p)).join(' ')} stroke={color} strokeWidth="3" strokeLinejoin="round" fill="none"/>
    <circle cx="597" cy={y(points.at(-1))} r="4" fill={color}/>
    <g fontSize="12" fill="currentColor"><text x="12" y="180">09:15</text><text x="597" y="180" textAnchor="end">{o.end} IST</text></g>
  </svg>
}

function Scenarios({map}){
  const [gap,setGap]=useState(.4)
  const sample=map.gaps?.find(b=>gap>=b.lo && gap<b.hi)
  if(!Number.isFinite(map.levels?.prev_close)||!sample)return null
  return <section><div className="sd-row"><h3>What if NIFTY opens higher or lower?</h3><em>{pct(gap)}</em></div>
    <label className="sd-slider">Assumed gap<input type="range" aria-label="Assumed gap" value={gap} min="-1.5" max="1.5" step=".05" onChange={e=>setGap(Number(e.target.value))}/><b>{num(map.levels.prev_close*(1+gap/100))}</b></label>
    <div className="sd-row">{[['Similar sessions',sample.days],['Gap filled',num(sample.gap_filled_pct)+(sample.gap_filled_pct==null?'':'%')],['Closed above open',num(sample.closed_above_open_pct)+(sample.closed_above_open_pct==null?'':'%')],['Mean since open',pct(sample.avg_open_to_close_pct)]].map(([k,v])=><div key={k}><small>{k}</small><b>{v}</b></div>)}</div>
    <p>{sample.label} · Through {map.prev_day}. A fill means price revisited the previous close. This is a historical scenario.</p>
  </section>
}

function Overview({d,load}){
  const [focus,setFocus]=useState('drivers'),[answer,set]=useState(null),[busy,wait]=useState(false)
  const {forecast:m,reconstructed,opening:o,map, facts}=d.snapshot
  const prev=map.levels?.prev_close
  const current=answer?.capture===d.id?answer:null
  const ordered=current?current.ids.map(id=>facts.find(r=>r.id===id)).filter(Boolean):facts.filter(f=>['R1','G1','T1'].includes(f.id))
  const ranked=[...(reconstructed?.factors||m?.factors||[]),...(m?.model==='Morning model'?m.extras:[])].sort((a,b)=>Math.abs(b.contrib)-Math.abs(a.contrib))
  async function research(){
    wait(true)
    try{set({...await load('/api/ai/session-evidence',{id:d.id,focus}),capture:d.id})}
    catch{set({capture:d.id,ids:focus==='intraday'?['D1','D2','D3']:['M1','R1'],mode:'Offline · local selection'})}finally{wait(false)}
  }
  const reversal=Number.isFinite(o.gap)&&o.gap*o.move<0
  const agenda=facts.filter(f=>f.id.startsWith('C'))
  const waiting=!o.bars.length && d.snapshot.stage!=='After open'
  return <>
    <div className="sd-metrics">
      {[[m?.model||'Overnight inputs',m?.label||(reconstructed?'Rebuilt · '+num(reconstructed.base):'Unavailable'),m?'Score '+(m.score??'—')+' · '+m.built.slice(11)+' IST'+(m.archive?' · '+m.archive:''):'No pre-open forecast recorded',m?.score],
        waiting?['Day map · lower',num(map.range_low),'VIX-based estimate']:['Observed gap',pct(o.gap),o.open?'Open '+num(o.open):'Awaiting confirmed open',o.gap],
        waiting?['Day map · upper',num(map.range_high),'VIX-based estimate']:['Since open',pct(o.move),o.end?'Through '+o.end+' IST':'No completed bars',o.move],
        ['India VIX · previous close',num(map.vix),'NIFTY previous close '+num(prev)]].map(([label,v,sub,t])=><section key={label}><small>{label}</small><strong className={tone(t)}>{v}</strong><small>{sub}</small></section>)}
    </div>
    <div className="sd-grid"><div>
      <section><div className="sd-row"><h3>{o.state}</h3><small>NIFTY 50 · 5 min</small></div>
        <Chart o={o} prev={prev}/>
        {o.bars.length>0?<><p><span style={{color:'#83aeec'}}>■</span> First 15 minutes　<span style={{color:'#f5bb62'}}>┄</span> Previous close　·　Yahoo Finance may lag</p>
          <div className="sd-banner">{o.state.includes('Delayed')?'The latest interval is unconfirmed. Read the timestamp before interpreting the chart.':reversal?'The move since the open opposes the opening gap. The gap model only estimates the open.':'The opening estimate ends at the open. Later moves are measured independently.'}</div></>:
        <><p>Opening prices and intraday direction are still unconfirmed. These levels come from the previous session.</p>
          <div className="sd-row">{[['Previous low',map.levels?.prev_low],['Pivot',map.levels?.pivot],['Previous high',map.levels?.prev_high]].map(([n,v])=><div key={n}><small>{n}</small><strong>{num(v)}</strong></div>)}</div>
          <div className="sd-banner">Check the 09:15–09:30 IST range once three completed bars are confirmed. GIFT Nifty is unavailable. Session dates follow the existing weekday schedule and may include holidays.</div></>}
      </section>
      {waiting&&<Scenarios map={map}/>}
      <section><h3>{reconstructed?'Reconstructed overnight inputs':'Opening drivers'}</h3>
        {reconstructed&&<p>Based on earlier closes available at capture time. Excluded from live forecast results.</p>}
        {ranked.length===0&&<p>No usable inputs at this time. Select a different capture or refresh the latest view.</p>}
        {ranked.map(f=><div className="sd-driver" key={f.name}><span>{f.name}</span><span className={tone(f.ret)}>{pct(f.ret)}</span>
          <div className="sd-track"><i style={{width:Math.min(50,Math.abs(f.contrib)*8)+'%',background:f.contrib>=0?'var(--sd-pos)':'var(--sd-neg)',[f.contrib>=0?'left':'right']:'50%'}}/></div><b>{Number.isFinite(f.z)?num(f.contrib):'—'}</b></div>)}
        {ranked.length>0&&<small>Market change · signed contribution before scaling</small>}
      </section>
    </div>
    <section><div className="sd-row"><h3>Research agent</h3><small>{facts.length} facts</small></div>
      <p>Choose a question. The agent can select only the evidence captured for this snapshot.</p>
      <select aria-label="Research question" value={focus} disabled={busy} onChange={e=>{setFocus(e.target.value);set(null)}}>
        <option value="drivers">Which factors drove the opening estimate?</option>
        {d.snapshot.intraday&&<option value="intraday">What supports the intraday check?</option>}
        <option value="range">What happened after the open?</option><option value="risk">What limits confidence today?</option></select>
      <button className="sd-primary" disabled={busy} onClick={research}>{busy?'Checking references…':'Review evidence →'}</button>
      <small>{current?.mode||(answer?'Capture changed. Review evidence again for this snapshot.':'Local summary · AI runs only on request')}</small>
      {ordered.map(r=><div key={r.id} className="sd-fact"><b><em>[{r.id}]</em> {r.title}</b><p>{r.fact}</p><small>{r.source}</small></div>)}
      <details><summary>All evidence and sources</summary>{facts.map(f=><p key={f.id}><em>[{f.id}]</em> {f.title} · {f.fact}<small>{f.source}</small></p>)}</details>
      {agenda.length>0&&<div className="sd-fact"><b>Session calendar</b>{agenda.map(f=><p key={f.id}><em>{f.title}</em>　{f.fact}</p>)}</div>}
    </section></div></>
}

export default function SessionDesk({load=request}){
  const [sid,pick]=useState(''),[tick,refresh]=useState(0),[data,set]=useState(null),[err,error]=useState(''),[tab,open]=useState('Outlook')
  useEffect(()=>{
    let active=true
    let timer
    set(null);error('')
    async function update(automatic=false){
      if(automatic&&document.hidden){timer=setTimeout(()=>update(true),60000);return}
      try{
        const x=await load('/api/premarket/desk'+(sid?'?sid='+sid:''))
        if(active){set(x);error('')}
      }catch(e){if(active)error(e.message)}
      if(active&&!sid)timer=setTimeout(()=>update(true),60000)
    }
    update()
    return ()=>{active=false;clearTimeout(timer)}
  },[sid,tick,load])
  const s=data?.snapshot
  return <div className="sd">
    <div className="sd-row"><div><h2>Pre-market & intraday</h2><small>India　/　NIFTY 50　{ s && ' /　'+s.day+' · '+s.stage }</small></div>
    <div className="sd-row">
      {data&&<select aria-label="Replay" value={sid} onChange={e=>{pick(e.target.value);open('Outlook')}}>
        <option value="">Latest capture</option>{data.history.map(id=><option key={id} value={id}>{tag(id)} IST</option>)}</select>}
      {sid?<button onClick={()=>pick('')}>Exit replay</button>:<button onClick={()=>refresh(tick+1)}>Refresh</button>}
    </div></div>
    {err&&<p role="alert">{err} {s?'Showing the last capture.':''}</p>}
    {!s?(!err&&<p>Reading market snapshot…</p>):<>
      <div className="sd-row sd-tabs"><div className="sd-row">{['Outlook','Intraday','Score lab',...(!sid?['Exposure']:[])].map(k=><button aria-pressed={tab===k} key={k} onClick={()=>open(k)}>{k}</button>)}</div>
        <small>{s.demo?'SAMPLE DATA　·　':''}{sid?'REPLAY':'Captured'}　{stamp(s.asof)}</small></div>
      {tab==='Outlook'?<Overview key={s.day} d={data} load={load}/>:tab==='Intraday'?<Intraday data={data} replay={!!sid}/>:tab==='Exposure'?<Exposure load={load}/>:<Score key={s.day+JSON.stringify((s.reconstructed||s.forecast)?.factors?.map(f=>[f.name,f.w]))} model={s.reconstructed||s.forecast} rebuilt={!!s.reconstructed}/>}
      <p>Research only · {s.version} · {s.demo?'Illustrative values. No live feeds or real portfolio.':sid?'Replay is fixed at the selected capture.':'Latest view refreshes every minute. Estimates are provisional.'}</p>
    </>}
  </div>
}
