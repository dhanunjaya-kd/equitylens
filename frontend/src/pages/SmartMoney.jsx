import { useMemo, useState } from 'react'
import { useFeed } from '../refresh'
import MoneyFlow from './MoneyFlow'
import { FnoBadge, FnoToggle, Logo, UniverseChips, useFno, useUniv } from '../components/ui'
import { getMarket, go, inUniv, num, ok, signed, UNIVERSES, watchlist } from '../util'

const fmtDate = (s) => (s ? new Date(s + 'T12:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '—')
function SessionNote({ data }) {
  if (!data) return null
  if (data.demo) return <div className="small t-warn">Demo data</div>
  if (data.target && (!data.date || data.date < data.target)) return <div className="small t-warn">Waiting for NSE data for {fmtDate(data.target)}. Checking automatically.</div>
  return data.saved ? <div className="small t-warn">Showing the last saved file.</div> : null
}
const cr = (v) => (ok(v) ? `${v < 0 ? '-' : ''}₹${num(Math.abs(v), Math.abs(v) < 10 ? 2 : 0)} Cr` : '—')
const usd = (v) => (ok(v) ? `${v < 0 ? '-' : ''}$${num(Math.abs(v), Math.abs(v) < 10 ? 2 : 1)}M` : '—')
const SideTag = ({ s }) => <span className={`tagc ${s === 'BUY' ? 'good' : s === 'SELL' ? 'bad' : 'warnc'}`} style={{ marginLeft: 0 }}>{s === 'BUY' ? '🟢 BUY' : s === 'SELL' ? '🔴 SELL' : s === 'PLEDGE' ? '🔒 PLEDGE' : s}</span>

// ---------------------------------------------------------------- small pieces reused on the stock page
export function SurveillanceBanner({ flags }) {
  if (!flags?.length) return null
  const high = flags.some((f) => f.severity === 'high')
  return (
    <div className={`card surv ${high ? 'surv-high' : ''}`}>
      <b>🚨 NSE surveillance</b>
      <div className="surv-tags">{flags.map((f) => <span key={f.measure} className={`tagc ${f.severity === 'high' ? 'bad' : 'warnc'}`}>{f.label}</span>)}</div>
      <div className="small muted">The exchange watches this stock more closely (higher margins, price bands or trade-for-trade). Usually a sign of excess speculation, weak finances or pledged shares.</div>
    </div>
  )
}

function DeliveryBars({ series }) {
  if (!series?.length) return null
  const max = 100
  return (
    <div className="dbars">
      {series.map((s) => (
        <div key={s.date} className="dbar" title={`${s.date}: ${s.dp}% delivery`}>
          <div className="dfill" style={{ height: `${((s.dp || 0) / max) * 100}%`, background: s.dp >= 60 ? 'var(--good)' : s.dp >= 40 ? 'var(--ok)' : 'var(--neutral)' }} />
          <span>{new Date(s.date + 'T12:00:00').getDate()}</span>
        </div>
      ))}
    </div>
  )
}

function InsiderTable({ rows, us, showCo }) {
  if (!rows?.length) return <div className="small muted">No insider trades in this period.</div>
  return (
    <div className="ins-list">
      {rows.slice(0, 80).map((r, i) => (
        <div key={i} className={`ins-row ${r.market ? '' : 'dim'}`} onClick={() => showCo && go(`stock/${r.symbol}/money`)}>
          {showCo && <Logo sym={r.symbol} name={r.name} size={28} />}
          <div className="grow" style={{ minWidth: 0 }}>
            {showCo && <div className="ellip"><b>{r.name}</b> <span className="small muted">{String(r.symbol).replace('US:', '')}</span>{r.fno && <FnoBadge />}</div>}
            <div className={showCo ? 'small ellip' : 'ellip'}><SideTag s={r.side} /> <b>{r.person || '—'}</b> <span className="muted">· {us ? r.role : r.category}{r.promoter ? ' 👑' : ''}</span></div>
            <div className="small muted">{fmtDate(r.date)} · {us ? r.type : (r.mode || r.type)}{ok(r.qty) ? ` · ${num(r.qty)} sh` : ''}{ok(r.price) ? ` @ ${us ? '$' : '₹'}${num(r.price, 2)}` : ''}{!us && ok(r.after_pct) ? ` · holds ${r.after_pct}% after` : ''}</div>
          </div>
          <div className={`ins-val ${r.side === 'BUY' ? 't-good' : r.side === 'SELL' ? 't-bad' : ''}`}>{us ? usd(r.value) : cr(r.value)}</div>
        </div>
      ))}
    </div>
  )
}

function Summary({ s, us }) {
  if (!s) return null
  return (
    <div className="grid3" style={{ marginBottom: 10 }}>
      <div className="tile"><div className="k">Open-market buys</div><div className="v t-good">{s.buys} · {us ? usd(s.buy_value) : cr(s.buy_value)}</div></div>
      <div className="tile"><div className="k">Open-market sells</div><div className="v t-bad">{s.sells} · {us ? usd(s.sell_value) : cr(s.sell_value)}</div></div>
      <div className="tile"><div className="k">Net</div><div className={`v ${s.net_value >= 0 ? 't-good' : 't-bad'}`}>{us ? usd(s.net_value) : cr(s.net_value)}</div></div>
    </div>
  )
}

// ---------------------------------------------------------------- stock page tab
export function StockMoney({ data }) {
  const d = data
  if (!d) return <div className="card empty">Loading insider trades, delivery and deals…</div>
  if (d.errors?.all) return <div className="card t-warn">{d.errors.all}</div>
  const us = d.symbol.startsWith('US:')
  const del = d.delivery
  const err = d.errors || {}
  return (
    <div className="flow-cols">
      {!us && (
        <div className="card">
          <h3>📦 Delivery (last {del?.series?.length || 0} sessions)</h3>
          {err.delivery && <div className="small t-warn">⚠️ {err.delivery}</div>}
          {del ? (
            <>
              <div className="grid3">
                <div className="tile"><div className="k">Delivery · {fmtDate(del.today.date)}</div><div className="v">{ok(del.today.dp) ? `${num(del.today.dp, 1)}%` : '—'}</div></div>
                <div className="tile"><div className="k">Prior sessions’ average</div><div className="v">{ok(del.avg_dp) ? `${del.avg_dp}%` : '—'}</div></div>
                <div className="tile"><div className="k">Delivery qty vs avg</div><div className={`v ${del.dq_x >= 1.5 ? 't-good' : ''}`}>{ok(del.dq_x) ? `${del.dq_x}×` : '—'}</div></div>
              </div>
              <DeliveryBars series={del.series} />
              <div className="small muted">Delivery % = share of traded quantity actually taken into demat (not intraday). High delivery on up-days = real buying; on down-days = real selling.</div>
            </>
          ) : !err.delivery && <div className="small muted">No delivery data for this stock.</div>}
        </div>
      )}
      <div className="card">
        <h3>👔 Insider trades {us ? '(Form 4, last 6 months)' : '(promoters, directors, KMP · last 90 days)'}</h3>
        {err.insiders && <div className="small t-warn">⚠️ {err.insiders}</div>}
        <Summary s={d.insiders?.summary} us={us} />
        {d.insiders?.summary?.cluster && <div className="small t-good" style={{ marginBottom: 8 }}>✅ Cluster buying: 2+ insiders bought in the last 30 days — historically one of the stronger insider signals.</div>}
        <InsiderTable rows={d.insiders?.rows} us={us} />
        <div className="small muted" style={{ marginTop: 6 }}>Faded rows are not open-market trades (awards, option exercises, tax withholding, gifts) and say little about the insider's view.</div>
      </div>
      {!us && (
        <div className="card">
          <h3>🤝 Bulk & block deals</h3>
          {err.deals && <div className="small t-warn">⚠️ {err.deals}</div>}
          {d.deals?.length ? d.deals.map((x, i) => (
            <div key={i} className="ins-row">
              <div className="grow"><div className="ellip"><SideTag s={x.side} /> <b>{x.client}</b></div>
                <div className="small muted">{fmtDate(x.date)} · {x.kind} deal{x.also_bulk ? ' (also in the bulk list)' : ''} · {num(x.qty)} sh @ ₹{num(x.price, 2)}</div></div>
              <div className={`ins-val ${x.side === 'BUY' ? 't-good' : 't-bad'}`}>{cr(x.value)}</div>
            </div>
          )) : <div className="small muted">No matching trades in saved NSE reports.</div>}
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- market page
const IN_TABS = [['flow', '💰 Money flow'], ['delivery', '📦 Delivery'], ['deals', '🤝 Bulk & block'], ['insiders', '👔 Insider trades'], ['surv', '🚨 Surveillance']]

function Delivery() {
  const [list, setList] = useState('buying')
  const [fno] = useFno()
  const [univ] = useUniv()
  const [d, err] = useFeed(`/api/flows/delivery?basis=2&universe=${univ}&fno=${fno}`, 120000)
  const L = [['buying', '🟢 Delivery buying', 'Price up, delivery ≥ 50% and delivery quantity ≥ 1.5× its available prior-session average'],
    ['selling', '🔴 Delivery selling', 'Price down with high delivery quantity and percentage'],
    ['highest', '🏦 Highest delivery %', 'Biggest share of volume taken into demat today'],
    ['value', '💰 Delivery value', 'Delivered shares × closing price (₹ cr)']]
  const rows = d?.lists?.[list] || []
  return (
    <>
      <div className="card" style={{ paddingBottom: 8 }}>
        <div className="list-chips">{L.map(([k, l]) => <button key={k} className={`tab ${list === k ? 'on' : ''}`} onClick={() => setList(k)}>{l} {d && <span className="cnt">{d.lists[k].length}</span>}</button>)}</div>
        <div className="small muted" style={{ marginTop: 6 }}>{d?.actions_incomplete && "Corporate action coverage is incomplete. "}{L.find((x) => x[0] === list)[2]}{d ? ` · session ${fmtDate(d.date)}` : ''}.</div>
        <SessionNote data={d} />
      </div>
      {err && <div className="card t-bad">⚠️ {err}</div>}
      {!d && !err && <div className="card empty">Loading delivery figures…</div>}
      {d && (
        <div className="card" style={{ padding: 0 }}>
          {rows.length === 0 && <div className="empty">Nothing qualifies for {fmtDate(d.date)}.</div>}
          {rows.map((r, i) => (
            <div key={r.symbol} className="mv-row" onClick={() => go(`stock/${r.symbol}/money`)}>
              <div className="rank-num">{i + 1}</div>
              <Logo sym={r.symbol} name={r.name} size={30} />
              <div className="grow" style={{ minWidth: 0 }}>
                <div className="ellip"><b>{r.name}</b> <span className="small muted">{r.symbol}</span>{r.fno && <FnoBadge />}</div>
                <div className="small muted ellip">Delivery {num(r.dp, 1)}% (avg {ok(r.avg_dp) ? r.avg_dp + '%' : '—'}) · {ok(r.dq_x) ? `${r.dq_x}× usual qty` : ''} · {cr(r.deliv_value)} delivered</div>
              </div>
              <div className="cal-num"><b>₹{num(r.close, 2)}</b><div className={`small ${r.ret >= 0 ? 't-good' : 't-bad'}`}>{signed(r.ret, 2, '%')}</div></div>
            </div>
          ))}
        </div>
      )}
    </>
  )
}

function Deals() {
  const [day, selectDay] = useState('')
  const [kind, setKind] = useState(''), [side, setSide] = useState('')
  const [query, setQuery] = useState('')
  // Start with the full exchange, even when another page is restricted to an index.
  const [univ, setUniv] = useState('ALL'), [fno, setFno] = useState(false)
  const [d, err] = useFeed('/api/flows/deals' + (day ? '?day=' + day : ''), 120000)
  const dates = d?.dates || []
  const i = dates.indexOf(d?.date)
  const term = query.trim().toLowerCase()
  const rows = (d?.rows || []).filter((r) => (!side || r.side === side) && (!fno || r.fno) && inUniv(r, univ)
    && (!kind || r.kind === kind || (kind === 'bulk' && r.also_bulk))
    && (!term || [r.symbol, r.name, r.client].join(' ').toLowerCase().includes(term)))
  const filtered = !!(kind || side || term || fno || univ !== 'ALL')
  const buys = rows.filter((r) => r.side === 'BUY'), sells = rows.filter((r) => r.side === 'SELL')
  const value = (list) => '₹' + num(list.reduce((n, r) => n + r.qty * r.price, 0) / 1e7, 2) + ' Cr'
  const reset = () => { setKind(''); setSide(''); setQuery(''); setUniv('ALL'); setFno(false) }
  const pending = d?.pending?.length > 0
  return (
    <>
      <section className="card deals-panel">
        <div className="row between wrapflex">
          <div>
            <h3 style={{ margin: 0 }}>Daily activity</h3>
            <div className="small muted">{d?.demo && 'Demo · '}NSE bulk &amp; block deals · {fmtDate(d?.date || day)}</div>
          </div>
          <div className="row deal-dates">
            <button className="btn" aria-label="Previous session" disabled={i < 0 || i + 1 >= dates.length} onClick={() => selectDay(dates[i + 1])}>‹</button>
            <select aria-label="Trading session" value={day} onChange={(e) => selectDay(e.target.value)}>
              <option value="">Latest session</option>
              {day && !dates.includes(day) && <option value={day}>{fmtDate(day)}</option>}
              {dates.map((date) => <option key={date} value={date}>{fmtDate(date)}</option>)}
            </select>
            <button className="btn" aria-label="Next session" disabled={i <= 0} onClick={() => selectDay(i === 1 ? '' : dates[i - 1])}>›</button>
          </div>
        </div>
        {day && <button className="btn small" onClick={() => selectDay('')}>Back to latest session</button>}
        {!day && !d?.demo && <SessionNote data={d} />}
        {d?.history_incomplete && <div className="small t-warn">The archive did not fully load. Some earlier sessions may be missing.</div>}
        {pending && d.date && <div className="small t-warn" role="status">Waiting for the {d.pending.join(' and ')} report for {fmtDate(d.date)}. Totals may change.</div>}
        {d && (d.rows.length > 0 || !pending) && <div className="grid3" aria-live="polite">
          <div className="tile"><div className="k">{filtered ? 'Matching entries' : 'Deal entries'}</div><div className="v">{num(rows.length)}</div><div className="s">{new Set(rows.map((r) => r.symbol)).size} stocks</div></div>
          {[['Buys', buys, 't-good'], ['Sells', sells, 't-bad']].map(([label, list, color]) => (
            <div className="tile" key={label}><div className="k">{label}</div><div className={'v ' + color}>{num(list.length)}</div><div className="s">{value(list)}</div></div>
          ))}
        </div>}
        <div className="row wrapflex">
          <input type="search" className="grow" placeholder="Search company, symbol or client" aria-label="Search deals" value={query} onChange={(e) => setQuery(e.target.value)} />
          <select aria-label="Deal type" value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="">Bulk &amp; block</option><option value="bulk">Bulk deals</option><option value="block">Block deals</option>
          </select>
          <select aria-label="Stock list" value={univ} onChange={(e) => setUniv(e.target.value)}>
            {UNIVERSES.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
          </select>
        </div>
        <div className="row wrapflex">
          {[['', 'All'], ['BUY', 'Buys'], ['SELL', 'Sells']].map(([k, label]) => <button key={k} className={'tab ' + (side === k ? 'on' : '')} onClick={() => setSide(k)}>{label}</button>)}
          <button className={'tab ' + (fno ? 'on' : '')} onClick={() => setFno(!fno)}>F&amp;O only</button>
          {filtered && <button className="btn small" onClick={reset}>Clear filters</button>}
        </div>
        <div className="small muted">Each row is one client’s buy or sell. An entry in both reports counts once. Values use reported quantities and prices.</div>
      </section>
      {err && <div className="card t-warn" role="status">{err}</div>}
      {!d && !err && <div className="card empty">Loading NSE deals…</div>}
      {d && <div className="card deal-list">
        {rows.length === 0 && <div className="empty">{d.rows.length ? 'No entries match these filters.' : pending ? 'NSE reports are pending or unavailable.' : 'No deals reported for this session.'}</div>}
        {rows.map((r, index) => (
          <button key={r.date + '-' + index} className="ins-row" onClick={() => go(`stock/${r.symbol}/money`)}>
            <Logo sym={r.symbol} name={r.name} size={30} />
            <div className="grow">
              <b>{r.symbol}</b> {r.fno && <FnoBadge />} <span className="small muted">{r.name}</span>
              <div className="small"><SideTag s={r.side} /> {r.client || 'Client unavailable'}</div>
              <div className="small muted">{fmtDate(r.date)} · {r.also_bulk ? 'Block + bulk' : r.kind === 'bulk' ? 'Bulk' : 'Block'} · {num(r.qty)} shares @ ₹{num(r.price, 2)}</div>
            </div>
            <div className={'ins-val ' + (r.side === 'BUY' ? 't-good' : 't-bad')}>₹{num(r.value, 2)} Cr</div>
          </button>
        ))}
      </div>}
    </>
  )
}

function Insiders({ mk }) {
  const [onlyMarket, setOnlyMarket] = useState(true), [onlyProm, setOnlyProm] = useState(false), [side, setSide] = useState('')
  const syms = watchlist.all().map((w) => w.symbol).join(',')
  const url = mk === 'US' ? `/api/flows/insiders?market=US&symbols=${encodeURIComponent(syms)}` : '/api/flows/insiders?market=IN&days=30'
  const [d, err] = useFeed(url, (r) => r?.waiting || r?.saved ? 20000 : 300000)
  const [fno] = useFno()
  const [univ] = useUniv()
  const rows = useMemo(() => (d?.rows || []).filter((r) => (!onlyMarket || r.market || r.side === 'PLEDGE') && (!onlyProm || r.promoter) && (!side || r.side === side) && (mk === 'US' || ((!fno || r.fno) && inUniv(r, univ)))), [d, onlyMarket, onlyProm, side, fno, univ])
  const byCo = useMemo(() => {
    const g = {}
    rows.filter((r) => r.side === 'BUY' && r.market).forEach((r) => { const k = r.symbol; g[k] = g[k] || { symbol: k, name: r.name, value: 0, people: new Set() }; g[k].value += r.value || 0; g[k].people.add(r.person) })
    return Object.values(g).filter((x) => x.people.size >= 2).sort((a, b) => b.value - a.value)
  }, [rows])
  return (
    <>
      <div className="card" style={{ paddingBottom: 10 }}>
        <div className="row wrapflex" style={{ gap: 6 }}>
          {[['', 'All'], ['BUY', '🟢 Buys'], ['SELL', '🔴 Sells'], ...(mk === 'IN' ? [['PLEDGE', '🔒 Pledges']] : [])].map(([k, l]) => <button key={k} className={`tab ${side === k ? 'on' : ''}`} onClick={() => setSide(k)}>{l}</button>)}
          <button className={`tab ${onlyMarket ? 'on' : ''}`} onClick={() => setOnlyMarket(!onlyMarket)}>🏪 Open-market only</button>
          {mk === 'IN' && <button className={`tab ${onlyProm ? 'on' : ''}`} onClick={() => setOnlyProm(!onlyProm)}>👑 Promoters only</button>}
        </div>
        <div className="small muted" style={{ marginTop: 6 }}>
          {mk === 'US' ? 'Form 4 filings for your watchlist and your 15 highest-scored US stocks (last 6 months). Insiders sell for many reasons; they usually buy for one.'
            : `NSE insider disclosures · ${d ? fmtDate(d.from) + ' – ' + fmtDate(d.to) : 'last 30 days'}`}
          <SessionNote data={d} />
        </div>
        {d?.waiting > 0 && <div className="small t-warn" style={{ marginTop: 6 }}>⏳ {d.waiting} filings are still being read from NSE in the background. They fill in here by themselves.</div>}
      </div>
      {byCo.length > 0 && (
        <div className="card">
          <h3>✅ Cluster buying (2+ insiders)</h3>
          {byCo.map((c) => <span key={c.symbol} className="chip chip-logo" style={{ cursor: 'pointer' }} onClick={() => go(`stock/${c.symbol}/money`)}><Logo sym={c.symbol} name={c.name} size={18} />{c.name} · {c.people.size} insiders · {mk === 'US' ? usd(c.value) : cr(c.value)}</span>)}
        </div>
      )}
      {err && <div className="card t-bad">⚠️ {err}</div>}
      {!d && !err && <div className="card empty">Loading insider trades{mk === 'US' ? ' (first time can take a minute)' : ''}…</div>}
      {d && <div className="card" style={{ padding: 0 }}><InsiderTable rows={rows} us={mk === 'US'} showCo /></div>}
    </>
  )
}

function Surveillance() {
  const [d, err] = useFeed('/api/flows/surveillance')
  const [fno] = useFno()
  const [univ] = useUniv()
  const rows = (d?.rows || []).filter((r) => inUniv(r, univ) && (!fno || r.fno))
  return (
    <>
      <div className="card" style={{ paddingBottom: 10 }}>
        <div className="small muted">Stocks under NSE surveillance: GSM / ASM / ESM stages, insolvency, defaults, high pledge, loss-making, BZ series… Being on this list is a reason for extra care, not automatically a sell.{d?.date ? ` File of ${fmtDate(d.date)}.` : ''}</div>
        <SessionNote data={d} />
      </div>
      {err && <div className="card t-bad">⚠️ {err}</div>}
      {!d && !err && <div className="card empty">Loading surveillance flags…</div>}
      {d && (
        <div className="card" style={{ padding: 0 }}>
          {rows.length === 0 && <div className="empty">{univ === 'ALL' ? 'No stocks flagged.' : 'No stocks flagged in this list. Pick "All NSE" to see every flagged company.'}</div>}
          {rows.slice(0, 300).map((r) => (
            <div key={r.symbol} className="ins-row" onClick={() => go(`stock/${r.symbol}`)}>
              <Logo sym={r.symbol} name={r.name} size={28} />
              <div className="grow" style={{ minWidth: 0 }}>
                <div className="ellip"><b>{r.name}</b> <span className="small muted">{r.symbol}</span>{r.fno && <FnoBadge />}</div>
                <div className="surv-tags">{r.flags.map((f) => <span key={f.measure} className={`tagc ${f.severity === 'high' ? 'bad' : 'warnc'}`}>{f.label}</span>)}</div>
              </div>
            </div>
          ))}
        </div>
      )}
    </>
  )
}

export default function SmartMoney({ tab }) {
  const mk = getMarket()
  const US_TABS = [['flow', '💰 Money flow'], ['insiders', '👔 Insider trades']]
  const t = mk === 'US' ? (tab === 'insiders' ? 'insiders' : 'flow') : (tab || 'flow')
  const tabs = mk === 'US' ? US_TABS : IN_TABS
  return (
    <div className="movers">
      <div className="card">
        <div className="row between" style={{ gap: 8 }}>
          <h3 style={{ margin: 0 }}>{mk === 'US' ? '🇺🇸' : '🇮🇳'} Smart Money</h3>
          <button className="btn small" onClick={() => go('fiidii')}>🏦 {mk === 'US' ? 'Big money in futures' : 'FII / DII'}</button>
        </div>
        <div className="small muted">{mk === 'US' ? 'Where money is flowing, and what company insiders are doing with their own shares (Form 4).' : 'Money flow estimates direction from delivery and price changes. It cannot identify who bought or sold.'}</div>
        <div className="list-chips" style={{ marginTop: 10 }}>{tabs.map(([k, l]) => <button key={k} className={`tab ${t === k ? 'on' : ''}`} onClick={() => go(`money/${k}`)}>{l}</button>)}</div>
        {mk === 'IN' && t !== 'flow' && t !== 'deals' && <div className="row wrapflex" style={{ gap: 8, marginTop: 10 }}><UniverseChips /><FnoToggle /></div>}
      </div>
      {t === 'flow' && <MoneyFlow />}
      <div className="flow-main">
        {t === 'delivery' && <Delivery />}
        {t === 'deals' && <Deals />}
        {t === 'insiders' && <Insiders mk={mk} />}
        {t === 'surv' && <Surveillance />}
      </div>
    </div>
  )
}
