import PdfButton from '../components/PdfButton'
import { useEffect, useState } from 'react'
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, go, num, ok, pct } from '../util'
import { Search, TOP_TABS } from './FundLens'

// Funds & Bonds → Compare Funds. 2–4 funds on exactly the same dates: the window all of them have NAVs for.
const TIP = { background: 'var(--card)', border: '1px solid var(--line)', borderRadius: 8, fontSize: 12 }
const COL = ['#0f9d8a', '#3b82f6', '#f59e0b', '#ef4444']
const day = (d) => (d ? new Date(`${d}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '—')
const short = (n) => n.split(' - ')[0].replace(/ Fund$/i, '')
function Why({ children }) {
  return <div className="small" style={{ background: 'var(--card2)', borderRadius: 8, padding: '8px 10px', marginTop: 8 }}><b>How to read it:</b> {children}</div>
}

function best(vals, high = true) {
  const v = vals.filter(ok)
  if (v.length < 2) return null
  return high ? Math.max(...v) : Math.min(...v)
}

function Row({ label, vals, fmt = (v) => pct(v), high = true, sub }) {
  const b = best(vals, high)
  return (
    <tr><td style={{ textAlign: 'left' }}>{label}{sub && <div className="small muted">{sub}</div>}</td>
      {vals.map((v, i) => <td key={i} style={ok(v) && v === b ? { fontWeight: 700, color: 'var(--good)' } : null}>{ok(v) ? fmt(v) : '—'}</td>)}</tr>
  )
}

// Ready-made comparisons: the steadiest funds in a category (Category Leaders' weekly ranking over 3 years),
// so a blank page is never the starting point.
function QuickPicks({ codes, onAdd, onSet }) {
  const [tab, setTab] = useState(0), [d, setD] = useState(null), [err, setErr] = useState('')
  const cat = TOP_TABS[tab][1], match = TOP_TABS[tab][2] || ''
  useEffect(() => {
    let alive = true, t = null
    const load = () => api(`/api/funds/leaders?category=${encodeURIComponent(cat)}${match ? `&match=${encodeURIComponent(match)}` : ''}`).then((r) => {
      if (!alive) return
      setD(r); setErr('')
      if (r.status === 'loading') t = setTimeout(load, 3000)
    }).catch((e) => alive && setErr(e.message))
    setD(null); load()
    return () => { alive = false; clearTimeout(t) }
  }, [cat, match])
  const top = d?.status === 'ready'
    ? d.funds.filter((f) => f.rank && !f.rank.short).sort((a, b) => b.rank.median_rank - a.rank.median_rank || (b.rank.top_q - a.rank.top_q)).slice(0, 6) : []
  return (
    <div className="card">
      <h3 style={{ marginBottom: 2 }}>Quick compare</h3>
      <div className="small muted" style={{ marginBottom: 8 }}>Pick a category: its steadiest Direct-Growth funds over three years (ranked every week) are ready to compare. Add any one, or compare the top three in one click.</div>
      <div className="row" style={{ gap: 6, flexWrap: 'wrap', marginBottom: 10 }}>
        {TOP_TABS.map(([label], i) => <button key={label} className={`btn ghost small${i === tab ? ' active' : ''}`} onClick={() => setTab(i)}>{label}</button>)}
      </div>
      {err && <div className="small t-bad">{err}</div>}
      {!err && (!d || d.status === 'loading') && <div className="small muted">Ranking every {TOP_TABS[tab][0]} fund… {d?.total ? `${d.done} of ${d.total}` : ''} (first time about a minute; then kept for a day)</div>}
      {d?.status === 'unavailable' && <div className="small muted">Not available: {d.reason}</div>}
      {top.length > 0 && (
        <>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(250px, 1fr))', gap: 8 }}>
            {top.map((f, i) => {
              const inn = codes.includes(f.code)
              return (
                <div key={f.code} className="card" style={{ margin: 0, padding: '10px 12px', borderColor: inn ? 'var(--accent)' : undefined }}>
                  <div className="row" style={{ justifyContent: 'space-between', gap: 8, alignItems: 'flex-start' }}>
                    <div><span className="muted small">#{i + 1}</span> <b style={{ fontSize: 13 }}>{short(f.name)}</b></div>
                    <button className={`btn small${inn ? ' active' : ''}`} disabled={inn || codes.length >= 4} onClick={() => onAdd(f)}>{inn ? 'Added' : '+ Add'}</button>
                  </div>
                  <div className="small muted" style={{ marginTop: 4 }}>3 yrs {ok(f.periods?.['3Y']) ? pct(f.periods['3Y']) : '—'} a yr · 5 yrs {ok(f.periods?.['5Y']) ? pct(f.periods['5Y']) : '—'} a yr · cost {ok(f.ter) ? `${f.ter.toFixed(2)}%` : '—'}</div>
                </div>
              )
            })}
          </div>
          {top.length >= 2 && <button className="btn" style={{ marginTop: 10 }} onClick={() => onSet(top.slice(0, 3).map((f) => f.code))}>Compare the top {Math.min(3, top.length)} {TOP_TABS[tab][0]} funds</button>}
        </>
      )}
    </div>
  )
}

export default function FundCompare({ codes: initial = '' }) {
  const [codes, setCodes] = useState(initial.split(',').filter(Boolean))
  const [d, setD] = useState(null), [err, setErr] = useState(''), [busy, setBusy] = useState(false)
  useEffect(() => {
    const path = `fundcompare/${codes.join(',')}`
    if (window.location.hash.slice(2) !== path) go(path, { replace: true })
    if (codes.length < 2) { setD(null); return }
    setBusy(true); setErr('')
    api(`/api/funds/compare?codes=${codes.join(',')}`).then(setD).catch((e) => setErr(e.message)).finally(() => setBusy(false))
  }, [codes.join(',')])
  const add = (r) => setCodes((c) => (c.includes(r.code) || c.length >= 4 ? c : [...c, r.code]))
  const drop = (c) => setCodes((x) => x.filter((y) => y !== c))
  const F = d?.funds || []
  const name = (c) => short(F.find((f) => f.code === c)?.name || c)
  return (
    <div>
      <div className="card">
        <h2 style={{ margin: '0 0 6px' }}>Compare Funds</h2>
        <div className="row" style={{ gap: 6, flexWrap: 'wrap', marginBottom: 8 }}>
          {codes.map((c, i) => <span key={c} className="chip" style={{ borderColor: COL[i] }}><b style={{ color: COL[i] }}>●</b> {F.find((f) => f.code === c)?.name || c} <button className="btn ghost small" onClick={() => drop(c)}>✕</button></span>)}
        </div>
        {codes.length < 4 && <Search id="cmp-q" label={codes.length ? 'Add another fund (up to 4)' : 'Pick the first fund'} onPick={add} />}
        {codes.length < 2 && <div className="small muted" style={{ marginTop: 6 }}>Pick at least two funds. Compare the same plan type (Direct with Direct) for a fair result.</div>}
      </div>
      {codes.length < 4 && <QuickPicks codes={codes} onAdd={add} onSet={setCodes} />}
      {err && <div className="card t-bad">{err}</div>}
      {busy && <div className="card small muted">Working it out from each fund's daily NAVs…</div>}
      {d && !busy && (
        <>
          <div className="row" style={{ justifyContent: 'flex-end', marginBottom: 6 }}><PdfButton url={`/api/report/compare?codes=${codes.join(',')}`} label="PDF of this comparison" /></div>
          <div className="card small">Every number below uses the same dates: <b>{day(d.window.from)}</b> to <b>{day(d.window.to)}</b> ({d.window.years} years) — the stretch all {F.length} funds have NAVs for.
            {F.some((f) => f.first_nav < d.window.from) && <span className="muted"> Older history of {F.filter((f) => f.first_nav < d.window.from).map((f) => short(f.name)).join(', ')} is left out so the race is fair.</span>}
            {new Set(F.map((f) => f.direct_growth)).size > 1 && <div className="t-warn" style={{ marginTop: 4 }}>You are comparing a Direct plan with a Regular one — the Regular plan's extra cost is part of the gap.</div>}
          </div>
          <div className="card">
            <h3>₹10,000 put into each on {day(d.window.from)}</h3>
            <div style={{ height: 300 }}><ResponsiveContainer><LineChart data={d.growth} margin={{ top: 5, right: 20, left: 10, bottom: 5 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--line)" />
              <XAxis dataKey="date" tick={{ fontSize: 11 }} tickFormatter={(v) => v.slice(0, 4)} minTickGap={40} />
              <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => `₹${num(v)}`} width={70} />
              <Tooltip contentStyle={TIP} labelFormatter={day} formatter={(v, n) => [`₹${num(v)}`, name(n)]} />
              <Legend formatter={name} />
              {codes.map((c, i) => <Line key={c} dataKey={c} stroke={COL[i]} dot={false} strokeWidth={2} />)}
            </LineChart></ResponsiveContainer></div>
            <Why>The line that ends highest made the most money over these exact dates, costs already taken out (NAVs are after expenses). Where lines cross shows when the leader changed.</Why>
          </div>
          <div className="card">
            <h3>Side by side</h3>
            <div className="tbl-wrap"><table className="tbl">
              <thead><tr><th style={{ textAlign: 'left' }}></th>{F.map((f, i) => <th key={f.code}><span style={{ color: COL[i] }}>●</span> {short(f.name)}</th>)}</tr></thead>
              <tbody>
                <Row label="₹10,000 became" vals={F.map((f) => f.end_value)} fmt={(v) => `₹${num(v)}`} />
                <Row label="Yearly return, whole window" vals={F.map((f) => f.whole)} />
                <Row label="1 year" vals={F.map((f) => f.periods['1Y'])} sub={`to ${day(d.window.to)}`} />
                <Row label="3 years, a year" vals={F.map((f) => f.periods['3Y'])} />
                <Row label="5 years, a year" vals={F.map((f) => f.periods['5Y'])} />
                <Row label="Worst fall" vals={F.map((f) => f.worst_fall?.depth)} high />
                <tr><td style={{ textAlign: 'left' }} className="small muted">worst fall dates</td>{F.map((f) => <td key={f.code} className="small muted">{f.worst_fall ? <>{day(f.worst_fall.peak)} → {day(f.worst_fall.bottom)}<br />{f.worst_fall.recovered ? `recovered in ${num(f.worst_fall.days_to_recover)} days` : 'not yet recovered'}</> : '—'}</td>)}</tr>
                <Row label="Ups and downs (volatility)" vals={F.map((f) => f.risk?.vol)} high={false} sub="yearly, from month-end NAVs" />
                <Row label="Worst month" vals={F.map((f) => f.risk?.worst_month)} />
                <Row label="Months that went up" vals={F.map((f) => f.risk?.up_months)} fmt={(v) => `${v}%`} />
                <Row label="Expense ratio" vals={F.map((f) => f.ter)} fmt={(v) => `${v}%`} high={false} sub={F[0]?.ter_month ? `AMFI, ${F[0].ter_month}` : 'AMFI'} />
              </tbody>
            </table></div>
            <Why>Green marks the best in each row (highest return, smallest fall, lowest volatility and cost). A fund that wins on return but also has the deepest fall made its money with bigger swings — ask whether you would have held through that fall.</Why>
          </div>
          {d.h2h && (
            <div className="card">
              <h3>Head to head over every {d.h2h.years}-year stretch</h3>
              <div className="tbl-wrap"><table className="tbl">
                <thead><tr><th style={{ textAlign: 'left' }}></th>{F.map((f, i) => <th key={f.code}><span style={{ color: COL[i] }}>●</span> {short(f.name)}</th>)}</tr></thead>
                <tbody>
                  <Row label={`Came first`} vals={F.map((f) => d.h2h.best_pct[f.code])} fmt={(v) => `${v}%`} sub={`of ${num(d.h2h.windows)} stretches`} />
                  <Row label="Typical yearly return (median)" vals={F.map((f) => d.h2h.median[f.code])} />
                  <Row label="Worst stretch" vals={F.map((f) => d.h2h.worst[f.code])} />
                </tbody>
              </table></div>
              <Why>A {d.h2h.years}-year stretch starts every week inside the window. "Came first" counts how often each fund had the best yearly return over that stretch — a steadier sign than one start date, which can flatter whichever fund happened to be ahead on that day.</Why>
            </div>
          )}
          <div className="card">
            <h3>Stocks in common</h3>
            {d.overlap.length > 0 && <table className="tbl"><tbody>{d.overlap.map((o) => <tr key={o.a + o.b}><td style={{ textAlign: 'left' }}>{name(o.a)} + {name(o.b)}</td><td className={o.pct > 50 ? 't-bad' : o.pct > 30 ? 't-warn' : 't-good'}><b>{o.pct.toFixed(1)}%</b> overlap</td><td>{o.common} stocks</td></tr>)}</tbody></table>}
            {d.holdings_pending.length > 0 && <div className="small muted" style={{ marginTop: 4 }}>Holdings not read yet for {d.holdings_pending.map(name).join(', ')}. Open {d.holdings_pending.length > 1 ? 'their fund pages' : 'its fund page'} once (or the fund house's file isn't read by EquityLens), then come back.</div>}
            <Why>Overlap adds up, for each stock both funds own, the smaller of the two weights. Above about 50%, owning both adds little spread.</Why>
          </div>
          <p className="disclaimer">From AMFI NAVs and AMFI's expense-ratio table, worked out by EquityLens. Past returns do not guarantee future returns. Research aid, not investment advice.</p>
        </>
      )}
    </div>
  )
}
