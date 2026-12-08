import { useEffect, useMemo, useState } from 'react'
import { CartesianGrid, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis } from 'recharts'
import { api, num, ok } from '../util'

// Funds & Bonds → Bond Desk. NSE's own list of bonds that trade on the cash market. T-Bill yields and current yields are
// worked out here from NSE's price, coupon and dates; nothing else is added. Yield to maturity of coupon bonds is not
// shown, because NSE's file lacks the exact maturity day (G-Secs) or the coupon frequency (company bonds).
const TIP = { background: 'var(--card)', border: '1px solid var(--line)', borderRadius: 8, fontSize: 12 }
const day = (d) => (d ? new Date(`${d}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '—')
const rs = (v) => (ok(v) ? `₹${num(Math.round(v))}` : '—')
const p2 = (v) => (ok(v) ? `${v.toFixed(2)}%` : '—')
const yrs = (d) => (ok(d) ? (d < 365 ? `${d} days` : `${(d / 365).toFixed(1)} yrs`) : '—')
function Why({ children }) {
  return <div className="small" style={{ background: 'var(--card2)', borderRadius: 8, padding: '8px 10px', marginTop: 8 }}><b>How to read it:</b> {children}</div>
}

const TABS = [
  ['tbill', 'T-Bills', 'Short loans to the Government of India (91, 182 or 364 days). Bought below ₹100, repaid at ₹100 on maturity; the gap is your return. No credit risk.'],
  ['gsec', 'G-Secs', 'Long loans to the Government of India. Pay the coupon (yearly interest on ₹100 face value) in two halves a year, and ₹100 back at maturity. No credit risk, but the price moves when interest rates move.'],
  ['sdl', 'State loans (SDL)', 'Loans to state governments. Like G-Secs, usually a little higher coupon. Hundreds of them trade only now and then.'],
  ['corp', 'Company bonds', 'Loans to companies and public-sector bodies (REC, IRFC, NHAI, NBFCs…). Higher coupons pay for the chance that the issuer cannot repay; check the issuer before buying.'],
]

function Table({ rows, kind }) {
  if (!rows.length) return <div className="small muted">Nothing here with the filters chosen.</div>
  return (
    <div className="tbl-wrap">
      <table className="tbl">
        <thead><tr>
          <th style={{ textAlign: 'left' }}>Bond</th><th>Price</th><th>Change</th>
          {kind === 'tbill' ? <><th>Matures</th><th>Days left</th><th>Yield</th></> : <><th>Coupon</th><th>Matures</th><th>Current yield</th>{kind !== 'corp' && <th>Yield to maturity</th>}</>}
          <th>Traded today</th>
        </tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.symbol + (r.series || '')}>
            <td style={{ textAlign: 'left' }}><b>{r.symbol}</b><div className="small muted">{r.issuer}{r.isin ? ` · ${r.isin}` : ''}{r.face && kind === 'corp' ? ` · face ₹${num(r.face)}` : ''}</div></td>
            <td>{ok(r.price) ? `₹${r.price}` : '—'}</td>
            <td className={!ok(r.chg_pct) ? '' : r.chg_pct >= 0 ? 't-good' : 't-bad'}>{p2(r.chg_pct)}</td>
            {kind === 'tbill' ? <><td>{day(r.maturity)}</td><td>{r.days_left}</td><td>{r.near ? <span className="muted">{p2(r.yield)}*</span> : <b>{p2(r.yield)}</b>}</td></>
              : <><td>{p2(r.coupon)}</td><td>{r.maturity ? <>{day(r.maturity)}<div className="small muted">{yrs(r.days_left)}</div></> : r.maturity_year}</td>
                <td>{kind === 'corp' ? <b>{p2(r.current_yield)}</b> : p2(r.current_yield)}{ok(r.nse_yield) && <div className="small muted">NSE yield {p2(r.nse_yield)}</div>}</td>
                {kind !== 'corp' && <td>{ok(r.ytm) ? <><b>{p2(r.ytm)}</b><div className="small muted">accrued ₹{r.accrued}</div></> : <span className="muted small">{r.qty ? 'maturity day not found' : '—'}</span>}</td>}</>}
            <td>{r.qty ? <>{num(r.qty)} units<div className="small muted">{rs(r.value)}</div></> : <span className="muted">no trade</span>}</td>
          </tr>))}</tbody>
      </table>
    </div>
  )
}

export default function BondDesk() {
  const [d, setD] = useState(null), [err, setErr] = useState(''), [tab, setTab] = useState('tbill')
  const [traded, setTraded] = useState(true), [q, setQ] = useState(''), [sort, setSort] = useState('value')
  const load = (force) => api(`/api/bonds${force ? '?force=1' : ''}`).then((x) => { setD(x); setErr('') }).catch((e) => setErr(e.message))
  useEffect(() => { load(false) }, [])
  const rows = useMemo(() => {
    let r = (d?.rows || []).filter((x) => x.kind === tab)
    if (traded) r = r.filter((x) => x.qty > 0)
    if (q.trim()) { const w = q.trim().toLowerCase(); r = r.filter((x) => `${x.symbol} ${x.issuer} ${x.isin}`.toLowerCase().includes(w)) }
    const key = { value: (x) => -(x.value || 0), yield: (x) => -((tab === 'tbill' ? x.yield : x.current_yield) || -99), soon: (x) => (x.days_left ?? x.maturity_year * 365) }[sort]
    return [...r].sort((a, b) => key(a) - key(b)).slice(0, 150)
  }, [d, tab, traded, q, sort])
  const curve = useMemo(() => (d?.rows || []).filter((x) => x.kind === 'tbill' && x.qty > 0 && !x.near && ok(x.yield) && x.yield > 0 && x.yield < 20).map((x) => ({ days: x.days_left, y: x.yield, sym: x.symbol, v: x.value })), [d])
  const counts = useMemo(() => Object.fromEntries(TABS.map(([k]) => [k, (d?.rows || []).filter((x) => x.kind === k && x.qty > 0).length])), [d])
  if (err) return <div className="card t-bad">{err}</div>
  if (!d) return <div className="card small muted">Loading NSE's bond list…</div>
  if (d.error) return <div className="card small t-bad">{d.error}</div>
  const info = TABS.find(([k]) => k === tab)
  return (
    <div>
      <div className="card">
        <h2 style={{ margin: '0 0 2px' }}>Bond Desk</h2>
        <div className="small muted">Bonds you can buy on NSE through any stock broker, like a share. NSE time {d.as_of || '—'}{d.market ? ` · ${d.market}` : ''} · read {d.built} <button className="btn ghost" style={{ marginLeft: 6, padding: '2px 8px' }} onClick={() => load(true)}>Refresh</button></div>
        {d.stale && <div className="small t-warn" style={{ marginTop: 4 }}>{d.stale}</div>}
      </div>
      {curve.length > 2 && (
        <div className="card">
          <h3>T-Bill yields by time to maturity</h3>
          <div style={{ height: 230 }}><ResponsiveContainer><ScatterChart margin={{ top: 10, right: 20, left: 0, bottom: 10 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--line)" />
            <XAxis type="number" dataKey="days" name="Days left" unit=" d" tick={{ fontSize: 11 }} />
            <YAxis type="number" dataKey="y" name="Yield" unit="%" domain={['auto', 'auto']} tick={{ fontSize: 11 }} />
            <ZAxis type="number" dataKey="v" range={[30, 220]} />
            <Tooltip contentStyle={TIP} formatter={(v, n) => (n === 'Yield' ? `${Number(v).toFixed(2)}%` : n === 'Days left' ? `${v} days` : rs(v))} labelFormatter={() => ''} />
            <Scatter data={curve} fill="#0f9d8a" /></ScatterChart></ResponsiveContainer></div>
          <Why>Each dot is a T-Bill that traded today; bigger dot = more money traded. Yield = (100 ÷ price − 1) × 365 ÷ days left — exact, because a T-Bill pays only ₹100 at maturity. Tiny trades can sit far from the rest; trust the big dots more. Compare with your savings account or a liquid fund: this is what the government pays for a loan of that length today.</Why>
        </div>
      )}
      <div className="card">
        <div className="row" style={{ gap: 6, flexWrap: 'wrap', marginBottom: 8 }}>
          {TABS.map(([k, label]) => <button key={k} className={`btn ${tab === k ? 'active' : 'ghost'}`} onClick={() => setTab(k)}>{label} <span className="small muted">({counts[k]} traded)</span></button>)}
        </div>
        <div className="small" style={{ marginBottom: 8 }}>{info[2]}</div>
        <div className="row" style={{ gap: 10, flexWrap: 'wrap', alignItems: 'center', marginBottom: 8 }}>
          <input placeholder="Search symbol, issuer or ISIN" value={q} onChange={(e) => setQ(e.target.value)} style={{ maxWidth: 260 }} />
          <label className="small"><input type="checkbox" checked={traded} onChange={(e) => setTraded(e.target.checked)} /> Only those traded today</label>
          <select value={sort} onChange={(e) => setSort(e.target.value)}><option value="value">Most traded</option><option value="yield">Highest yield</option><option value="soon">Soonest maturity</option></select>
        </div>
        <Table rows={rows} kind={tab} />
        <Why>
          {tab === 'tbill' ? 'Yield is the yearly return if you buy at this price and hold to maturity. * Under 30 days left: a 10-paise price change moves the yield by whole percent, so treat it loosely.' : <>Current yield = yearly coupon ÷ price: the interest you get each year on the money you pay today. It is not the full return to maturity, which also includes the gain (price below face value) or loss (price above face value) at repayment. {tab === 'corp' ? "The full yield to maturity is not shown because NSE's file does not say how often each company bond pays interest." : <> <b>Yield to maturity</b> is the full yearly return if you buy at today's price and hold to the end: every half-yearly coupon plus the ₹100 back, worked out from the exact maturity day in NSE's own quote for the bond (shown for bonds traded today). It assumes NSE's price is the clean price, with accrued interest (shown) paid on top, as G-Sec trades settle.</>}</>}
          {' '}Many bonds trade only a few units a day, so one small trade can set a strange price — check the traded amount before trusting a price.
        </Why>
      </div>
      <p className="disclaimer">From NSE's "Bonds traded in Capital Market" list; yields worked out by EquityLens as explained above. Research aid, not investment advice.</p>
    </div>
  )
}
