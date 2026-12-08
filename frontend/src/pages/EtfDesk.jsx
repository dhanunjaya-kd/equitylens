import { useEffect, useMemo, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, num, ok } from '../util'

// Funds & Bonds → ETF Desk. NSE's own ETF market watch: price, NAV, traded value, 1-year change. Premium/discount,
// tracking against the index's Total Return Index and gold/silver against the world price are worked out here from those
// numbers; nothing is estimated. NSE's list has no expense ratio and no buy/sell spread, so neither is shown.
const TIP = { background: 'var(--card)', border: '1px solid var(--line)', borderRadius: 8, fontSize: 12 }
const p2 = (v) => (ok(v) ? `${v > 0 ? '+' : ''}${v.toFixed(2)}%` : '—')
const cr = (v) => (!ok(v) || !v ? '—' : v >= 1e7 ? `₹${(v / 1e7).toFixed(2)} cr` : v >= 1e5 ? `₹${(v / 1e5).toFixed(2)} L` : `₹${num(Math.round(v))}`)
const KINDS = [
  ['equity', 'Indian shares', 'Each unit holds the shares of one index (Nifty 50, Bank Nifty, Midcap 150…) in the same weights.'],
  ['gold', 'Gold', 'Each unit is backed by physical gold held by the fund (usually about 1 g of gold for 100 units or so, set by each fund).'],
  ['silver', 'Silver', 'Backed by physical silver held by the fund.'],
  ['debt', 'Bonds & liquid', 'Hold government bonds, state loans, PSU bonds or overnight money. Liquid ETFs are where brokers park idle cash.'],
  ['global', 'Foreign shares', 'Hold US or other foreign shares (Nasdaq 100, S&P 500, Hang Seng…). Limited by RBI\'s overseas cap, so these often trade well above NAV.'],
]
function Why({ children }) {
  return <div className="small" style={{ background: 'var(--card2)', borderRadius: 8, padding: '8px 10px', marginTop: 8 }}><b>How to read it:</b> {children}</div>
}
const premClass = (v) => (!ok(v) ? '' : Math.abs(v) < 0.5 ? '' : Math.abs(v) < 2 ? 't-warn' : 't-bad')

function Tracking({ asset }) {
  const [t, setT] = useState(null)
  useEffect(() => { setT(null); api(`/api/etfs/tracking?asset=${encodeURIComponent(asset)}`).then(setT).catch((e) => setT({ status: 'unavailable', reason: e.message })) }, [asset])
  if (!t) return <div className="small muted">Reading the index's Total Return Index… (the first time can take a minute)</div>
  if (t.status !== 'ready') return <div className="small muted">Tracking check not available: {t.reason}</div>
  if (!t.rows.length) return <div className="small muted">No ETF on this index has a full year of NSE price history to compare.</div>
  return (
    <>
      <div className="tbl-wrap"><table className="tbl">
        <thead><tr><th style={{ textAlign: 'left' }}>ETF</th><th>ETF price, 1 year</th><th>{t.index}, same dates</th><th>Gap</th></tr></thead>
        <tbody>{t.rows.map((r) => <tr key={r.symbol}><td style={{ textAlign: 'left' }}><b>{r.symbol}</b><div className="small muted">{r.from} → {r.to}</div></td>
          <td>{p2(r.etf_1y)}</td><td>{p2(r.tri_1y)}</td><td className={r.gap >= -0.5 ? 't-good' : r.gap >= -1.5 ? 't-warn' : 't-bad'}><b>{p2(r.gap)}</b></td></tr>)}</tbody>
      </table></div>
      <Why>The Total Return Index is the index with every dividend put back in: what a perfect, free index fund would have earned. An ETF always earns a little less, because of its yearly fee and the cash it holds. A gap near zero means the ETF copies its index closely; a gap of −1% or worse means a full point a year is being lost. {t.note}</Why>
    </>
  )
}

function Metal({ kind }) {
  const [m, setM] = useState(null)
  useEffect(() => { setM(null); api(`/api/etfs/metal?kind=${kind}`).then(setM).catch((e) => setM({ status: 'unavailable', reason: e.message })) }, [kind])
  if (!m) return <div className="small muted">Reading the world price…</div>
  if (m.status !== 'ready') return <div className="small muted">Comparison not available: {m.reason}</div>
  return (
    <>
      <div className="small muted" style={{ marginBottom: 6 }}>World price now: <b>₹{num(m.world_now)}</b> {m.world_unit} ({m.world_date})</div>
      <div className="tbl-wrap"><table className="tbl">
        <thead><tr><th style={{ textAlign: 'left' }}>ETF</th><th>ETF price, 1 year</th><th>World price in ₹, same dates</th><th>Gap</th><th>Traded today</th></tr></thead>
        <tbody>{m.rows.slice(0, 20).map((r) => <tr key={r.symbol}><td style={{ textAlign: 'left' }}><b>{r.symbol}</b><div className="small muted">{r.from} → {r.to}</div></td>
          <td>{p2(r.etf_1y)}</td><td>{p2(r.world_1y)}</td><td><b>{p2(r.gap)}</b></td><td>{cr(r.value)}</td></tr>)}</tbody>
      </table></div>
      <Why>If every {kind} ETF shows the same gap, the cause is common to all of them (import duty, the rupee) rather than the fund. One ETF far from the others is the one to question. {m.note}</Why>
    </>
  )
}

export default function EtfDesk() {
  const [d, setD] = useState(null), [err, setErr] = useState(''), [kind, setKind] = useState('equity'), [asset, setAsset] = useState(''), [q, setQ] = useState('')
  const load = (force) => api(`/api/etfs${force ? '?force=1' : ''}`).then((x) => { setD(x); setErr('') }).catch((e) => setErr(e.message))
  useEffect(() => { load(false) }, [])
  const groups = useMemo(() => {
    const g = {}
    for (const r of (d?.rows || []).filter((x) => x.kind === kind)) (g[r.asset] ||= []).push(r)
    return Object.entries(g).map(([a, rows]) => ({ asset: a, rows: rows.sort((x, y) => y.value - x.value), value: rows.reduce((s, x) => s + x.value, 0) }))
      .sort((a, b) => b.value - a.value)
  }, [d, kind])
  useEffect(() => { setAsset(groups[0]?.asset || '') }, [kind, groups.length]) // eslint-disable-line react-hooks/exhaustive-deps
  const found = useMemo(() => {
    const w = q.trim().toLowerCase()
    return w ? (d?.rows || []).filter((x) => `${x.symbol} ${x.asset} ${x.asset_raw || ""}`.toLowerCase().includes(w)).sort((a, b) => b.value - a.value).slice(0, 30) : null
  }, [d, q])
  if (err) return <div className="card t-bad">{err}</div>
  if (!d) return <div className="card small muted">Loading NSE's ETF list…</div>
  if (d.error) return <div className="card small t-bad">{d.error}</div>
  const g = groups.find((x) => x.asset === asset) || groups[0]
  const shown = found || g?.rows || []
  const chart = (g?.rows || []).filter((r) => ok(r.prem_prev) && r.value > 0).slice(0, 12).map((r) => ({ s: r.symbol, p: r.prem_prev }))
  const info = KINDS.find(([k]) => k === kind)
  return (
    <div>
      <div className="card">
        <h2 style={{ margin: '0 0 2px' }}>ETF Desk</h2>
        <div className="small muted">Every ETF listed on NSE ({d.rows.length}). Bought and sold like a share through any broker, during market hours. NSE time {d.as_of || '—'}{d.market ? ` · ${d.market}` : ''} · NAVs of {d.nav_date || '—'} · read {d.built} <button className="btn ghost" style={{ marginLeft: 6, padding: '2px 8px' }} onClick={() => load(true)}>Refresh</button></div>
        {d.stale && <div className="small t-warn" style={{ marginTop: 4 }}>{d.stale}</div>}
        <div className="row" style={{ gap: 6, flexWrap: 'wrap', marginTop: 10 }}>
          {KINDS.map(([k, n]) => <button key={k} className={`btn ghost${kind === k && !found ? ' active' : ''}`} onClick={() => { setKind(k); setQ('') }}>{n} <span className="muted">({(d.rows || []).filter((x) => x.kind === k).length})</span></button>)}
          <input className="input" placeholder="Find an ETF: NIFTYBEES, gold, nasdaq…" value={q} onChange={(e) => setQ(e.target.value)} style={{ minWidth: 220, marginLeft: 'auto' }} />
        </div>
        {!found && <div className="small muted" style={{ marginTop: 6 }}>{info[2]}</div>}
      </div>

      {!found && (
        <div className="card">
          <h3>Which index or asset</h3>
          <div className="small muted" style={{ marginBottom: 6 }}>Biggest first, by money traded today across all its ETFs. More trading usually means a tighter gap between buy and sell prices.</div>
          <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
            {groups.slice(0, 24).map((x) => <button key={x.asset} className={`btn ghost small${g?.asset === x.asset ? ' active' : ''}`} onClick={() => setAsset(x.asset)}>{x.asset} <span className="muted">· {x.rows.length} · {cr(x.value)}</span></button>)}
          </div>
        </div>
      )}

      <div className="card">
        <h3>{found ? `Matches for “${q}”` : `${g?.asset || ''}: ${shown.length} ETF${shown.length === 1 ? '' : 's'}`}</h3>
        <div className="tbl-wrap"><table className="tbl">
          <thead><tr><th style={{ textAlign: 'left' }}>ETF</th><th>Price</th><th>Today</th><th>NAV</th><th>Above / below NAV</th><th>Traded today</th><th>1 year</th><th>52-week range</th></tr></thead>
          <tbody>{shown.map((r, i) => (
            <tr key={r.symbol}>
              <td style={{ textAlign: 'left' }}><b>{r.symbol}</b>{!found && i === 0 && r.value > 0 && <span className="small t-good"> · most traded</span>}<div className="small muted">{r.asset}</div></td>
              <td>{ok(r.price) ? `₹${r.price}` : '—'}</td>
              <td className={!ok(r.chg_pct) ? '' : r.chg_pct >= 0 ? 't-good' : 't-bad'}>{p2(r.chg_pct)}</td>
              <td>{ok(r.nav) ? `₹${r.nav}` : '—'}</td>
              <td className={premClass(r.prem_prev)}><b>{p2(r.prem_prev)}</b><div className="small muted">live {p2(r.prem_now)}</div></td>
              <td>{r.value ? <>{cr(r.value)}<div className="small muted">{num(r.qty)} units</div></> : <span className="t-bad small">no trade</span>}</td>
              <td>{p2(r.chg_1y)}</td>
              <td className="small">{ok(r.lo52) && ok(r.hi52) ? `₹${r.lo52} – ₹${r.hi52}` : '—'}</td>
            </tr>))}</tbody>
        </table></div>
        <Why><b>Above / below NAV</b> compares yesterday's closing price with the NAV the fund published for the same day ({d.nav_date || 'NSE\'s NAV date'}). Within ±0.5% is normal; beyond ±2% you are paying much more (or getting much less) than what the units hold. <b>Live</b> uses today's price against that same older NAV, so it also contains today's market move. An ETF with little or no trading can sit far from NAV and be hard to sell; prefer the most traded one on an index. NSE's list does not give the expense ratio or the buy/sell spread; check them on the fund house's page before buying.</Why>
      </div>

      {!found && chart.length > 1 && (
        <div className="card">
          <h3>Premium or discount at yesterday's close</h3>
          <div style={{ height: 220 }}><ResponsiveContainer><BarChart data={chart} margin={{ top: 10, right: 20, left: 0, bottom: 30 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--line)" />
            <XAxis dataKey="s" tick={{ fontSize: 10 }} angle={-30} textAnchor="end" interval={0} />
            <YAxis unit="%" tick={{ fontSize: 11 }} />
            <ReferenceLine y={0} stroke="var(--muted)" />
            <Tooltip contentStyle={TIP} formatter={(v) => [`${v.toFixed(2)}%`, 'vs NAV']} />
            <Bar dataKey="p">{chart.map((c) => <Cell key={c.s} fill={Math.abs(c.p) < 0.5 ? 'var(--good)' : Math.abs(c.p) < 2 ? 'var(--warn)' : 'var(--bad)'} />)}</Bar>
          </BarChart></ResponsiveContainer></div>
        </div>
      )}

      {!found && kind === 'equity' && g && (
        <div className="card"><h3>How closely do they copy the index?</h3><Tracking asset={g.asset} /></div>
      )}
      {!found && (kind === 'gold' || kind === 'silver') && (
        <div className="card"><h3>{kind === 'gold' ? 'Gold' : 'Silver'} ETFs vs the world price in rupees</h3><Metal kind={kind} /></div>
      )}
      <p className="disclaimer">Prices and NAVs from NSE's ETF market watch. Research aid, not investment advice.</p>
    </div>
  )
}
