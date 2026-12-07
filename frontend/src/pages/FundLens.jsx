import { useEffect, useMemo, useState } from 'react'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, go, num, ok, pct, signed } from '../util'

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

function Search({ initial = '' }) {
  const [q, setQ] = useState(initial), [rows, setRows] = useState([]), [err, setErr] = useState('')
  useEffect(() => {
    if (q.trim().length < 2) { setRows([]); return undefined }
    const t = setTimeout(() => api(`/api/funds/search?q=${encodeURIComponent(q)}`).then((x) => { setRows(x.rows); setErr('') }).catch((e) => setErr(e.message)), 250)
    return () => clearTimeout(t)
  }, [q])
  return (
    <div style={{ position: 'relative' }}>
      <label htmlFor="fund-q" className="small muted">Search any mutual fund — name, fund house or AMFI scheme code</label>
      <input id="fund-q" className="input" style={{ width: '100%', marginTop: 4 }} value={q} onChange={(e) => setQ(e.target.value)}
        placeholder="e.g. invesco midcap, parag parikh, 120716" autoComplete="off" />
      {err && <div className="small t-bad" style={{ marginTop: 6 }}>{err}</div>}
      {rows.length > 0 && (
        <div className="card" style={{ position: 'absolute', zIndex: 20, left: 0, right: 0, marginTop: 4, maxHeight: 360, overflowY: 'auto', padding: 4 }}>
          {rows.map((r) => (
            <button key={r.code} className="btn" style={{ display: 'block', width: '100%', textAlign: 'left', border: 0, background: 'transparent', padding: '8px 10px' }}
              onClick={() => { setRows([]); go(`funds/${r.code}`) }}>
              <b>{r.name}</b> <span className="small muted">{[r.plan, r.option].filter(Boolean).join(' · ')}</span>
              <div className="small muted">{r.amc} · {r.category || '—'} · NAV ₹{r.nav} on {day(r.date)} · code {r.code}</div>
            </button>
          ))}
        </div>
      )}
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
      <Why>if the coloured line ends above the grey one, the fund earned more than simply holding the index (dividends included, because a Total Return Index is used).</Why>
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
          <Why>each point is what someone who invested {y} years before that date earned a year. A fund that stays above the grey line most of the time is reliably better, not just lucky on today's date.</Why>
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
      <div className="small muted" style={{ marginTop: 6 }}>Today it is {pct(dd.current)} below its highest NAV. Ulcer Index {dd.ulcer ?? '—'} (lower = shallower, shorter falls).</div>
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

function Deals({ d }) {
  const rows = d.deals || []
  return (
    <div className="card">
      <h3>Big buys and sells by {d.scheme.amc || 'this fund house'} (last 120 days)</h3>
      {rows.length ? (
        <div className="tbl-wrap">
          <table className="tbl">
            <thead><tr><th style={{ textAlign: 'left' }}>Date</th><th style={{ textAlign: 'left' }}>Stock</th><th>Side</th><th>Shares</th><th>Price</th><th>Value</th><th style={{ textAlign: 'left' }}>As named by NSE</th></tr></thead>
            <tbody>{rows.slice(0, 15).map((r, i) => (
              <tr key={i}><td style={{ textAlign: 'left' }}>{day(r.date)}</td><td style={{ textAlign: 'left' }}><a href={`#/stock/${r.symbol}`}>{r.symbol}</a></td>
                <td className={r.side === 'BUY' ? 't-good' : 't-bad'}>{r.side}</td><td>{num(r.qty)}</td><td>₹{num(r.price, 2)}</td><td>₹{num(r.value, 2)} Cr</td><td style={{ textAlign: 'left' }} className="small">{r.client} · {r.kind}</td></tr>
            ))}</tbody>
          </table>
        </div>
      ) : <div className="small muted">No bulk or block deals by this fund house in the days EquityLens has kept so far (Smart Money keeps every day's deals from the first time it is opened).</div>}
      <Why>NSE names the fund <i>house</i>, not the scheme, so a deal here may be for another of its funds. From Phase 2, each deal is checked against this fund's own monthly holdings.</Why>
    </div>
  )
}

function Fund({ code }) {
  const [d, setD] = useState(null), [err, setErr] = useState('')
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
        <h2 style={{ margin: '8px 0 2px' }}>{s.name}</h2>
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
      <Sip d={d} />
      <Deals d={d} />
      <div className="card small muted">
        Coming next on this page: what the fund holds (sector donut, top 10, market-cap mix), what it bought and sold each month,
        Label Check (is it really a {s.category?.split('-').pop()?.trim() || 'fund of its kind'}?), the fund manager's profile and record, and alerts.
      </div>
      <p className="disclaimer">
        Worked out by EquityLens from daily NAVs and Total Return Indices; built {d.built}. Research aid, not investment advice. Past returns do not guarantee future returns.
        <span className="src-note"> Sources: AMFI NAVAll and mfapi.in (AMFI NAV history), niftyindices.com Total Return Indices, AMFI TER of MF schemes, NSE bulk and block deals.</span>
      </p>
    </div>
  )
}

export default function FundLens({ code }) {
  return code ? <Fund code={code} /> : <Landing />
}
