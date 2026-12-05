import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import { api, getMarket, go, num, ok, signed } from '../util'
import { RunningCard } from './Automation'

// Terminal side panels. Each one reads an EquityLens source that already exists; nothing here is estimated.
// A panel that cannot work for this symbol says why instead of showing something else.
const PriceMap = lazy(() => import('./PriceMap'))
const ChatLazy = lazy(() => import('../pages/AI').then((m) => ({ default: m.Chat })))
const NotesLazy = lazy(() => import('../pages/Account').then((m) => ({ default: m.NotesCard })))

const tone = (v) => (!ok(v) ? 'var(--muted)' : v > 0 ? 'var(--good)' : v < 0 ? 'var(--bad)' : 'var(--muted)')
const fmtD = (s) => (s ? new Date(`${String(s).slice(0, 10)}T12:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: '2-digit' }) : '—')
const Wait = ({ t = 'Loading…' }) => <div className="small muted tx-pad">{t}</div>
const Why = ({ children }) => <div className="small tx-pad" style={{ color: 'var(--warn)' }}>{children}</div>
const Note = ({ children }) => <div className="small muted tx-note">{children}</div>

// one fetch per symbol for the three candle panels
const studyCache = new Map()
function useStudies(sym) {
  const [d, setD] = useState(() => studyCache.get(sym)?.d || null)
  const [err, setErr] = useState('')
  useEffect(() => {
    const hit = studyCache.get(sym)
    if (hit && Date.now() - hit.at < 10 * 60 * 1000) { setD(hit.d); return undefined }
    let live = true
    setD(null); setErr('')
    api(`/api/term/studies/${encodeURIComponent(sym)}`).then((x) => { studyCache.set(sym, { d: x, at: Date.now() }); if (live) setD(x) }).catch((e) => live && setErr(e.message))
    return () => { live = false }
  }, [sym])
  return [d, err]
}

function Record({ r, verb = 'moved its way' }) {
  if (!r) return <span className="muted">fewer than 3 past cases on this symbol</span>
  return <span>{r.worked} of {r.n} past cases {verb} · median <b style={{ color: tone(r.median) }}>{signed(r.median, 2, '%')}</b></span>
}

export function CandlesPanel({ sym }) {
  const [d, err] = useStudies(sym)
  if (err) return <Why>{err}</Why>
  if (!d) return <Wait t="Reading daily candles…" />
  if (!d.ok) return <Why>{d.why}</Why>
  return (
    <div>
      {!d.candles.length ? <div className="small muted tx-pad">No candlestick pattern on the last 3 daily candles.</div> : d.candles.map((c, i) => (
        <div key={i} className="tx-item">
          <div className="row between"><b style={{ color: c.dir === 'up' ? 'var(--good)' : 'var(--bad)' }}>{c.dir === 'up' ? '▲' : '▼'} {c.name}</b><span className="small muted">{c.days_ago === 0 ? 'last candle' : `${c.days_ago} candle${c.days_ago > 1 ? 's' : ''} ago`} · {fmtD(c.t)}</span></div>
          <div className="small muted" style={{ margin: '4px 0' }}>{c.rule}</div>
          <div className="small">5 sessions later: <Record r={c.record5} /></div>
          <div className="small">10 sessions later: <Record r={c.record10} /></div>
        </div>
      ))}
      <Note>Daily candles {fmtD(d.from)} – {fmtD(d.to)}. Same written rules as the Patterns page; the record counts this symbol's own past cases.</Note>
    </div>
  )
}

export function PatternPanel({ sym }) {
  const [d, err] = useStudies(sym)
  if (err) return <Why>{err}</Why>
  if (!d) return <Wait t="Reading daily candles…" />
  if (!d.ok) return <Why>{d.why}</Why>
  const b = d.breakout
  return (
    <div>
      {b && <div className="tx-item"><b style={{ color: 'var(--good)' }}>{b.label}</b><div className="small muted">level {num(b.level, 2)}{b.held === false ? ' · did not hold the close' : ''}</div></div>}
      {!d.patterns.length ? <div className="small muted tx-pad">No chart pattern forming or just broken on the daily or weekly candles.</div> : d.patterns.map((p, i) => (
        <div key={i} className="tx-item">
          <div className="row between"><b>{p.name}</b><span className={`scb ${p.bias === 'up' ? 'g' : p.bias === 'down' ? 'r' : 'b'}`}>{p.tf === 'W' ? 'weekly' : 'daily'} · {p.status}</span></div>
          <div className="tx-kv"><span>Level</span><b>{ok(p.level) ? num(p.level, 2) : '—'}</b><span>Target</span><b>{ok(p.target) ? num(p.target, 2) : '—'}</b><span>Stop</span><b>{ok(p.stop) ? num(p.stop, 2) : '—'}</b></div>
          <div className="small muted">Formed {fmtD(p.formed)}{p.broke ? ` · broke ${fmtD(p.broke)}` : ''}{ok(p.pct_from_level) ? ` · price ${signed(p.pct_from_level, 2, '%')} from the level` : ''}</div>
          {p.why?.length > 0 && <div className="small muted" style={{ marginTop: 4 }}>{(Array.isArray(p.why) ? p.why : [p.why]).join(' · ')}</div>}
          {p.rule && <details className="small"><summary>Rule</summary><div className="muted">{p.rule}</div></details>}
        </div>
      ))}
      <Note>Classic patterns found by written rules on daily and weekly candles; target and stop are the rule's, not a forecast.</Note>
    </div>
  )
}

export function GapsPanel({ sym }) {
  const [d, err] = useStudies(sym)
  if (err) return <Why>{err}</Why>
  if (!d) return <Wait t="Reading daily candles…" />
  if (!d.ok) return <Why>{d.why}</Why>
  const rec = (r) => (r ? `${r.filled_5} of ${r.n} filled within 5 sessions, ${r.filled_20} within 20` : 'fewer than 3 past gaps on this symbol')
  return (
    <div>
      {!d.gaps.length ? <div className="small muted tx-pad">No full gap of 1% or more in the last 10 sessions.</div> : [...d.gaps].reverse().map((g, i) => (
        <div key={i} className="tx-item">
          <div className="row between"><b style={{ color: g.dir === 'up' ? 'var(--good)' : 'var(--bad)' }}>Gap {g.dir} {num(g.size, 2)}%</b><span className="small muted">{fmtD(g.t)} · {g.days_ago === 0 ? 'today' : `${g.days_ago} sessions ago`}</span></div>
          <div className="tx-kv"><span>Gap edge</span><b>{num(g.edge, 2)}</b><span>Opened</span><b>{num(g.open, 2)}</b><span>Now</span><b>{num(g.close, 2)}</b></div>
          <div className="small">{g.filled ? <span style={{ color: 'var(--warn)' }}>Filled on {fmtD(g.filled_on)}</span> : <span style={{ color: 'var(--good)' }}>Still open</span>}{ok(g.vol_x) ? <span className="muted"> · volume {num(g.vol_x, 1)}× its 50-day average</span> : ''}</div>
        </div>
      ))}
      <div className="tx-item small"><b>This symbol's past gaps</b><div className="muted">Up: {rec(d.gap_record?.up)}</div><div className="muted">Down: {rec(d.gap_record?.down)}</div></div>
      <Note>A full gap = the day opened beyond the previous day's whole range by at least 1%. Filled = price came back to the gap edge.</Note>
    </div>
  )
}

export function EventsPanel({ sym }) {
  const [d, setD] = useState(null)
  const [nx, setNx] = useState(null)
  useEffect(() => {
    setD(null); setNx(null)
    api(`/api/term/events/${encodeURIComponent(sym)}`).then(setD).catch(() => setD({ rows: [], upcoming: [], past: [] }))
    api(`/api/calendar/next/${encodeURIComponent(sym)}`).then((x) => setNx(x?.next || null)).catch(() => {})
  }, [sym])
  if (!d) return <Wait />
  const Row = ({ r }) => <div className="tx-item"><div className="row between"><b>{r.type}</b><span className="small muted">{fmtD(r.date)}</span></div>{(r.purpose && r.purpose !== r.type) && <div className="small">{r.purpose}</div>}{r.detail && <div className="small muted">{r.detail}</div>}{r.fiscal_quarter && <div className="small muted">Quarter {r.fiscal_quarter}{ok(r.eps_estimate) ? ` · EPS estimate ${num(r.eps_estimate, 2)}` : ''}</div>}</div>
  const up = d.upcoming.length ? d.upcoming : nx ? [nx] : []
  return (
    <div>
      <div className="tx-sub">Coming up</div>
      {up.length ? up.map((r, i) => <Row key={i} r={r} />) : <div className="small muted tx-pad">No upcoming event saved for this symbol.</div>}
      <div className="tx-sub">Last 45 days</div>
      {d.past.length ? d.past.map((r, i) => <Row key={i} r={r} />) : <div className="small muted tx-pad">None saved.</div>}
      <Note>From the exchange calendars EquityLens has saved (results, dividends, board meetings). <button className="linkish" onClick={() => go('calendar')}>Open the calendar</button></Note>
    </div>
  )
}

export function FlowPanel({ sym }) {
  const [d, setD] = useState(null)
  const [err, setErr] = useState('')
  useEffect(() => { setD(null); setErr(''); api(`/api/flows/stock/${encodeURIComponent(sym)}`).then(setD).catch((e) => setErr(e.message)) }, [sym])
  if (err) return <Why>{err}</Why>
  if (!d) return <Wait t="Reading delivery, deals and insider trades…" />
  const dl = d.delivery, ins = d.insiders
  const errs = Object.entries(d.errors || {})
  return (
    <div>
      {dl && (
        <div className="tx-item">
          <b>Delivery</b>
          <div className="tx-kv"><span>Today</span><b>{ok(dl.today?.dp) ? `${num(dl.today.dp, 1)}%` : '—'}</b><span>10-day avg</span><b>{ok(dl.avg_dp) ? `${num(dl.avg_dp, 1)}%` : '—'}</b><span>Qty vs avg</span><b>{ok(dl.dq_x) ? `${num(dl.dq_x, 2)}×` : '—'}</b></div>
          <div className="tx-spark">{(dl.series || []).map((p) => <i key={p.date} title={`${p.date}: ${num(p.dp, 1)}%`} style={{ height: `${Math.max(4, Math.min(100, p.dp || 0))}%` }} />)}</div>
          <div className="small muted">Share of traded shares taken into demat (NSE bhavcopy), {fmtD(dl.today?.date)}</div>
        </div>
      )}
      {Array.isArray(d.deals) && (
        <div className="tx-item">
          <b>Bulk and block deals</b>
          {!d.deals.length ? <div className="small muted">None saved for this symbol.</div> : d.deals.slice(0, 8).map((x, i) => (
            <div key={i} className="term-r"><span>{fmtD(x.date)} · {x.client || '—'}</span><b style={{ color: x.side === 'BUY' ? 'var(--good)' : 'var(--bad)' }}>{x.side} ₹{num(x.value, 2)} Cr</b></div>
          ))}
        </div>
      )}
      {ins && (
        <div className="tx-item">
          <b>Insider trades (90 days)</b>
          {ins.summary ? <div className="tx-kv"><span>Buys</span><b>{ins.summary.buys}</b><span>Sells</span><b>{ins.summary.sells}</b><span>Net</span><b style={{ color: tone(ins.summary.net_value) }}>{signed(ins.summary.net_value, 2)} {sym.startsWith('US:') ? '$ M' : '₹ Cr'}</b></div> : null}
          {(ins.rows || []).slice(0, 6).map((x, i) => <div key={i} className="term-r"><span>{fmtD(x.date)} · {x.person || '—'}</span><b>{x.side}</b></div>)}
          {ins.summary?.cluster && <div className="small" style={{ color: 'var(--good)' }}>Two or more insiders bought in the last 30 days.</div>}
        </div>
      )}
      {Array.isArray(d.surveillance) && d.surveillance.length > 0 && <div className="tx-item"><b style={{ color: 'var(--warn)' }}>Exchange surveillance</b>{d.surveillance.map((f, i) => <div key={i} className="small">{typeof f === 'string' ? f : f.label || f.name || JSON.stringify(f)}</div>)}</div>}
      {errs.length > 0 && <div className="small muted tx-pad">{errs.map(([k, v]) => <div key={k}>{k}: {v}</div>)}</div>}
      <Note><button className="linkish" onClick={() => go('money')}>Open Smart money</button> for the whole market.</Note>
    </div>
  )
}

export function ScannerPanel({ onPick, sym }) {
  const mk = getMarket() === 'US' ? 'US' : 'IN'
  const [d, setD] = useState(null)
  const [err, setErr] = useState('')
  const [tag, setTag] = useState(() => { try { return localStorage.getItem('eql_tx_scan') || '' } catch { return '' } })
  useEffect(() => { api(`/api/scanners?market=${mk}`).then(setD).catch((e) => setErr(e.message)) }, [mk])
  const counts = useMemo(() => { const c = {}; for (const r of d?.rows || []) for (const t of r.tags || []) c[t] = (c[t] || 0) + 1; return c }, [d])
  if (err) return <Why>{err}</Why>
  if (!d) return <Wait t="Loading today's scanners…" />
  const pick = (t) => { setTag(t); try { localStorage.setItem('eql_tx_scan', t) } catch { /* ignore */ } }
  const rows = tag ? d.rows.filter((r) => (r.tags || []).includes(tag)).sort((a, b) => (b.chg ?? -99) - (a.chg ?? -99)) : []
  const mine = d.rows.find((r) => r.symbol === sym)
  return (
    <div>
      {mine && <div className="tx-item small"><b>{sym.replace('US:', '')}</b> meets today: {(mine.tags || []).length ? mine.tags.map((t) => d.rules[t]?.name || t).join(', ') : 'none'}</div>}
      {d.groups.map((g) => (
        <div key={g.key} style={{ marginBottom: 6 }}>
          <div className="tx-sub">{g.label}</div>
          <div className="tx-chips">{g.items.filter((k) => d.rules[k]).map((k) => <button key={k} title={d.rules[k].rule} className={`chip ${tag === k ? 'ipo-on' : ''}`} onClick={() => pick(tag === k ? '' : k)}>{d.rules[k].name} · {counts[k] || 0}</button>)}</div>
        </div>
      ))}
      {tag && (
        <div className="tx-list">
          {!rows.length ? <div className="small muted tx-pad">No stock meets this today.</div> : rows.slice(0, 80).map((r) => (
            <button key={r.symbol} className={`tx-row ${r.symbol === sym ? 'on' : ''}`} onClick={() => onPick(r.symbol)}>
              <span><b>{r.symbol.replace('US:', '')}</b><small>{r.name}</small></span>
              <span>{ok(r.price) ? num(r.price, 2) : '—'}<small style={{ color: tone(r.chg) }}>{ok(r.chg) ? signed(r.chg, 2, '%') : ''}</small></span>
            </button>
          ))}
        </div>
      )}
      <Note>{d.session ? `Session ${d.session} · ` : ''}{d.universe ? `${d.universe} · ` : ''}tap a stock to open it here. <button className="linkish" onClick={() => go('scanners')}>All scanners</button></Note>
    </div>
  )
}

export function LevelsPanel({ sym, isIndex }) {
  if (isIndex) return <Why>Support and resistance zones are worked out for stocks; open a stock to see them.</Why>
  return <Suspense fallback={<Wait />}><div className="tx-embed"><PriceMap symbol={sym} /></div></Suspense>
}

export function AIPanel({ sym, name, isIndex }) {
  if (isIndex) return <Why>Lens AI reads a stock's report; open a stock to ask about it.</Why>
  return <Suspense fallback={<Wait />}><div className="tx-embed"><ChatLazy sym={sym} name={name || sym.replace('US:', '')} /></div></Suspense>
}

export function NotesPanel({ sym }) {
  return <Suspense fallback={<Wait />}><div className="tx-embed"><NotesLazy symbol={sym} /></div></Suspense>
}

export function AutoPanel() {
  return (
    <div>
      <div className="tx-embed"><RunningCard /></div>
      <div className="small muted tx-pad">Scans run once per market session and save their results; the panel above shows any scan running now.</div>
      <div className="tx-pad"><button className="btn small" onClick={() => go('settings')}>Open scans and automation</button></div>
    </div>
  )
}
