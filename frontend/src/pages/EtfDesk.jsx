import { useEffect, useMemo, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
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

// How an ETF's price is kept near its NAV: drawn, so the idea lands before the numbers.
function HowItWorks() {
  const box = (x, y, w, t, sub, hl) => (
    <g>
      <rect x={x} y={y} width={w} height={54} rx={10} fill={hl ? 'rgba(45,212,191,.12)' : 'var(--card2)'} stroke={hl ? 'var(--accent)' : 'var(--line)'} />
      <text x={x + w / 2} y={y + 23} textAnchor="middle" fontSize="13" fontWeight="700" fill="var(--text)">{t}</text>
      <text x={x + w / 2} y={y + 41} textAnchor="middle" fontSize="11" fill="var(--muted)">{sub}</text>
    </g>
  )
  const arrow = (x1, y1, x2, y2, label, ly, c = 'var(--accent)') => (
    <g>
      <line x1={x1} y1={y1} x2={x2} y2={y2} stroke={c} strokeWidth="1.8" markerEnd="url(#ah)" />
      {label && <text x={(x1 + x2) / 2} y={ly} textAnchor="middle" fontSize="11" fill="var(--muted)">{label}</text>}
    </g>
  )
  return (
    <div className="card">
      <h3>How an ETF works</h3>
      <svg viewBox="0 0 900 250" style={{ width: '100%', maxHeight: 260 }}>
        <defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 10 5 0 10z" fill="context-stroke" /></marker></defs>
        {box(20, 20, 170, 'You', 'buy or sell units', true)}
        {box(300, 20, 200, 'NSE', 'live price, all day')}
        {box(610, 20, 270, 'Other investors', 'the other side of your trade')}
        {box(300, 170, 200, 'Market maker', 'big dealer, keeps both sides')}
        {box(610, 170, 270, 'Fund house (AMC)', 'holds the shares / gold; NAV')}
        {arrow(190, 40, 298, 40, 'order', 33)}{arrow(298, 58, 190, 58, 'units', 72)}
        {arrow(500, 47, 608, 47, 'matched with', 40)}
        {arrow(400, 168, 400, 76, '', 0, 'var(--muted)')}<text x={410} y={128} fontSize="11" fill="var(--muted)">quotes buy & sell</text>
        {arrow(500, 186, 608, 186, 'gives a basket of shares → gets new units', 178, 'var(--good)')}
        {arrow(608, 212, 500, 212, 'returns units → gets the shares back', 230, 'var(--bad)')}
      </svg>
      <div className="small" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: 8, marginTop: 4 }}>
        <div><b className="t-good">Price above NAV?</b> The market maker hands the fund house a basket of shares, gets new units for it and sells them on NSE. More units, the price comes back down.</div>
        <div><b className="t-bad">Price below NAV?</b> It buys cheap units on NSE and hands them back to the fund house for the shares, which are worth more. Fewer units, the price comes back up.</div>
        <div><b>So:</b> busy ETFs stay within a few paise of NAV. Thin ones, and foreign ones where new units cannot be made (RBI's overseas limit), can drift far.</div>
      </div>
    </div>
  )
}

function Growth({ symbol }) {
  const [h, setH] = useState(null)
  useEffect(() => { if (!symbol) return; setH(null); api(`/api/etfs/history?symbol=${encodeURIComponent(symbol)}`).then(setH).catch((e) => setH({ status: 'unavailable', reason: e.message })) }, [symbol])
  if (!symbol) return null
  if (!h) return <div className="small muted">Reading {symbol}'s last year from NSE… (about 10 seconds)</div>
  if (h.status !== 'ready') return <div className="small muted">Chart not available for {symbol}: {h.reason}</div>
  const last = h.points[h.points.length - 1]
  return (
    <>
      <div className="small muted">₹100 put in on {h.from}, worth on {h.to}: <b style={{ color: 'var(--accent)' }}>₹{last.etf.toFixed(2)}</b> in {h.symbol}{ok(last.bench) && <> · <b>₹{last.bench.toFixed(2)}</b> in {h.bench_name}</>}</div>
      <div style={{ height: 260 }}><ResponsiveContainer><LineChart data={h.points} margin={{ top: 10, right: 20, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="var(--line)" />
        <XAxis dataKey="d" tick={{ fontSize: 11 }} minTickGap={40} tickFormatter={(d) => new Date(`${d}T00:00:00`).toLocaleDateString('en-IN', { month: 'short', year: '2-digit' })} />
        <YAxis domain={['auto', 'auto']} tick={{ fontSize: 11 }} tickFormatter={(v) => `₹${v}`} />
        <ReferenceLine y={100} stroke="var(--muted)" strokeDasharray="4 4" />
        <Tooltip contentStyle={TIP} formatter={(v, n) => [`₹${Number(v).toFixed(2)}`, n]} />
        <Legend />
        <Line type="monotone" dataKey="etf" name={h.symbol} stroke="var(--accent)" dot={false} strokeWidth={2} />
        {h.bench_name && <Line type="monotone" dataKey="bench" name={h.bench_name} stroke="var(--muted)" dot={false} strokeWidth={1.6} strokeDasharray="5 3" />}
      </LineChart></ResponsiveContainer></div>
      <Why>The two lines start together at ₹100. If the ETF does its job, its line hugs the dashed one; a line that slowly falls below is the yearly fee and cash drag at work. {h.split_note || ''} Dividends the ETF paid out are not in its line.</Why>
    </>
  )
}

function Tracking({ asset }) {
  const [t, setT] = useState(null)
  useEffect(() => { setT(null); api(`/api/etfs/tracking?asset=${encodeURIComponent(asset)}`).then(setT).catch((e) => setT({ status: 'unavailable', reason: e.message })) }, [asset])
  if (!t) return <div className="small muted">Reading the index's Total Return Index… (the first time can take a minute)</div>
  if (t.status !== 'ready') return <div className="small muted">Tracking check not available: {t.reason}</div>
  if (!t.rows.length) return <div className="small muted">No ETF on this index has a full year of NSE price history to compare.</div>
  const bars = t.rows.map((r) => ({ s: r.symbol, g: r.gap }))
  return (
    <>
      <div style={{ height: 220 }}><ResponsiveContainer><BarChart data={bars} margin={{ top: 10, right: 20, left: 0, bottom: 30 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="var(--line)" />
        <XAxis dataKey="s" tick={{ fontSize: 10 }} angle={-30} textAnchor="end" interval={0} />
        <YAxis unit="%" tick={{ fontSize: 11 }} />
        <ReferenceLine y={0} stroke="var(--muted)" />
        <Tooltip contentStyle={TIP} formatter={(v) => [`${v.toFixed(2)}%`, 'ETF minus index, 1 year']} />
        <Bar dataKey="g">{bars.map((c) => <Cell key={c.s} fill={c.g >= -0.5 ? 'var(--good)' : c.g >= -1.5 ? 'var(--warn)' : 'var(--bad)'} />)}</Bar>
      </BarChart></ResponsiveContainer></div>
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
  const [d, setD] = useState(null), [err, setErr] = useState(''), [kind, setKind] = useState('equity'), [asset, setAsset] = useState(''), [q, setQ] = useState(''), [sel, setSel] = useState('')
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
  const pick = sel && shown.some((r) => r.symbol === sel) ? sel : shown.find((r) => r.value > 0)?.symbol
  const liq = (g?.rows || []).filter((r) => r.value > 0).slice(0, 10).map((r) => ({ s: r.symbol, v: +(r.value / 1e7).toFixed(2) }))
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

      <HowItWorks />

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
            <tr key={r.symbol} onClick={() => setSel(r.symbol)} style={{ cursor: 'pointer', background: r.symbol === pick ? 'rgba(45,212,191,.08)' : undefined }}>
              <td style={{ textAlign: 'left' }}><b>{r.symbol}</b>{!found && i === 0 && r.value > 0 && <span className="small t-good"> · most traded</span>}<div className="small muted">{r.asset}</div></td>
              <td>{ok(r.price) ? `₹${r.price}` : '—'}</td>
              <td className={!ok(r.chg_pct) ? '' : r.chg_pct >= 0 ? 't-good' : 't-bad'}>{p2(r.chg_pct)}</td>
              <td>{ok(r.nav) ? `₹${r.nav}` : '—'}</td>
              <td className={premClass(r.prem_prev)}><b>{p2(r.prem_prev)}</b><div className="small muted">live {p2(r.prem_now)}</div></td>
              <td>{r.value ? <>{cr(r.value)}<div className="small muted">{num(r.qty)} units</div></> : <span className="t-bad small">no trade</span>}</td>
              <td>{p2(r.chg_1y)}{r.note_1y && <div className="small muted" style={{ maxWidth: 160, marginLeft: 'auto' }}>{r.note_1y}</div>}</td>
              <td className="small">{ok(r.lo52) && ok(r.hi52) ? `₹${r.lo52} – ₹${r.hi52}` : '—'}</td>
            </tr>))}</tbody>
        </table></div>
        <Why><b>Above / below NAV</b> compares yesterday's closing price with the NAV the fund published for the same day ({d.nav_date || 'NSE\'s NAV date'}). Within ±0.5% is normal; beyond ±2% you are paying much more (or getting much less) than what the units hold. <b>Live</b> uses today's price against that same older NAV, so it also contains today's market move. An ETF with little or no trading can sit far from NAV and be hard to sell; prefer the most traded one on an index. NSE's list does not give the expense ratio or the buy/sell spread; check them on the fund house's page before buying.</Why>
      </div>

      {pick && (
        <div className="card"><h3>₹100 a year ago: {pick} vs what it follows</h3><div className="small muted" style={{ marginBottom: 4 }}>Click any ETF in the table to draw it.</div><Growth symbol={pick} /></div>
      )}

      {!found && liq.length > 1 && (
        <div className="card">
          <h3>Where the trading is</h3>
          <div style={{ height: Math.max(140, liq.length * 30) }}><ResponsiveContainer><BarChart data={liq} layout="vertical" margin={{ top: 5, right: 30, left: 10, bottom: 5 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--line)" />
            <XAxis type="number" tick={{ fontSize: 11 }} tickFormatter={(v) => `₹${v} cr`} />
            <YAxis type="category" dataKey="s" width={110} tick={{ fontSize: 11 }} />
            <Tooltip contentStyle={TIP} formatter={(v) => [`₹${v} cr`, 'Traded today']} />
            <Bar dataKey="v" fill="var(--accent)" radius={[0, 4, 4, 0]} />
          </BarChart></ResponsiveContainer></div>
          <Why>Money traded today on each {g?.asset} ETF. All of them hold the same thing; the long bar is where buyers and sellers are, so your order fills near NAV. A stub bar means you may wait, or accept a worse price, to get out.</Why>
        </div>
      )}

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
