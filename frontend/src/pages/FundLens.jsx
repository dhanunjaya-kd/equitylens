import PdfButton from '../components/PdfButton'
import { useEffect, useMemo, useState, Fragment } from 'react'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, go, num, ok, pct, signed } from '../util'
import { post } from '../components/EntryCard'

// Funds & Bonds → Fund Lens. Every number here is worked out by EquityLens from AMFI NAVs (via mfapi.in, checked
// against AMFI), niftyindices Total Return Indices and AMFI's expense-ratio table. Nothing is copied from a fund site.
const TIP = { background: 'var(--card)', border: '1px solid var(--line)', borderRadius: 8, fontSize: 12 }
const STARTERS = [['118955', 'HDFC Flexi Cap'], ['120716', 'UTI Nifty 50 Index'], ['120403', 'Invesco India Midcap'],
  ['122639', 'Parag Parikh Flexi Cap'], ['119788', 'SBI Gold']]
const rupees = (v) => (ok(v) ? `₹${num(Math.round(v))}` : '—')
const day = (d) => (d ? new Date(`${d}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '—')
const tone = (v) => (!ok(v) ? '' : v >= 0 ? 't-good' : 't-bad')

function Why({ children }) {
  return <div className="small" style={{ background: 'var(--card2)', borderRadius: 8, padding: '8px 10px', marginTop: 8 }}><b>How to read it:</b> {children}</div>
}

export function Search({ initial = '', onPick = null, label = 'Search any mutual fund — name, fund house or AMFI scheme code', id = 'fund-q' }) {
  const [q, setQ] = useState(initial), [rows, setRows] = useState([]), [err, setErr] = useState('')
  useEffect(() => {
    if (q.trim().length < 2) { setRows([]); return undefined }
    const t = setTimeout(() => api(`/api/funds/search?q=${encodeURIComponent(q)}`).then((x) => { setRows(x.rows); setErr('') }).catch((e) => setErr(e.message)), 250)
    return () => clearTimeout(t)
  }, [q])
  return (
    <div style={{ position: 'relative' }}>
      <label htmlFor={id} className="small muted">{label}</label>
      <input id={id} className="input" style={{ width: '100%', marginTop: 4 }} value={q} onChange={(e) => setQ(e.target.value)}
        placeholder="e.g. invesco midcap, parag parikh, 120716" autoComplete="off" />
      {err && <div className="small t-bad" style={{ marginTop: 6 }}>{err}</div>}
      {rows.length > 0 && (
        <div className="card" style={{ position: 'absolute', zIndex: 20, left: 0, right: 0, marginTop: 4, maxHeight: 360, overflowY: 'auto', padding: 4 }}>
          {rows.map((r) => (
            <button key={r.code} className="btn" style={{ display: 'block', width: '100%', textAlign: 'left', border: 0, background: 'transparent', padding: '8px 10px' }}
              onClick={() => { setRows([]); if (onPick) { setQ(r.name); onPick(r) } else go(`funds/${r.code}`) }}>
              <b>{r.name}</b> <span className="small muted">{[r.plan, r.option].filter(Boolean).join(' · ')}</span>
              <div className="small muted">{r.amc} · {r.category || '—'} · NAV ₹{r.nav} on {day(r.date)} · code {r.code}</div>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

function FundAlerts({ code = null }) {
  const [a, setA] = useState(null)
  useEffect(() => { api('/api/funds/alerts').then(setA).catch(() => {}) }, [code])
  if (!a) return null
  const rows = (a.alerts || []).filter((x) => !code || x.code === code)
  if (!code && !(a.watched || []).length) return null
  if (code && !(a.watched || []).some((f) => f.code === code) && !rows.length) return null
  return (
    <div className="card">
      <h3>🔔 {code ? 'Alerts for this fund' : 'Your fund alerts'}</h3>
      {!code && <div className="small muted">Watching: {(a.watched || []).map((f) => <a key={f.code} href={`#/funds/${f.code}`} style={{ marginRight: 10 }}>{f.name}</a>)}</div>}
      {rows.length ? (
        <div style={{ marginTop: 6 }}>{rows.slice(0, code ? 8 : 15).map((x, i) => (
          <div key={i} className="small" style={{ padding: '6px 0', borderTop: '1px solid var(--line)' }}>
            <span className="muted">{x.time}</span>{!code && <> · <b>{x.fund}</b></>} — <span className={x.kind === 'deal' ? (x.side === 'BUY' ? 't-good' : 't-bad') : ''}>{x.text}</span>
          </div>))}</div>
      ) : <div className="small muted" style={{ marginTop: 6 }}>No alerts yet. EquityLens checks every 30 minutes; NSE posts the day's bulk and block deals after the close.</div>}
      <div className="small muted" style={{ marginTop: 6 }}>Telegram copies go out when Telegram alerts are switched on in Settings.{a.last_check ? ` Last check ${a.last_check}.` : ''}</div>
    </div>
  )
}

function WatchButton({ code }) {
  const [on, setOn] = useState(null), [busy, setBusy] = useState(false)
  useEffect(() => { api('/api/funds/alerts').then((a) => setOn((a.watched || []).some((f) => f.code === code))).catch(() => setOn(false)) }, [code])
  if (on === null) return null
  const flip = async () => { setBusy(true); try { const r = await post('/api/funds/watch', { code, on: !on }); setOn(r.watched.some((f) => f.code === code)) } finally { setBusy(false) } }
  return <button className={`btn small ${on ? '' : 'primary'}`} disabled={busy} onClick={flip}>{on ? '🔔 Watching · stop' : '🔔 Watch this fund'}</button>
}

export const TOP_TABS = [
  ['Flexi Cap', 'Equity Scheme - Flexi Cap Fund'], ['Large Cap', 'Equity Scheme - Large Cap Fund'], ['Mid Cap', 'Equity Scheme - Mid Cap Fund'],
  ['Small Cap', 'Equity Scheme - Small Cap Fund'], ['Large & Mid', 'Equity Scheme - Large & Mid Cap Fund'], ['Multi Cap', 'Equity Scheme - Multi Cap Fund'],
  ['ELSS (tax saver)', 'Equity Scheme - ELSS'], ['Focused', 'Equity Scheme - Focused Fund'], ['Value', 'Equity Scheme - Value Fund'],
  ['Aggressive Hybrid', 'Hybrid Scheme - Aggressive Hybrid Fund'],
  // index funds are compared only with funds on the same index: a NASDAQ fund and a gilt index fund are not rivals
  ['Nifty 50 Index', 'Other Scheme - Index Funds', '^(?!.*(next|equal|value|quality|alpha|momentum|low vol|200|500)).*nifty 50 index'],
  ['Nifty Next 50 Index', 'Other Scheme - Index Funds', 'nifty next 50 index'],
]

function TopFunds() {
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
    ? d.funds.filter((f) => f.rank && !f.rank.short).sort((a, b) => b.rank.median_rank - a.rank.median_rank || (b.rank.top_q - a.rank.top_q)).slice(0, 5) : []
  return (
    <div className="card">
      <h3 style={{ marginBottom: 2 }}>Top funds by category · <span style={{ color: 'var(--accent)' }}>{TOP_TABS[tab][0]}</span></h3>
      <div className="small muted" style={{ marginBottom: 8 }}>The five steadiest Direct-Growth funds in each category over the last three years — ranked every week, not on one lucky date. Click a fund for its full page.</div>
      <div className="row" style={{ gap: 6, flexWrap: 'wrap', marginBottom: 8 }}>
        {TOP_TABS.map(([label], i) => <button key={label} className="btn small" aria-pressed={i === tab} onClick={() => setTab(i)}
          style={i === tab ? { background: 'var(--accent)', color: '#06121a', borderColor: 'var(--accent)', fontWeight: 700 } : { opacity: 0.8 }}>{label}</button>)}
      </div>
      {err && <div className="small t-bad">{err}</div>}
      {!err && (!d || d.status === 'loading') && <div className="small muted">Ranking every {TOP_TABS[tab][0]} fund on its daily NAVs… {d?.total ? `${d.done} of ${d.total}` : ''} (first time about a minute; then kept for a day)</div>}
      {d?.status === 'unavailable' && <div className="small muted">Not available: {d.reason}</div>}
      {d?.status === 'ready' && (top.length ? (
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th style={{ textAlign: 'left' }}>#</th><th style={{ textAlign: 'left' }}>Fund</th><th>Rank over 3 yrs</th><th>Weeks in top ¼</th><th>3 yrs, a yr</th><th>5 yrs, a yr</th><th>Worst fall, 5 yrs</th><th>Expense ratio</th></tr></thead>
          <tbody>{top.map((f, i) => (
            <tr key={f.code} onClick={() => go(`funds/${f.code}`)} style={{ cursor: 'pointer' }}>
              <td style={{ textAlign: 'left' }}><b>{i + 1}</b></td>
              <td style={{ textAlign: 'left' }}><a href={`#/funds/${f.code}`}>{f.name.split(' - ')[0]}</a><div className="small muted">{f.amc}</div></td>
              <td><b>{f.rank.median_rank}</b></td><td>{f.rank.top_q}%</td>
              <td className={tone(f.periods['3Y'])}>{ok(f.periods['3Y']) ? pct(f.periods['3Y']) : '—'}</td>
              <td className={tone(f.periods['5Y'])}>{ok(f.periods['5Y']) ? pct(f.periods['5Y']) : '—'}</td>
              <td>{ok(f.worst5) ? pct(f.worst5) : '—'}</td><td>{ok(f.ter) ? `${f.ter}%` : '—'}</td>
            </tr>))}</tbody>
        </table></div>
      ) : <div className="small muted">No fund in this category has three years of history yet.</div>)}
      {d?.status === 'ready' && <div className="small" style={{ marginTop: 6 }}>{match ? <span className="muted">{d.funds.length} {TOP_TABS[tab][0]} funds compared with each other only — for an index fund, lower cost and steadier tracking matter most</span> : <a href={`#/fundleaders/${encodeURIComponent(cat)}`}>See all {d.funds.length} {TOP_TABS[tab][0]} funds →</a>} <span className="muted">· returns to {d.end}</span></div>}
      <Why>Every week of the last three years each fund's 3-year return is ranked against the rest of its category (100 = best). The list sorts by the typical rank, so a fund that was near the top most weeks beats one that is only top today. A high rank is a strong past record, not a promise; check the fall it took and its cost too.</Why>
    </div>
  )
}

function Landing() {
  return (
    <div>
      <div className="card">
        <h3>🧾 Fund Lens</h3>
        <p className="small muted" style={{ marginTop: 0 }}>
          Every Indian mutual fund, judged on its real record: returns over every rolling period against its benchmark, the worst falls and how
          long they took to recover, how it does in good and bad months, what it costs you in rupees, and your own SIP replayed on real NAVs.
        </p>
        <Search />
        <div className="row" style={{ gap: 8, flexWrap: 'wrap', marginTop: 12 }}>
          <span className="small muted">Start with:</span>
          {STARTERS.map(([c, n]) => <button key={c} className="btn small" onClick={() => go(`funds/${c}`)}>{n}</button>)}
        </div>
      </div>
      <TopFunds />
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: 10, marginBottom: 12 }}>
        <a className="card" href="#/myfunds" style={{ margin: 0, textDecoration: 'none', color: 'inherit' }}>
          <b>💼 My Funds</b><div className="small muted">Load your CAMS / KFintech statement: your real return on every fund, what it costs you, and the companies you really own across all of them.</div></a>
        <a className="card" href="#/fundleaders" style={{ margin: 0, textDecoration: 'none', color: 'inherit' }}>
          <b>🏆 Category Leaders</b><div className="small muted">Every fund in a category ranked week by week over three years, not on one lucky date.</div></a>
        <a className="card" href="#/fundcompare" style={{ margin: 0, textDecoration: 'none', color: 'inherit' }}>
          <b>⚖️ Compare Funds</b><div className="small muted">Two to four funds on exactly the same dates: growth, returns, falls, how often each came first, costs and stocks in common.</div></a>
        <a className="card" href="#/bonds" style={{ margin: 0, textDecoration: 'none', color: 'inherit' }}>
          <b>🏛️ Bond Desk</b><div className="small muted">T-Bills, government, state and company bonds that trade on NSE, with exact T-Bill yields.</div></a>
        <a className="card" href="#/etfs" style={{ margin: 0, textDecoration: 'none', color: 'inherit' }}>
          <b>📈 ETF Desk</b><div className="small muted">Every ETF on NSE: price vs NAV, how much trades, how closely each copies its index, gold ETFs vs the gold price.</div></a>
        <a className="card" href="#/fundsguide" style={{ margin: 0, textDecoration: 'none', color: 'inherit' }}>
          <b>📘 Funds, bonds & ETFs: how they work</b><div className="small muted">Why each one, how your money moves, costs, tax and getting it back, side by side with a bank FD.</div></a>
      </div>
      <FundAlerts />
      <p className="disclaimer">Research aid, not investment advice. Past returns do not guarantee future returns.</p>
    </div>
  )
}

function Fact({ k, v, sub }) {
  return (
    <div className="card" style={{ margin: 0, padding: '10px 12px' }}>
      <div className="small muted" style={{ textTransform: 'uppercase', letterSpacing: '.04em', fontSize: 11 }}>{k}</div>
      <div style={{ fontSize: 20, fontWeight: 700 }}>{v}</div>
      {sub && <div className="small muted">{sub}</div>}
    </div>
  )
}

function Summary({ d }) {
  const r3 = d.rolling?.[3], rk = d.risk, worst = d.drawdowns?.top?.[0], bench = d.benchmark?.name
  const lines = []
  const tr = d.tracking
  if (d.index_fund && tr) lines.push(<><b>Tracking:</b> over {num(tr.periods)} rolling 1-year periods it was a median <b>{signed(tr.median, 2, '%')}</b> a year vs {bench} (range {signed(tr.worst, 2, '%')} to {signed(tr.best, 2, '%')}). For an index fund, close to 0 is best: the gap is mostly its costs.</>)
  else if (r3?.beat_pct != null) lines.push(<><b>Consistency:</b> beat {bench} in <b>{r3.beat_pct}%</b> of {num(r3.compared)} rolling 3-year periods ({day(r3.from)} to {day(r3.to)}).</>)
  else if (r3?.count) lines.push(<><b>3-year returns:</b> lowest {pct(r3.min)}, median {pct(r3.median)}, highest {pct(r3.max)} over {num(r3.count)} rolling periods.</>)
  if (worst) lines.push(<><b>Worst fall:</b> {pct(worst.depth)} from {day(worst.peak)} to {day(worst.bottom)}; {worst.recovered ? `back at its old high ${num(worst.days_to_recover)} days later` : 'not yet back at its old high'}.</>)
  if (rk?.downside_capture != null) {
    lines.push(rk.downside_capture < 0
      ? <><b>In falling months:</b> it rose on average while {bench} fell; in rising months it gained {rk.upside_capture}% as much (last {Math.round(rk.months / 12)} years).</>
      : <><b>In falling months:</b> lost {rk.downside_capture}% as much as {bench}; in rising months it gained {rk.upside_capture}% as much (last {Math.round(rk.months / 12)} years).</>)
  }
  if (d.periods?.['5Y']?.fund != null) lines.push(<><b>5 years:</b> {pct(d.periods['5Y'].fund)} a year{d.periods['5Y'].bench != null ? <> vs {pct(d.periods['5Y'].bench)} for {bench}</> : null}.</>)
  if (d.ter?.direct != null) lines.push(<><b>Cost:</b> {d.ter.direct}% a year in the Direct plan{d.ter.regular != null ? <>, {d.ter.regular}% in Regular</> : null} = ₹{num(d.ter.direct * 1000)} a year on every ₹1 lakh.</>)
  if (!lines.length) return null
  return (
    <div className="card">
      <h3>This fund in {lines.length} lines</h3>
      <ol style={{ margin: 0, paddingLeft: 20, lineHeight: 1.7 }}>{lines.map((l, i) => <li key={i}>{l}</li>)}</ol>
      <div className="small muted" style={{ marginTop: 6 }}>Each line is worked out from the numbers further down, not written as an opinion.</div>
    </div>
  )
}

const RANGES = [['1Y', 1], ['3Y', 3], ['5Y', 5], ['10Y', 10], ['Max', 99]]
function Growth({ d }) {
  const [range, setRange] = useState('5Y')
  const pts = useMemo(() => {
    const g = d.growth || []
    if (!g.length) return []
    const yrs = RANGES.find((r) => r[0] === range)[1]
    const last = new Date(`${g[g.length - 1].date}T00:00:00`)
    const cut = new Date(last); cut.setFullYear(cut.getFullYear() - yrs)
    const s = g.filter((p) => new Date(`${p.date}T00:00:00`) >= cut)
    const f0 = s[0]?.fund, b0 = s[0]?.bench
    return s.map((p) => ({ date: p.date, fund: Math.round((10000 * p.fund) / f0), bench: p.bench && b0 ? Math.round((10000 * p.bench) / b0) : null }))
  }, [d, range])
  const last = pts[pts.length - 1]
  return (
    <div className="card">
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <h3 style={{ margin: 0 }}>₹10,000 invested {pts[0] ? `on ${day(pts[0].date)}` : ''}</h3>
        <div className="row" style={{ gap: 4 }}>{RANGES.map(([k]) => <button key={k} className={`btn small${k === range ? ' primary' : ''}`} onClick={() => setRange(k)}>{k}</button>)}</div>
      </div>
      <ResponsiveContainer width="100%" height={280}>
        <LineChart data={pts}>
          <CartesianGrid stroke="var(--grid)" strokeDasharray="3 3" />
          <XAxis dataKey="date" stroke="var(--muted)" fontSize={10} tickFormatter={(x) => x.slice(0, 7)} minTickGap={40} />
          <YAxis stroke="var(--muted)" fontSize={10} width={70} tickFormatter={(v) => `₹${num(v)}`} domain={['auto', 'auto']} />
          <Tooltip contentStyle={TIP} formatter={(v) => rupees(v)} labelFormatter={day} />
          <Legend wrapperStyle={{ fontSize: 11 }} />
          <Line isAnimationActive={false} type="monotone" dataKey="fund" name="This fund" stroke="var(--accent)" strokeWidth={2.2} dot={false} />
          {d.benchmark?.name && <Line isAnimationActive={false} type="monotone" dataKey="bench" name={d.benchmark.name} stroke="var(--muted)" strokeDasharray="5 4" strokeWidth={1.6} dot={false} />}
        </LineChart>
      </ResponsiveContainer>
      {last && <div className="small">Today: <b>{rupees(last.fund)}</b> in this fund{last.bench ? <> vs <b>{rupees(last.bench)}</b> in {d.benchmark.name}</> : null}.</div>}
      <Why>{d.benchmark?.name ? 'if the coloured line ends above the grey one, the fund earned more than simply holding the index (dividends included, because a Total Return Index is used).' : 'the line shows what ₹10,000 put in on the first day would be worth on each later day, costs already taken out. No NSE index is matched to this category, so there is no index line to compare with.'}</Why>
    </div>
  )
}

function Periods({ d }) {
  const rows = Object.entries(d.periods || {}).filter(([, v]) => v.fund != null).map(([k, v]) => ({ k, fund: v.fund, bench: v.bench, ann: v.annualised }))
  return (
    <div className="card" style={{ flex: '1 1 420px', minWidth: 0 }}>
      <h3>Returns by period</h3>
      <ResponsiveContainer width="100%" height={230}>
        <BarChart data={rows}>
          <CartesianGrid stroke="var(--grid)" strokeDasharray="3 3" />
          <XAxis dataKey="k" stroke="var(--muted)" fontSize={11} />
          <YAxis stroke="var(--muted)" fontSize={10} width={44} tickFormatter={(v) => `${v}%`} />
          <Tooltip contentStyle={TIP} formatter={(v) => pct(v)} />
          <Legend wrapperStyle={{ fontSize: 11 }} />
          <ReferenceLine y={0} stroke="var(--muted)" />
          <Bar isAnimationActive={false} dataKey="fund" name="This fund" fill="var(--accent)" />
          {d.benchmark?.name && <Bar isAnimationActive={false} dataKey="bench" name={d.benchmark.name} fill="var(--muted)" />}
        </BarChart>
      </ResponsiveContainer>
      <div className="small muted">1 year and longer: a year (CAGR). Shorter: plain change. Up to {day(d.periods?.['1Y']?.to)}.</div>
    </div>
  )
}

function Rolling({ d }) {
  const [y, setY] = useState(3)
  const r = d.rolling?.[y] || {}
  return (
    <div className="card" style={{ flex: '1 1 520px', minWidth: 0 }}>
      <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <h3 style={{ margin: 0 }}>Consistency: every rolling {y}-year return</h3>
        <div className="row" style={{ gap: 4 }}>{[1, 3, 5].map((k) => <button key={k} className={`btn small${k === y ? ' primary' : ''}`} onClick={() => setY(k)}>{k}Y</button>)}</div>
      </div>
      {r.count ? (
        <>
          <div className="small" style={{ margin: '6px 0' }}>
            {r.beat_pct != null && !d.index_fund && <>Beat {d.benchmark.name} in <b className={r.beat_pct >= 50 ? 't-good' : 't-bad'}>{r.beat_pct}%</b> of {num(r.compared)} periods · </>}
            {d.index_fund && d.tracking && <>Index fund: a median <b>{signed(d.tracking.median, 2, '%')}</b> a year vs {d.benchmark.name} over rolling 1-year periods (the gap is mostly costs) · </>}
            lowest <b>{pct(r.min)}</b> · median <b>{pct(r.median)}</b> · highest <b>{pct(r.max)}</b> a year
          </div>
          <ResponsiveContainer width="100%" height={230}>
            <LineChart data={r.points}>
              <CartesianGrid stroke="var(--grid)" strokeDasharray="3 3" />
              <XAxis dataKey="date" stroke="var(--muted)" fontSize={10} tickFormatter={(x) => x.slice(0, 7)} minTickGap={40} />
              <YAxis stroke="var(--muted)" fontSize={10} width={44} tickFormatter={(v) => `${v}%`} />
              <Tooltip contentStyle={TIP} formatter={(v) => pct(v)} labelFormatter={(x) => `${y} years to ${day(x)}`} />
              <ReferenceLine y={0} stroke="var(--muted)" />
              <Line isAnimationActive={false} type="monotone" dataKey="fund" name="This fund" stroke="var(--accent)" strokeWidth={2} dot={false} />
              {d.benchmark?.name && <Line isAnimationActive={false} type="monotone" dataKey="bench" name={d.benchmark.name} stroke="var(--muted)" strokeDasharray="5 4" dot={false} />}
            </LineChart>
          </ResponsiveContainer>
          <Why>each point is what someone who invested {y} years before that date earned a year.{d.benchmark?.name ? " A fund that stays above the grey line most of the time is reliably better, not just lucky on today's date." : ' A narrow band means the result did not depend much on when you started.'}</Why>
        </>
      ) : <div className="small muted">Not enough history yet for {y}-year periods.</div>}
    </div>
  )
}

function Falls({ d }) {
  const dd = d.drawdowns || {}
  return (
    <div className="card" style={{ flex: '999 1 560px', minWidth: 0 }}>
      <h3>How deep the falls went</h3>
      <ResponsiveContainer width="100%" height={200}>
        <AreaChart data={(dd.underwater || []).map(([date, v]) => ({ date, v }))}>
          <CartesianGrid stroke="var(--grid)" strokeDasharray="3 3" />
          <XAxis dataKey="date" stroke="var(--muted)" fontSize={10} tickFormatter={(x) => x.slice(0, 7)} minTickGap={40} />
          <YAxis stroke="var(--muted)" fontSize={10} width={44} tickFormatter={(v) => `${v}%`} />
          <Tooltip contentStyle={TIP} formatter={(v) => pct(v)} labelFormatter={day} />
          <Area isAnimationActive={false} type="monotone" dataKey="v" name="Below its previous high" stroke="var(--bad)" fill="var(--bad)" fillOpacity={0.18} />
        </AreaChart>
      </ResponsiveContainer>
      <div className="tbl-wrap" style={{ marginTop: 8 }}>
        <table className="tbl">
          <thead><tr><th style={{ textAlign: 'left' }}>Fall</th><th>From the high on</th><th>Bottom on</th><th>Days falling</th><th>Back at the high</th></tr></thead>
          <tbody>{(dd.top || []).map((e) => (
            <tr key={e.peak}><td style={{ textAlign: 'left' }} className="t-bad"><b>{pct(e.depth)}</b></td><td>{day(e.peak)}</td><td>{day(e.bottom)}</td><td>{num(e.days_down)}</td>
              <td>{e.recovered ? `${day(e.recovered)} (${num(e.days_to_recover)} days)` : 'not yet'}</td></tr>
          ))}</tbody>
        </table>
      </div>
      <div className="small muted" style={{ marginTop: 6 }}>Today it is {ok(dd.current) ? `${Math.abs(dd.current).toFixed(1)}%` : '—'} below its highest NAV. Ulcer Index {dd.ulcer ?? '—'} (lower = shallower, shorter falls).</div>
    </div>
  )
}

function Risk({ d }) {
  const r = d.risk
  if (!r) return <div className="card" style={{ flex: '1 1 340px' }}><h3>Good and bad months</h3><div className="small muted">Needs at least 12 months of history.</div></div>
  const bar = (v, color) => <div style={{ height: 10, background: 'var(--card2)', borderRadius: 5, marginTop: 4 }}><div style={{ width: `${Math.min(100, (v || 0) / 1.5)}%`, height: 10, background: color, borderRadius: 5 }} /></div>
  return (
    <div className="card" style={{ flex: '1 1 340px' }}>
      <h3>Good and bad months</h3>
      <div className="small muted" style={{ marginTop: -6 }}>{day(r.from)} to {day(r.to)} · {r.months} months{d.benchmark?.name ? ` · vs ${d.benchmark.name}` : ''}</div>
      {r.upside_capture != null && <div style={{ marginTop: 10 }}><div className="row" style={{ justifyContent: 'space-between' }}><span>Gains captured in rising months</span><b>{r.upside_capture}%</b></div>{bar(r.upside_capture, 'var(--good)')}</div>}
      {r.downside_capture != null && <div style={{ marginTop: 10 }}><div className="row" style={{ justifyContent: 'space-between' }}><span>Losses taken in falling months</span><b>{r.downside_capture}%</b></div>{bar(r.downside_capture, 'var(--bad)')}{r.downside_capture < 0 && <div className="small muted">Below zero: on average it rose in the months the index fell.</div>}</div>}
      <div className="small" style={{ marginTop: 10, lineHeight: 1.7 }}>
        Volatility <b>{pct(r.volatility)}</b> a year · Sortino <b>{r.sortino ?? '—'}</b>{r.beta != null && <> · Beta <b>{r.beta}</b></>}<br />
        Best month <b className="t-good">{signed(r.best_month, 1, '%')}</b> · worst <b className="t-bad">{signed(r.worst_month, 1, '%')}</b> · up in <b>{r.positive_months}%</b> of months
        {r.beat_months_pct != null && <> · beat the index in <b>{r.beat_months_pct}%</b> of months</>}
      </div>
      <Why>above 100% in rising months and below 100% in falling months means it gains more than the index when markets rise and loses less when they fall.</Why>
    </div>
  )
}

function Cost({ d }) {
  const [amt, setAmt] = useState(100000)
  const t = d.ter
  return (
    <div className="card" style={{ flex: '1 1 340px' }}>
      <h3>What it costs you</h3>
      {t ? (
        <>
          <div className="row" style={{ gap: 18, flexWrap: 'wrap' }}>
            <div><div className="small muted">Direct plan</div><div style={{ fontSize: 22, fontWeight: 700 }}>{t.direct ?? '—'}%</div></div>
            <div><div className="small muted">Regular plan</div><div style={{ fontSize: 22, fontWeight: 700 }}>{t.regular ?? '—'}%</div></div>
          </div>
          <label className="small muted" htmlFor="cost-amt" style={{ display: 'block', marginTop: 10 }}>On an amount of</label>
          <input id="cost-amt" className="input" type="number" min="0" step="1000" value={amt} onChange={(e) => setAmt(+e.target.value || 0)} style={{ width: 160 }} />
          <div className="small" style={{ marginTop: 8 }}>
            Direct: <b>{rupees((amt * (t.direct || 0)) / 100)}</b> a year{t.regular != null && t.direct != null && <> · Regular: <b>{rupees((amt * t.regular) / 100)}</b> a year, <b>{rupees((amt * (t.regular - t.direct)) / 100)}</b> more</>}
          </div>
          <div className="small muted" style={{ marginTop: 6 }}>AMFI's table for {t.month} ({t.name}). <span className="src-note">Source: AMFI TER of MF schemes.</span></div>
        </>
      ) : <div className="small muted">This scheme wasn't found in AMFI's latest expense-ratio table, so no cost is shown.</div>}
    </div>
  )
}

function Sip({ d }) {
  const [f, setF] = useState({ amount: 5000, day: 8, start: '', step: 0 })
  const [res, setRes] = useState(null), [busy, setBusy] = useState(false), [err, setErr] = useState('')
  const from = d.history?.from
  const run = () => {
    setBusy(true); setErr('')
    const start = f.start || from
    api(`/api/funds/scheme/${d.scheme.code}/sip?amount=${f.amount}&day=${f.day}&start=${start}&step_up=${f.step}`)
      .then(setRes).catch((e) => setErr(e.message)).finally(() => setBusy(false))
  }
  const s = res?.fund, b = res?.bench
  return (
    <div className="card">
      <h3>Your SIP in this fund, replayed on real NAVs</h3>
      <div className="row" style={{ gap: 10, flexWrap: 'wrap', alignItems: 'flex-end' }}>
        <label className="small">Monthly ₹<br /><input className="input" type="number" min="100" value={f.amount} onChange={(e) => setF({ ...f, amount: +e.target.value })} style={{ width: 110 }} /></label>
        <label className="small">On day<br /><input className="input" type="number" min="1" max="28" value={f.day} onChange={(e) => setF({ ...f, day: +e.target.value })} style={{ width: 70 }} /></label>
        <label className="small">From<br /><input className="input" type="date" min={from} value={f.start || from || ''} onChange={(e) => setF({ ...f, start: e.target.value })} /></label>
        <label className="small">Step-up a year %<br /><input className="input" type="number" min="0" max="100" value={f.step} onChange={(e) => setF({ ...f, step: +e.target.value })} style={{ width: 80 }} /></label>
        <button className="btn primary" disabled={busy} onClick={run}>{busy ? 'Replaying…' : '▶ Replay'}</button>
      </div>
      {err && <div className="small t-bad" style={{ marginTop: 8 }}>{err}</div>}
      {s && (
        <div style={{ marginTop: 12 }}>
          <div className="row" style={{ gap: 18, flexWrap: 'wrap' }}>
            <div><div className="small muted">{s.instalments} instalments from {day(s.first)}</div><div style={{ fontSize: 20, fontWeight: 700 }}>{rupees(s.invested)} in</div></div>
            <div><div className="small muted">Worth on {day(s.valued_on)}</div><div style={{ fontSize: 20, fontWeight: 700 }}>{rupees(s.value)}</div></div>
            <div><div className="small muted">Your XIRR</div><div style={{ fontSize: 20, fontWeight: 700 }} className={tone(s.xirr)}>{pct(s.xirr)}</div></div>
            {b && <div><div className="small muted">Same SIP in {res.bench_name}</div><div style={{ fontSize: 20, fontWeight: 700 }}>{rupees(b.value)} · {pct(b.xirr)}</div></div>}
          </div>
          <div className="small muted" style={{ marginTop: 6 }}>Each instalment buys at the first NAV on or after day {f.day} of the month. Last instalments: {s.rows.slice(-3).map((r) => `${day(r.date)} ₹${num(r.amount)} at NAV ${r.nav}`).join(' · ')}</div>
        </div>
      )}
    </div>
  )
}

function Deals({ d, matched }) {
  const rows = matched || d.deals || []
  const hasMatch = !!matched
  return (
    <div className="card">
      <h3>Big buys and sells by {d.scheme.amc || 'this fund house'} (last 120 days)</h3>
      {rows.length ? (
        <div className="tbl-wrap">
          <table className="tbl">
            <thead><tr><th style={{ textAlign: 'left' }}>Date</th><th style={{ textAlign: 'left' }}>Stock</th><th>Side</th><th>Shares</th><th>Price</th><th>Value</th><th style={{ textAlign: 'left' }}>As named by NSE</th>{hasMatch && <th>In this fund?</th>}</tr></thead>
            <tbody>{rows.slice(0, 15).map((r, i) => (
              <tr key={i}><td style={{ textAlign: 'left' }}>{day(r.date)}</td><td style={{ textAlign: 'left' }}><a href={`#/stock/${r.symbol}`}>{r.symbol}</a></td>
                <td className={r.side === 'BUY' ? 't-good' : 't-bad'}>{r.side}</td><td>{num(r.qty)}</td><td>₹{num(r.price, 2)}</td><td>₹{num(r.value, 2)} Cr</td><td style={{ textAlign: 'left' }} className="small">{r.client} · {r.kind}</td>
                {hasMatch && <td className={r.in_fund ? 't-good' : 'muted'}>{r.in_fund ? `Yes · ${r.fund_pct.toFixed(2)}%` : 'Not held'}</td>}</tr>
            ))}</tbody>
          </table>
        </div>
      ) : <div className="small muted">No bulk or block deals by this fund house in the days EquityLens has kept so far (Smart Money keeps every day's deals from the first time it is opened).</div>}
      <Why>NSE names the fund <i>house</i>, not the scheme, so a deal may be for another of its funds. {hasMatch
        ? <>“In this fund?” checks each stock against this fund's latest monthly holdings: “Yes” means this scheme held the stock at month end (its weight shown), so the deal could be for it; “Not held” means the deal was for another scheme, or the stock was bought after month end.</>
        : <>Once this fund's monthly holdings load (below), each deal is checked against them.</>}</Why>
    </div>
  )
}


const PIE = ['#0f9d8a', '#3b82f6', '#f59e0b', '#ef4444', '#8b5cf6', '#14b8a6', '#ec4899', '#84cc16', '#64748b', '#a3a3a3']
const CAPS = [['large', 'Large', '#0f9d8a'], ['mid', 'Mid', '#3b82f6'], ['small', 'Small', '#f59e0b'], ['foreign', 'Foreign', '#8b5cf6'], ['unranked', 'Not ranked', '#94a3b8']]
const mon = (m) => (m ? new Date(`${m}-01T00:00:00`).toLocaleDateString('en-IN', { month: 'long', year: 'numeric' }) : '—')
const sh = (v) => (ok(v) ? num(Math.round(v)) : '—')

function useHoldings(code) {
  const [h, setH] = useState(null), [err, setErr] = useState('')
  useEffect(() => {
    let alive = true, t = null
    const load = () => api(`/api/funds/scheme/${code}/holdings`).then((x) => {
      if (!alive) return
      setH(x); setErr('')
      if (x.status === 'loading') t = setTimeout(load, 3000)
    }).catch((e) => alive && setErr(e.message))
    setH(null); load()
    return () => { alive = false; clearTimeout(t) }
  }, [code])
  return [h, err]
}

function Holdings({ h, err, d }) {
  if (err) return <div className="card"><h3>What it holds</h3><div className="small t-bad">{err}</div></div>
  if (!h || h.status === 'loading') return <div className="card"><h3>What it holds</h3><div className="small muted">Reading {d.scheme.amc}'s own monthly portfolio file… The first time, the file is downloaded (some fund houses post one large file for all their schemes), so this can take up to a minute.</div></div>
  if (h.status !== 'ready') return <div className="card"><h3>What it holds</h3><div className="small muted">Holdings not available: {h.reason}</div></div>
  const sec = h.sectors || [], mix = h.mix || {}
  const capRow = [CAPS.reduce((o, [k]) => ({ ...o, [k]: mix[k] || 0 }), { name: 'Shares' })]
  return (
    <>
      <div className="card">
        <h3 style={{ marginBottom: 2 }}>What it holds · {day(h.as_of)}</h3>
        <div className="small muted">From {h.house_label}'s monthly portfolio for {mon(h.month)}{h.scheme_in_file ? ` (“${h.scheme_in_file}”)` : ''}.</div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 10, margin: '10px 0' }}>
          <Fact k="Stocks held" v={num(h.counts.stocks)} sub={h.counts.foreign ? `${h.counts.foreign} of them outside India` : null} />
          <Fact k="In shares" v={`${h.totals.equity.toFixed(1)}%`} sub={`rest ${h.totals.other.toFixed(1)}%: cash, debt, others`} />
          <Fact k="Top 10 together" v={`${h.top10_pct.toFixed(1)}%`} sub={h.top10_pct > 60 ? 'concentrated' : h.top10_pct < 35 ? 'widely spread' : 'moderate'} />
          {(mix.foreign || 0) > 50
            ? <Fact k="Foreign shares" v={`${(mix.foreign || 0).toFixed(1)}%`} sub="outside AMFI's Indian large / mid / small list" />
            : <Fact k="Large / Mid / Small" v={h.cap_source ? `${(mix.large || 0).toFixed(0)} / ${(mix.mid || 0).toFixed(0)} / ${(mix.small || 0).toFixed(0)}` : '—'} sub={h.cap_source ? `% of the fund${(mix.foreign || 0) >= 1 ? ` · foreign ${(mix.foreign || 0).toFixed(1)}%` : ''}` : 'AMFI list not loaded'} />}
        </div>
        <div className="row" style={{ gap: 16, flexWrap: 'wrap', alignItems: 'flex-start' }}>
          <div style={{ flex: '2 1 460px', minWidth: 0 }}>
            <div className="tbl-wrap">
              <table className="tbl">
                <thead><tr><th style={{ textAlign: 'left' }}>Top 10 stock</th><th style={{ textAlign: 'left' }}>Industry</th><th>Size</th><th>Shares held</th><th>% of fund</th></tr></thead>
                <tbody>{(h.top10 || []).map((r) => (
                  <tr key={r.isin}><td style={{ textAlign: 'left' }}><b>{r.name}</b></td><td style={{ textAlign: 'left' }} className="small">{r.industry}</td>
                    <td className="small">{r.cap || '—'}</td><td>{sh(r.qty)}</td>
                    <td><div className="row" style={{ gap: 6, alignItems: 'center', justifyContent: 'flex-end' }}><span style={{ display: 'inline-block', height: 8, width: Math.max(2, r.pct * 6), background: 'var(--accent)', borderRadius: 4 }} />{r.pct.toFixed(2)}%</div></td></tr>
                ))}</tbody>
              </table>
            </div>
          </div>
          <div style={{ flex: '1 1 300px', minWidth: 0 }}>
            <div className="small"><b>Sectors</b> (share of the whole fund)</div>
            <ResponsiveContainer width="100%" height={220}>
              <PieChart>
                <Pie data={sec} dataKey="pct" nameKey="name" innerRadius={55} outerRadius={90} isAnimationActive={false}>
                  {sec.map((x, i) => <Cell key={x.name} fill={PIE[i % PIE.length]} />)}
                </Pie>
                <Tooltip contentStyle={TIP} formatter={(v) => `${v.toFixed(2)}%`} />
              </PieChart>
            </ResponsiveContainer>
            <div className="small">{sec.map((x, i) => (
              <div key={x.name} className="row" style={{ gap: 6, alignItems: 'center' }}><span style={{ width: 10, height: 10, borderRadius: 2, background: PIE[i % PIE.length], display: 'inline-block' }} />
                <span style={{ flex: 1 }}>{x.name}</span><b>{x.pct.toFixed(1)}%</b></div>))}</div>
          </div>
        </div>
        {h.cap_source && (
          <div style={{ marginTop: 12 }}>
            <div className="small"><b>Company size</b> (AMFI's list: top 100 companies by market value are large, 101–250 mid, the rest small)</div>
            <ResponsiveContainer width="100%" height={60}>
              <BarChart data={capRow} layout="vertical" margin={{ left: 0, right: 0 }}>
                <XAxis type="number" hide domain={[0, 100]} /><YAxis type="category" dataKey="name" hide />
                <Tooltip contentStyle={TIP} formatter={(v) => `${v.toFixed(1)}%`} />
                {CAPS.map(([k, label, c]) => <Bar key={k} dataKey={k} name={label} stackId="a" fill={c} isAnimationActive={false} />)}
              </BarChart>
            </ResponsiveContainer>
            <div className="small row" style={{ gap: 12, flexWrap: 'wrap' }}>{CAPS.filter(([k]) => mix[k]).map(([k, label, c]) => (
              <span key={k}><span style={{ width: 10, height: 10, borderRadius: 2, background: c, display: 'inline-block', marginRight: 4 }} />{label} {mix[k].toFixed(1)}%</span>))}</div>
          </div>
        )}
        <Why>Every line comes from the fund house's own month-end portfolio file. Percentages are of the fund's net assets; whatever is not in shares sits in cash, government bills, debt or arbitrage positions.</Why>
      </div>
      <Changes h={h} />
      <LabelCheck h={h} d={d} />
    </>
  )
}

function ChangeTable({ title, rows, kind }) {
  if (!rows?.length) return null
  return (
    <div style={{ flex: '1 1 440px', minWidth: 0, overflowX: 'auto' }}>
      <div className="small" style={{ margin: '8px 0 4px' }}><b>{title}</b></div>
      <table className="tbl" style={{ width: '100%' }}><tbody>{rows.slice(0, 8).map((r) => (
        <tr key={r.isin}><td style={{ textAlign: 'left', whiteSpace: 'normal' }}>{r.name}</td>
          <td className="small" style={{ whiteSpace: 'nowrap' }}>{kind === 'new' ? `${sh(r.qty_now)} shares` : kind === 'exited' ? `sold all ${sh(r.qty_before)}` : `${sh(r.qty_before)} → ${sh(r.qty_now)}`}</td>
          <td className={kind === 'new' || kind === 'added' ? 't-good' : 't-bad'} style={{ whiteSpace: 'nowrap' }} title={kind === 'added' || kind === 'trimmed' ? 'change in the number of shares held' : undefined}>{kind === 'new' ? `${r.pct_now.toFixed(2)}%` : kind === 'exited' ? `was ${r.pct_before.toFixed(2)}%` : `${r.change_pct > 0 ? '+' : ''}${r.change_pct}%`}</td></tr>
      ))}</tbody></table>
    </div>
  )
}

function Changes({ h }) {
  const c = h.changes
  return (
    <div className="card">
      <h3>What it bought and sold{h.prev_month ? ` · ${mon(h.prev_month)} → ${mon(h.month)}` : ''}</h3>
      {!c ? <div className="small muted">Only one month's file could be read so far, so there is nothing to compare yet.</div> : (
        <>
          <div className="small">New: <b className="t-good">{c.counts.new}</b> · Added to: <b className="t-good">{c.counts.added}</b> · Cut: <b className="t-bad">{c.counts.trimmed}</b> · Sold completely: <b className="t-bad">{c.counts.exited}</b></div>
          <div className="row" style={{ gap: 16, flexWrap: 'wrap', alignItems: 'flex-start' }}>
            <ChangeTable title="New stocks" rows={c.new} kind="new" />
            <ChangeTable title="Sold completely" rows={c.exited} kind="exited" />
            <ChangeTable title="Bought more (shares held: before → now, change)" rows={c.added} kind="added" />
            <ChangeTable title="Cut (shares held: before → now, change)" rows={c.trimmed} kind="trimmed" />
          </div>
          <Why>Counted in shares held at the two month ends, so price moves do not count as buying or selling. A split or bonus issue also changes the share count; check the company's corporate actions if a change looks too large.</Why>
        </>
      )}
    </div>
  )
}

function LabelCheck({ h, d }) {
  const l = h.label
  return (
    <div className="card">
      <h3>Label Check — is it really {(() => { const c = (d.scheme.category?.split('-').pop()?.trim() || 'fund of its kind').replace(/Funds$/, 'Fund'); return `${/^[AEIOU]/i.test(c) ? 'an' : 'a'} ${c}` })()}?</h3>
      {!l ? <div className="small muted">SEBI's rule for this category is not a share-size rule, so there is nothing to check here.</div> : (
        <>
          <div className={l.ok ? 't-good' : l.ok === false ? 't-bad' : ''} style={{ fontWeight: 600 }}>{l.ok ? 'Meets SEBI’s rule for its category' : l.ok === false ? 'Below SEBI’s rule for its category this month' : 'Cannot be settled from AMFI’s list alone (see the note)'}</div>
          <table className="tbl" style={{ marginTop: 6 }}><tbody>{l.checks.map((c) => (<Fragment key={c.what}>
            <tr><td style={{ textAlign: 'left' }}>{c.what}</td><td><b>{c.what.includes('stocks') ? c.actual : `${c.actual}%`}</b></td><td className={c.ok ? 't-good' : c.ok === false ? 't-bad' : 't-warn'}>{c.ok ? '✓' : c.ok === false ? '✗' : '?'}</td></tr>
            {c.note && <tr><td colSpan={3} className="small muted" style={{ textAlign: 'left' }}>{c.note}</td></tr>}</Fragment>
          ))}</tbody></table>
          {l.note && <div className="small muted" style={{ marginTop: 4 }}>{l.note}</div>}
          <Why>SEBI fixes how much of each category's money must sit in which shares (for example a Large Cap fund at least 80% in the 100 largest companies). Measured here on the month-end holdings against net assets; SEBI measures against total assets, so a value within a point of the line can differ.</Why>
        </>
      )}
    </div>
  )
}

function Overlap({ d }) {
  const [other, setOther] = useState(null), [o, setO] = useState(null), [err, setErr] = useState('')
  useEffect(() => {
    if (!other) return undefined
    let alive = true, t = null
    const load = () => api(`/api/funds/overlap?a=${d.scheme.code}&b=${other.code}`).then((x) => {
      if (!alive) return
      setO(x); setErr('')
      if (x.status === 'loading') t = setTimeout(load, 3000)
    }).catch((e) => alive && setErr(e.message))
    setO(null); load()
    return () => { alive = false; clearTimeout(t) }
  }, [other, d.scheme.code])
  return (
    <div className="card">
      <h3>Overlap with another fund</h3>
      <Search id="ov-q" label="Pick a second fund to see how many of the same stocks they own" onPick={setOther} />
      {err && <div className="small t-bad" style={{ marginTop: 6 }}>{err}</div>}
      {other && (!o || o.status === 'loading') && <div className="small muted" style={{ marginTop: 8 }}>Reading both funds' monthly holdings…</div>}
      {o?.status === 'unavailable' && <div className="small muted" style={{ marginTop: 8 }}>Not available: {o.reason}</div>}
      {o?.status === 'ready' && (
        <div style={{ marginTop: 10 }}>
          <div><b style={{ fontSize: 22 }} className={o.overlap_pct > 50 ? 't-bad' : o.overlap_pct > 30 ? 't-warn' : 't-good'}>{o.overlap_pct.toFixed(1)}%</b> overlap · {o.common} stocks in common ({o.a_stocks} and {o.b_stocks} stocks held)</div>
          <div className="tbl-wrap" style={{ marginTop: 6 }}>
            <table className="tbl"><thead><tr><th style={{ textAlign: 'left' }}>Stock</th><th>In this fund</th><th>In the other</th></tr></thead>
              <tbody>{o.rows.slice(0, 12).map((r) => <tr key={r.isin}><td style={{ textAlign: 'left' }}>{r.name}</td><td>{r.a.toFixed(2)}%</td><td>{r.b.toFixed(2)}%</td></tr>)}</tbody></table>
          </div>
          <Why>Overlap adds up, for each stock both funds own, the smaller of the two weights. Above about 50%, holding both funds gives little extra spread. Months compared: {mon(o.a_month)} and {mon(o.b_month)}.</Why>
        </div>
      )}
    </div>
  )
}

function Managers({ d }) {
  const [m, setM] = useState(null), [err, setErr] = useState('')
  useEffect(() => {
    let alive = true, t = null
    const load = () => api(`/api/funds/scheme/${d.scheme.code}/managers`).then((x) => {
      if (!alive) return
      setM(x); setErr('')
      if (x.status === 'loading') t = setTimeout(load, 4000)
    }).catch((e) => alive && setErr(e.message))
    setM(null); load()
    return () => { alive = false; clearTimeout(t) }
  }, [d.scheme.code])
  const cell = (r, k) => {
    const v = r[k]
    if (!v || v.fund == null) return <td className="muted">—</td>
    const beat = v.bench != null ? v.fund > v.bench : null
    return <td><span className={tone(v.fund)}>{pct(v.fund)}</span>{v.bench != null && <div className={`small ${beat ? 't-good' : 't-bad'}`}>index {pct(v.bench)}</div>}</td>
  }
  return (
    <div className="card">
      <h3>Who runs it — fund managers and their record</h3>
      {err && <div className="small t-bad">{err}</div>}
      {!err && (!m || m.status === 'loading') && <div className="small muted">Looking up the managers and every other {d.scheme.amc} fund they run… The first time, each of the fund house's schemes is checked once (about a minute).</div>}
      {m?.status === 'unavailable' && <div className="small muted">Not available: {m.reason}</div>}
      {m?.status === 'ready' && (
        <>
          <div className="row" style={{ gap: 6, flexWrap: 'wrap', marginBottom: 6 }}>{m.managers.map((n) => <span key={n} className="chip"><b>{n}</b></span>)}</div>
          {m.risk && <div className="small muted">Riskometer: {m.risk}{m.objective ? ` · Aim: ${m.objective}` : ''}</div>}
          {m.people.map((p) => (
            <div key={p.name} style={{ marginTop: 12 }}>
              <div style={{ fontWeight: 600 }}>{p.name} <span className="small muted">· runs {p.funds.length} {p.funds.length === 1 ? 'fund' : 'funds'} at {d.scheme.amc}{p.with3 ? ` · beat its NSE index over 3 years in ${p.beat3} of ${p.with3}` : ''}</span></div>
              <div className="tbl-wrap" style={{ marginTop: 4 }}>
                <table className="tbl"><thead><tr><th style={{ textAlign: 'left' }}>Fund (Direct, Growth)</th><th>1 year</th><th>3 years, a year</th><th>5 years, a year</th></tr></thead>
                  <tbody>{p.funds.map((r) => (
                    <tr key={r.code} style={r.this ? { background: 'var(--card2)' } : null}>
                      <td style={{ textAlign: 'left' }}><a href={`#/funds/${r.code}`}>{r.name}</a>{r.this && <span className="small muted"> · this fund</span>}<div className="small muted">{r.category?.split('-').pop()?.trim()}{r.since ? ` · NAV from ${day(r.since)}` : ''}</div></td>
                      {cell(r, '1Y')}{cell(r, '3Y')}{cell(r, '5Y')}
                    </tr>))}</tbody></table>
              </div>
            </div>
          ))}
          {m.house_failed > 0 && <div className="small t-warn" style={{ marginTop: 6 }}>{m.house_failed} of {m.house_total} {d.scheme.amc} schemes could not be checked this time, so a manager's list may be short.</div>}
          <Why>Each row is worked out here from the fund's own daily NAVs; "index" is the NSE Total Return Index for that fund's category, over the same dates. {m.note} Funds with a different benchmark style (debt, hybrid, international) have no index shown.</Why>
          <div className="small muted src-note" style={{ marginTop: 4 }}>Manager names: Kuvera's public scheme file (NAV date {day(m.kuvera_nav_date)}), read {m.built}.</div>
        </>
      )}
    </div>
  )
}

function Fund({ code }) {
  const [d, setD] = useState(null), [err, setErr] = useState('')
  const [h, herr] = useHoldings(code)
  useEffect(() => { setD(null); setErr(''); api(`/api/funds/scheme/${code}`).then(setD).catch((e) => setErr(e.message)) }, [code])
  if (err) return <div className="card"><Search /><div className="t-bad" style={{ marginTop: 10 }}>{err}</div></div>
  if (!d) return <div className="card"><div className="small muted">Loading the fund… The first time a benchmark is opened, its full history since 2013 is downloaded once (about half a minute).</div></div>
  const s = d.scheme, p = d.periods || {}
  return (
    <div>
      <div className="card"><Search /></div>
      <div className="card">
        <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
          {s.category && <span className="chip">{s.category}</span>}
          {(s.plan || s.option) && <span className="chip">{[s.plan, s.option].filter(Boolean).join(' · ')}</span>}
          {d.benchmark?.name && <span className="chip">Compared with {d.benchmark.name}</span>}
        </div>
        <div className="row" style={{ gap: 10, alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap' }}>
          <h2 style={{ margin: '8px 0 2px' }}>{s.name}</h2><WatchButton code={s.code} /> <a className="btn ghost small" href={`#/fundcompare/${s.code}`}>Compare with…</a> {s.category && <a className="btn ghost small" href={`#/fundleaders/${encodeURIComponent(s.category)}`}>Category ranking</a>} <PdfButton url={`/api/report/fund/${s.code}`} title="Download a detailed PDF report: returns, consistency, SIP replay, risk, portfolio, changes, managers" />
        </div>
        <div className="small muted">{s.amc} · AMFI code {s.code}{s.isin ? ` · ISIN ${s.isin}` : ''} · NAV history {day(d.history.from)} to {day(d.history.to)}</div>
        {!d.direct_growth && <div className="small t-warn" style={{ marginTop: 6 }}>This is not a Direct-Growth plan. Search the same fund to open its Direct-Growth plan for the lowest cost.</div>}
        {d.benchmark?.note && <div className="small muted" style={{ marginTop: 6 }}>{d.benchmark.note}</div>}
        {d.benchmark?.index && <div className="small muted" style={{ marginTop: 4 }}>Benchmark used here: {d.benchmark.name}, the NSE index for this category. The fund's own official benchmark may be a different index.</div>}
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 10, marginBottom: 12 }}>
        <Fact k={`NAV · ${day(s.date)}`} v={`₹${s.nav}`} />
        <Fact k="1 year" v={<span className={tone(p['1Y']?.fund)}>{pct(p['1Y']?.fund)}</span>} sub={p['1Y']?.bench != null ? `index ${pct(p['1Y'].bench)}` : null} />
        <Fact k="3 years, a year" v={<span className={tone(p['3Y']?.fund)}>{pct(p['3Y']?.fund)}</span>} sub={p['3Y']?.bench != null ? `index ${pct(p['3Y'].bench)}` : null} />
        <Fact k="5 years, a year" v={<span className={tone(p['5Y']?.fund)}>{pct(p['5Y']?.fund)}</span>} sub={p['5Y']?.bench != null ? `index ${pct(p['5Y'].bench)}` : null} />
        <Fact k="Expense ratio" v={d.ter?.direct != null ? `${d.ter.direct}%` : '—'} sub={d.ter ? `Direct · ${d.ter.month}` : 'not in AMFI table'} />
        <Fact k="Worst fall" v={<span className="t-bad">{pct(d.drawdowns?.top?.[0]?.depth)}</span>} sub={d.drawdowns?.top?.[0] ? day(d.drawdowns.top[0].bottom) : null} />
      </div>
      <Summary d={d} />
      <Growth d={d} />
      <div className="row" style={{ gap: 12, flexWrap: 'wrap', alignItems: 'stretch' }}><Periods d={d} /><Rolling d={d} /></div>
      <div className="row" style={{ gap: 12, flexWrap: 'wrap', alignItems: 'stretch' }}><Falls d={d} /><Risk d={d} /></div>
      <div className="row" style={{ gap: 12, flexWrap: 'wrap', alignItems: 'stretch' }}><Cost d={d} /></div>
      <Managers d={d} />
      <Holdings h={h} err={herr} d={d} />
      <Sip d={d} />
      <Deals d={d} matched={h?.status === 'ready' ? h.deals : null} />
      <FundAlerts code={s.code} />
      <Overlap d={d} />
      <p className="disclaimer">
        Worked out by EquityLens from daily NAVs and Total Return Indices; built {d.built}. Research aid, not investment advice. Past returns do not guarantee future returns.
        <span className="src-note"> Sources: AMFI NAVAll and mfapi.in (AMFI NAV history), niftyindices.com Total Return Indices, AMFI TER of MF schemes, NSE bulk and block deals, Kuvera scheme file (manager names){h?.status === 'ready' ? <>, {h.house_label}'s monthly portfolio file ({h.source_url}){h.cap_source ? <>, AMFI large/mid/small list for the six months to {day(h.cap_source.period)}</> : null}</> : null}.</span>
      </p>
    </div>
  )
}

export default function FundLens({ code }) {
  return code ? <Fund code={code} /> : <Landing />
}
