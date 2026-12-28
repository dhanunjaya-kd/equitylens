import { useEffect, useRef, useState } from 'react'
import { useRefresh } from '../refresh'
import { Bar, BarChart, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, num, ok, pct } from '../util'
import { post } from '../components/EntryCard'

// Funds & Bonds → My Funds. The investor's own CAMS / KFintech CAS, read on this computer. Units, cost and every
// transaction come from the statement; today's value is units × the latest NAV; returns are XIRR on those dated
// transactions; the look-through uses each fund's own monthly portfolio file (same reader as Fund Lens).
const TIP = { background: 'var(--card)', border: '1px solid var(--line)', borderRadius: 8, fontSize: 12 }
const PIE = ['#0f9d8a', '#3b82f6', '#f59e0b', '#ef4444', '#8b5cf6', '#14b8a6', '#ec4899', '#84cc16', '#64748b', '#a3a3a3', '#cbd5e1']
const CAPS = [['large', 'Large', '#0f9d8a'], ['mid', 'Mid', '#3b82f6'], ['small', 'Small', '#f59e0b'], ['foreign', 'Foreign', '#8b5cf6'], ['unranked', 'Not ranked', '#94a3b8']]
const rs = (v) => (ok(v) ? `₹${num(Math.round(v))}` : '—')
const day = (d) => (d ? new Date(`${d}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '—')
const tone = (v) => (!ok(v) ? '' : v >= 0 ? 't-good' : 't-bad')
const mon = (m) => (m ? new Date(`${m}-01T00:00:00`).toLocaleDateString('en-IN', { month: 'short', year: 'numeric' }) : '—')
function Why({ children }) {
  return <div className="small" style={{ background: 'var(--card2)', borderRadius: 8, padding: '8px 10px', marginTop: 8 }}><b>How to read it:</b> {children}</div>
}
function Fact({ k, v, sub }) {
  return <div className="card" style={{ margin: 0, padding: '10px 12px' }}><div className="small muted">{k}</div><div style={{ fontSize: 20, fontWeight: 700 }}>{v}</div>{sub && <div className="small muted">{sub}</div>}</div>
}

function Upload({ onDone, again }) {
  const [busy, setBusy] = useState(false), [err, setErr] = useState(''), [pw, setPw] = useState('')
  const file = useRef(null)
  const send = () => {
    const f = file.current?.files?.[0]
    if (!f) { setErr('Choose the CAS PDF first.'); return }
    setBusy(true); setErr('')
    const rd = new FileReader()
    rd.onload = async () => {
      try { onDone(await post('/api/funds/mycas', { data: String(rd.result).split(',')[1], password: pw })) } catch (e) { setErr(e.message) } finally { setBusy(false); setPw('') }
    }
    rd.readAsDataURL(f)
  }
  return (
    <div className="card">
      <h3>{again ? 'Load a newer statement' : 'Load your mutual fund statement (CAS)'}</h3>
      {!again && <div className="small" style={{ marginBottom: 8 }}>
        Ask for a <b>detailed</b> Consolidated Account Statement at camsonline.com (Investor Services → Mailback → CAS – CAMS + KFintech) or at kfintech.com. Choose
        "Detailed (includes transactions)", period "Since inception", and set a password. The PDF arrives by e-mail and covers every fund house, including what you bought on Groww, Zerodha or any other app. A depository CAS also works, but has no transactions, so your return can't be worked out from it.
      </div>}
      <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
        <input ref={file} type="file" accept="application/pdf,.pdf" />
        <input type="password" placeholder="PDF password" value={pw} onChange={(e) => setPw(e.target.value)} style={{ maxWidth: 200 }} autoComplete="off" />
        <button className="btn" disabled={busy} onClick={send}>{busy ? 'Reading…' : 'Read statement'}</button>
      </div>
      {err && <div className="small t-bad" style={{ marginTop: 6 }}>{err}</div>}
      <div className="small muted" style={{ marginTop: 6 }}>Read on this computer. Kept: scheme names, units, cost and transactions. Not kept: the PDF, the password, your PAN, name, e-mail, phone or address.</div>
    </div>
  )
}

function Funds({ x }) {
  return (
    <div className="card">
      <h3>Your funds</h3>
      <div className="tbl-wrap">
        <table className="tbl">
          <thead><tr><th style={{ textAlign: 'left' }}>Fund</th><th>Value today</th><th>Share</th><th>Cost</th><th>Gain</th><th>Your return (XIRR)</th><th>Expense ratio</th></tr></thead>
          <tbody>{x.funds.map((f) => (
            <tr key={`${f.cas_name}${f.folio}`}>
              <td style={{ textAlign: 'left' }}>{f.code ? <a href={`#/funds/${f.code}`}>{f.name}</a> : f.name}
                <div className="small muted">{f.category?.split('-').pop()?.trim()} · folio {f.folio} · {num(f.units)} units × ₹{f.nav} ({day(f.nav_date)}){f.sip_months ? ` · SIP in ${f.sip_months} months` : ''}{f.code && !f.direct ? <span className="t-warn"> · Regular plan</span> : null}</div></td>
              <td><b>{rs(f.value)}</b></td><td>{f.weight.toFixed(1)}%</td><td>{rs(f.cost)}</td>
              <td className={tone(f.gain)}>{rs(f.gain)}</td>
              <td className={tone(f.xirr)}>{f.xirr != null ? pct(f.xirr) : '—'}<div className="small muted">since {day(f.first)}</div></td>
              <td>{f.ter != null ? `${f.ter}%` : '—'}</td>
            </tr>))}</tbody>
        </table>
      </div>
      {x.missing?.length > 0 && <div className="small t-warn" style={{ marginTop: 6 }}>Not matched to the available schemes, so valued at the statement's own NAV: {x.missing.join(', ')}.</div>}
      <Why>Cost is what the statement says you paid for the units you still hold. XIRR is the yearly return on your actual dated purchases and sales — the right measure for SIPs, where money goes in at different times. Today's value uses the latest NAV, which can be a day newer than the statement.</Why>
    </div>
  )
}

function Look({ L, total }) {
  const capRow = [CAPS.reduce((o, [k]) => ({ ...o, [k]: L.mix?.[k] || 0 }), { name: 'Shares' })]
  return (
    <>
      {L.loading?.length > 0 && <div className="card small muted">Reading the monthly portfolio of {L.loading.length} fund{L.loading.length > 1 ? 's' : ''} ({L.loading.join(', ')})… this page refreshes by itself.</div>}
      <div className="card">
        <h3 style={{ marginBottom: 2 }}>What you really own — stock by stock</h3>
        <div className="small muted">Look-through of {L.covered_pct}% of your money ({L.done.length} funds, using each fund's latest monthly portfolio: {L.done.map((d) => `${d.name.split(' - ')[0]} ${mon(d.month)}`).join('; ')}). {L.n_stocks} different companies in all.</div>
        <div className="tbl-wrap" style={{ marginTop: 6 }}>
          <table className="tbl"><thead><tr><th style={{ textAlign: 'left' }}>Company</th><th>Of all your fund money</th><th>About</th><th style={{ textAlign: 'left' }}>Held through</th></tr></thead>
            <tbody>{L.stocks.slice(0, 20).map((s) => (
              <tr key={s.isin}><td style={{ textAlign: 'left' }}>{s.name}</td><td><b>{s.pct.toFixed(2)}%</b></td><td>{rs(total * s.pct / 100)}</td>
                <td style={{ textAlign: 'left' }} className="small">{s.via.map((v) => `${v.fund.split(' - ')[0]} (${v.pct.toFixed(1)}%)`).join(', ')}</td></tr>))}</tbody></table>
        </div>
        <Why>A stock's share here is the fund's share of your money times the stock's share of that fund, added up over every fund that holds it. The rupee amount is that share of today's total value. A company held by several of your funds shows how much the funds repeat each other.</Why>
      </div>
      <div className="row" style={{ gap: 12, flexWrap: 'wrap', alignItems: 'stretch' }}>
        <div className="card" style={{ flex: '1 1 340px' }}>
          <h3>Sectors across all your funds</h3>
          <div style={{ height: 240 }}><ResponsiveContainer><PieChart>
            <Pie data={L.sectors} dataKey="pct" nameKey="name" innerRadius={50} outerRadius={90} paddingAngle={1}>{L.sectors.map((s, i) => <Cell key={s.name} fill={PIE[i % PIE.length]} />)}</Pie>
            <Tooltip contentStyle={TIP} formatter={(v) => `${Number(v).toFixed(2)}%`} /></PieChart></ResponsiveContainer></div>
          <table className="tbl"><tbody>{L.sectors.map((s, i) => <tr key={s.name}><td style={{ textAlign: 'left' }}><span style={{ display: 'inline-block', width: 9, height: 9, borderRadius: 2, background: PIE[i % PIE.length], marginRight: 6 }} />{s.name}</td><td>{s.pct.toFixed(2)}%</td></tr>)}</tbody></table>
          <Why>Sector names follow standard industry groups; a fund house's own spelling of the same industry is merged into it, and a label that isn't plainly the same is kept as printed. Percentages are of all your fund money; the rest is cash, bonds, gold and anything that is not a share.</Why>
        </div>
        <div className="card" style={{ flex: '1 1 340px' }}>
          <h3>Company size mix</h3>
          {!L.has_caps ? <div className="small muted">The company size list did not load, so the size mix is not shown.</div> : (
            <>
              <div style={{ height: 90 }}><ResponsiveContainer><BarChart data={capRow} layout="vertical" margin={{ left: 0, right: 10 }}>
                <XAxis type="number" hide domain={[0, 'dataMax']} /><YAxis type="category" dataKey="name" hide />
                <Tooltip contentStyle={TIP} formatter={(v) => `${Number(v).toFixed(2)}%`} />
                {CAPS.map(([k, label, c]) => <Bar key={k} dataKey={k} name={label} stackId="a" fill={c} />)}</BarChart></ResponsiveContainer></div>
              <table className="tbl"><tbody>{CAPS.map(([k, label, c]) => <tr key={k}><td style={{ textAlign: 'left' }}><span style={{ display: 'inline-block', width: 9, height: 9, borderRadius: 2, background: c, marginRight: 6 }} />{label}</td><td>{(L.mix?.[k] || 0).toFixed(2)}%</td><td>{rs(total * (L.mix?.[k] || 0) / 100)}</td></tr>)}</tbody></table>
              <Why>Large = the top 100 companies by average market value, Mid = 101–250, Small = the rest (ranked for the six months to {day(L.cap_period)}). "Not ranked" is a listed share missing from that list, usually a new listing.</Why>
            </>)}
        </div>
      </div>
      {L.overlap?.length > 0 && (
        <div className="card">
          <h3>How much your funds repeat each other</h3>
          <table className="tbl"><thead><tr><th style={{ textAlign: 'left' }}>Pair of funds</th><th>Overlap</th><th>Stocks in common</th></tr></thead>
            <tbody>{L.overlap.map((p) => <tr key={p.a + p.b}><td style={{ textAlign: 'left' }}>{p.a.split(' - ')[0]} + {p.b.split(' - ')[0]}</td>
              <td className={p.pct > 50 ? 't-bad' : p.pct > 30 ? 't-warn' : 't-good'}><b>{p.pct.toFixed(1)}%</b></td><td>{p.common}</td></tr>)}</tbody></table>
          <Why>Overlap adds up, for each stock both funds own, the smaller of the two weights. Above about 50%, the second fund adds little spread; below 30%, the two are doing different jobs.</Why>
        </div>
      )}
      {L.skipped?.length > 0 && <div className="card small muted">No look-through for: {L.skipped.map((s) => `${s.name} (${s.why})`).join('; ')}.</div>}
    </>
  )
}

const CLS = { equity: 'Equity', debt: 'Debt', other: 'Gold / intl / FoF', check: 'Check' }
function Tax({ t }) {
  if (t.error) return <div className="card small muted">Tax view not available: {t.error}</div>
  const e = t.equity, used = Math.max(0, e.lt_realised), done = t.rows.filter((r) => !r.skip), skipped = t.rows.filter((r) => r.skip)
  return (
    <div className="card">
      <h3 style={{ marginBottom: 2 }}>Tax view — financial year {t.fy}</h3>
      <div className="small muted">Worked out from your statement's own purchases and sales, oldest units first (first-in-first-out, as the tax rules require).</div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 10, margin: '10px 0' }}>
        <Fact k="Equity long-term gains booked" v={rs(e.lt_realised)} sub={`since ${day(t.fy_from)}`} />
        <Fact k="Tax-free room left" v={<span className="t-good">{rs(e.room)}</span>} sub={`of ₹1,25,000 a year`} />
        <Fact k="Equity short-term gains booked" v={rs(e.st_realised)} sub={e.tax_st_so_far ? `≈ ${rs(e.tax_st_so_far)} tax at 20%` : 'no tax due on these'} />
        <Fact k="Unbooked equity gains" v={rs(e.unrealised_lt + e.unrealised_st)} sub={`long-term ${rs(e.unrealised_lt)} · short-term ${rs(e.unrealised_st)}`} />
      </div>
      <div style={{ height: 10, background: 'var(--card2)', borderRadius: 5, overflow: 'hidden', marginBottom: 4 }}>
        <div style={{ width: `${Math.min(100, used / e.limit * 100)}%`, height: '100%', background: used > e.limit ? '#ef4444' : '#0f9d8a' }} /></div>
      <div className="small muted" style={{ marginBottom: 8 }}>₹1.25 lakh yearly limit used: {rs(used)}{e.tax_lt_so_far ? ` · above the limit, ≈ ${rs(e.tax_lt_so_far)} tax at 12.5%` : ''}</div>
      <div className="tbl-wrap">
        <table className="tbl">
          <thead><tr><th style={{ textAlign: 'left' }}>Fund</th><th>Tax class</th><th>Booked this year</th><th>Unbooked: long-term</th><th>Unbooked: short-term</th><th style={{ textAlign: 'left' }}>Worth knowing</th></tr></thead>
          <tbody>{done.map((r) => (
            <tr key={r.name}>
              <td style={{ textAlign: 'left' }}>{r.name.split(' - ')[0]}<div className="small muted">{r.n_lots} purchase lots{r.grandfathered ? ' · pre-2018 units use the 31 Jan 2018 NAV' : ''}</div></td>
              <td title={r.class_why}><span className={r.class === 'check' ? 't-warn' : ''}>{CLS[r.class]}</span></td>
              <td>{rs(r.realised.lt + r.realised.st)}<div className="small muted">LT {rs(r.realised.lt)} · ST {rs(r.realised.st)}</div></td>
              <td className={tone(r.unrealised.lt)}>{r.class === 'debt' ? '—' : rs(r.unrealised.lt)}</td>
              <td className={tone(r.unrealised.st)}>{rs(r.unrealised.st)}</td>
              <td style={{ textAlign: 'left' }} className="small">
                {r.harvest && <div className="t-good">Sell {num(r.harvest.units)} units (≈ {rs(r.harvest.amount)}) and buy back: books {rs(r.harvest.gain)} of gains tax-free this year.</div>}
                {r.next_long && <div>{num(r.next_long.units)} units turn long-term on {day(r.next_long.date)} (gain now {rs(r.next_long.gain)}) — selling before that is taxed {r.class === 'equity' ? 'at 20%' : 'at your slab rate'}.</div>}
                {r.locked_units > 0 && <div className="t-warn">{num(r.locked_units)} units still in the 3-year ELSS lock-in.</div>}
                {r.class === 'debt' && <div className="muted">All gains taxed at your slab rate, however long you hold.</div>}
                {r.class === 'check' && <div className="t-warn">{r.class_why}</div>}
              </td>
            </tr>))}</tbody>
        </table>
      </div>
      {skipped.length > 0 && <div className="small muted" style={{ marginTop: 6 }}>Not worked out: {skipped.map((r) => `${r.name.split(' - ')[0]} (${r.skip})`).join('; ')}.</div>}
      <Why>Equity funds: long-term after 12 months, taxed 12.5% on the year's long-term gains above ₹1.25 lakh; short-term 20%. Gold, international and fund-of-funds: long-term after 24 months at 12.5%, otherwise your slab rate. Debt funds bought from April 2023: your slab rate always. Units bought before 1 Feb 2018 count their cost as at least the 31 Jan 2018 NAV. Cess and surcharge are not added. "Sell and buy back" uses this year's tax-free room by resetting the cost; exit loads (usually none after one year) and gains you booked in shares or other funds elsewhere are not counted here, so check them before acting. Not tax advice.</Why>
    </div>
  )
}

export default function MyFunds() {
  const [x, setX] = useState(null), [err, setErr] = useState('')
  useRefresh(() => api('/api/funds/mycas').then((r) => {
    setX((prev) => prev?.loaded === x?.loaded ? r : prev)
    setErr('')
  }).catch(() => {}), x?.status === 'empty' || x?.look?.loading?.length ? 0 : 900000)
  useEffect(() => {
    let alive = true, t = null
    const load = () => api('/api/funds/mycas').then((r) => {
      if (!alive) return
      setX(r); setErr('')
      if (r.look?.loading?.length) t = setTimeout(load, 5000)
    }).catch((e) => alive && setErr(e.message))
    load()
    return () => { alive = false; clearTimeout(t) }
  }, [x?.loaded])
  const forget = async () => { if (!window.confirm('Remove the saved statement from EquityLens?')) return; await api('/api/funds/mycas', { method: 'DELETE' }); setX({ status: 'empty' }) }
  if (err) return <div className="card t-bad">{err}</div>
  if (!x) return <div className="card small muted">Loading…</div>
  if (x.status === 'empty') return <div><Upload onDone={setX} /></div>
  const alloc = x.funds.map((f) => ({ name: f.name.split(' - ')[0], v: f.weight }))
  return (
    <div>
      <div className="card">
        <h2 style={{ margin: '0 0 2px' }}>My Funds</h2>
        <div className="small muted">Statement {day(x.period.from)} to {day(x.period.to)} · loaded {x.loaded} · values at the latest NAV</div>
        {x.depository && <div className="small t-warn" style={{ marginTop: 4 }}>This is a depository statement. It has holdings and cost but no dated transactions, so "your return" (XIRR) is not shown. A detailed CAS from CAMS or KFintech adds it.</div>}
        {x.warnings?.length > 0 && <div className="small t-warn" style={{ marginTop: 4 }}>The statement reader noted: {x.warnings.join(' · ')}</div>}
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 10, marginBottom: 12 }}>
        <Fact k="Value today" v={rs(x.total)} sub={`${x.funds.length} funds`} />
        <Fact k="Cost of what you hold" v={rs(x.cost)} />
        <Fact k="Gain" v={<span className={tone(x.gain)}>{rs(x.gain)}</span>} sub={x.cost ? `${pct(x.gain / x.cost * 100)} on cost` : null} />
        <Fact k="Your return (XIRR)" v={<span className={tone(x.xirr)}>{x.xirr != null ? pct(x.xirr) : '—'}</span>} sub="all funds, sold ones included" />
        <Fact k="Average expense ratio" v={x.ter ? `${x.ter.weighted}%` : '—'} sub={x.ter ? `≈ ${rs(x.ter.yearly_rupees)} a year · ${x.ter.covered_pct}% of money` : 'unavailable'} />
      </div>
      {x.regular?.length > 0 && <div className="card small t-warn">Regular plan{x.regular.length > 1 ? 's' : ''}: {x.regular.join(', ')}. The same fund's Direct plan has a lower expense ratio — the gap is shown in Fund Lens under Cost.</div>}
      <div className="card">
        <h3>Where your money is</h3>
        <div style={{ height: Math.max(120, alloc.length * 34) }}><ResponsiveContainer><BarChart data={alloc} layout="vertical" margin={{ left: 10, right: 30 }}>
          <XAxis type="number" unit="%" /><YAxis type="category" dataKey="name" width={190} tick={{ fontSize: 12 }} />
          <Tooltip contentStyle={TIP} formatter={(v) => `${Number(v).toFixed(1)}%`} /><Bar dataKey="v" name="Share" fill="#0f9d8a" radius={[0, 4, 4, 0]} /></BarChart></ResponsiveContainer></div>
      </div>
      <Funds x={x} />
      {x.tax && <Tax t={x.tax} />}
      {x.look && <Look L={x.look} total={x.total} />}
      <Upload onDone={setX} again />
      <div className="card small"><button className="btn ghost" onClick={forget}>Remove the saved statement</button></div>
      <p className="disclaimer">Check the valuation dates. For research only.</p>
    </div>
  )
}
