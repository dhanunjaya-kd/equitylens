import { useEffect, useRef, useState } from 'react'
import { FnoBadge, FnoToggle, Logo, ScoreRing, UniverseChips, useFno, useUniv } from '../components/ui'
import { ExplainList } from './AI'
import SecIdentity from '../components/SecIdentity'
import { UNIVERSES, ago, api, cr, getMarket, go, inUniv, isDesktop, num, pct, scoreColor, signed, ticker } from '../util'

const SORTS = [
  ['overall', 'Overall score'], ['business', 'Business quality'], ['valuation', 'Cheapest (valuation)'],
  ['base_3y', 'Base return 3y'], ['base_5y', 'Base return 5y'], ['base_10y', 'Base return 10y'],
  ['profit_cagr_5', 'Profit growth 5y'], ['roce', 'ROCE / ROE'], ['market_cap', 'Market cap'],
]
const VERDICTS = ['High quality, fairly priced', 'High quality, but expensive', 'High quality, price data missing', 'Average — keep on watch', 'Good numbers, serious red flags', 'Weak — avoid for now', 'Loss-making — speculative', 'Not enough data']

// measured pace of the running scan (never a guess): companies per minute and time left
const pace = (s) => {
  if (!s?.started_at || !s.done) return ''
  const el = Date.now() / 1000 - s.started_at
  const left = (el / s.done) * (s.total - s.done)
  const t = left > 3600 ? `${Math.floor(left / 3600)} h ${Math.round((left % 3600) / 60)} min` : `${Math.max(1, Math.round(left / 60))} min`
  return `${(s.done / (el / 60)).toFixed(1)} companies a minute so far · about ${t} left at this pace · `
}

const dur = (sec) => (sec >= 3600 ? `${Math.floor(sec / 3600)} h ${Math.round((sec % 3600) / 60)} min` : sec >= 60 ? `${Math.round(sec / 60)} min` : `${sec} s`)

// what this scan reads again and what it only scores again (from the scan's own plan, never estimated)
function PlanLine({ s }) {
  const p = s?.plan
  if (!p) return null
  const parts = []
  if (p.new) parts.push(`${p.new.toLocaleString()} new`)
  if (p.filed) parts.push(`${p.filed.toLocaleString()} with new results${p.checked ? ` (${p.checked})` : ''}`)
  if (p.roll) parts.push(`${p.roll.toLocaleString()} oldest`)
  return <div className="small muted" style={{ marginTop: 4 }}>
    Reading financials for {p.read.toLocaleString()} {p.read === 1 ? 'company' : 'companies'}{parts.length ? ` (${parts.join(', ')})` : ''}; the other {Math.max(0, s.total - p.read).toLocaleString()} are scored again from saved financials and the latest close.
    {p.unknown ? ' The new-results list could not be read this time, so only age decides what is read again.' : ''}
    {s.fetched || s.repriced ? ` Done: ${(s.fetched || 0).toLocaleString()} read · ${(s.repriced || 0).toLocaleString()} scored again.` : ''}
  </div>
}

function Reasons({ reasons }) {
  const list = Object.entries(reasons || {}).sort((a, b) => b[1] - a[1]).slice(0, 3)
  if (!list.length) return null
  return <div className="small" style={{ marginTop: 6, color: 'var(--warn)' }}>Why some failed: {list.map(([w, n]) => `${w} (${n})`).join(' · ')}</div>
}

export default function Rankings() {
  const [sort, setSort] = useState('overall')
  const [verdict, setVerdict] = useState('')
  const [q, setQ] = useState('')
  const [minCap, setMinCap] = useState(0)
  const [d, setD] = useState(null)
  const [scan, setScan] = useState(null)
  const poll = useRef()

  const mk = getMarket()
  const caps = mk === 'US' ? [[0, 'Any size'], [2000, 'Above $2 B'], [10000, 'Above $10 B'], [50000, 'Above $50 B'], [200000, 'Above $200 B']]
    : [[0, 'Any size'], [1000, 'Above ₹1,000 Cr'], [5000, 'Above ₹5,000 Cr'], [20000, 'Above ₹20,000 Cr'], [100000, 'Above ₹1 L Cr']]
  const load = () => {
    const p = new URLSearchParams({ sort, market: mk })
    if (verdict) p.set('verdict', verdict)
    if (q) p.set('q', q)
    if (minCap) p.set('min_mcap', minCap)
    api(`/api/rankings?${p}`).then((r) => { setD(r); setScan(r.scan) }).catch(() => setD({ rows: [] }))
  }
  useEffect(load, [sort, verdict, q, minCap])
  useEffect(() => {
    clearInterval(poll.current)
    if (scan?.running) poll.current = setInterval(async () => {
      const s = await api(`/api/scan/status?market=${mk}`).catch(() => null)
      if (s) { setScan(s); if (!s.running || s.done % 10 === 0) load() }
    }, 4000)
    return () => clearInterval(poll.current)
  }, [scan?.running])

  const [scanList, setScanList] = useState('N500')
  const start = async (limit, which, cap) => setScan(await api(`/api/scan/start?market=${mk}${limit ? `&limit=${limit}` : ''}${which ? `&universe=${which}` : ''}${cap ? `&min_cap=${cap}` : ''}`, { method: 'POST' }))
  // 🇺🇸 scan lists: S&P 500 · Nasdaq-100 · every listed stock above a market-cap floor (counts from Nasdaq's list)
  const [usList, setUsList] = useState('ALL:300')
  const [usInfo, setUsInfo] = useState(null)
  useEffect(() => { if (mk === 'US') api('/api/us/universe').then(setUsInfo).catch(() => {}) }, [mk])
  const usOpts = [['SP500', null, 'S&P 500 (~500)'], ['NDX', null, `Nasdaq-100 (${usInfo?.ndx || '~100'})`],
    ...[[10000, '$10 B'], [2000, '$2 B'], [300, '$300 M'], [50, '$50 M']].map(([c, l]) => [`ALL:${c}`, c, `All US above ${l}${usInfo?.above?.[c] !== undefined ? ` (${usInfo.above[c].toLocaleString()})` : ''}`])]
  const usMins = () => ''     // no guessed duration: the running scan shows its measured time left
  const stop = async () => setScan(await api('/api/scan/stop', { method: 'POST' }))
  const [fno] = useFno()
  const [univ] = useUniv()
  const [secOk, setSecOk] = useState(null)
  useEffect(() => { if (mk === 'US') api('/api/settings/sec').then((r) => setSecOk(r.set)).catch(() => setSecOk(null)) }, [mk])
  const last = scan?.last
  const secText = [last?.stopped, ...(last?.errors || []), ...Object.keys(scan?.reasons || {})].join(' ')
  const needsSec = secOk === false && (/SEC/.test(secText) || !d?.rows?.length)
  const rows = (d?.rows || []).filter((r) => (!fno || r.fno) && (mk === 'US' || inUniv(r, univ)))

  return (
    <>
      <div className="card">
        <div className="row between wrapflex">
          <div>
            <h3 style={{ margin: 0 }}>{mk === 'US' ? '🇺🇸' : '🇮🇳'} Top Picks</h3>
            <div className="small muted">Every scanned company, ranked by the same rules.</div>
          </div>
          {scan?.running
            ? <button className="btn small" onClick={stop}>Stop scan</button>
            : mk === 'US'
              ? <div className="row wrapflex" style={{ gap: 6 }}>
                  <select value={usList} onChange={(e) => setUsList(e.target.value)} style={{ width: 'auto' }}>
                    {usOpts.map(([k, , l]) => <option key={k} value={k}>Scan {l}{usMins(k) ? ` · ${usMins(k)}` : ''}</option>)}
                  </select>
                  <button className="btn primary small" onClick={() => { const o = usOpts.find((x) => x[0] === usList); start(null, usList.split(':')[0], o[1]) }}>Start scan</button>
                </div>
              : <div className="row wrapflex" style={{ gap: 6 }}>
                  <select value={scanList} onChange={(e) => setScanList(e.target.value)} style={{ width: 'auto' }}>
                    {UNIVERSES.map(([k, l]) => <option key={k} value={k}>Scan {l}</option>)}
                  </select>
                  <button className="btn primary small" onClick={() => start(null, scanList)}>Start scan</button>
                </div>}
        </div>
        {scan?.running && scan.market && scan.market !== mk && <div className="small t-warn" style={{ marginTop: 8 }}>A {scan.market === 'US' ? 'US' : 'Indian'} scan is running. Switch market to watch it.</div>}
        {scan?.running && scan.market === mk && (
          <>
            <div className="small" style={{ marginTop: 10 }}>Scanning {scan.current || '…'} — {scan.done}/{scan.total}{scan.failed ? ` · ${scan.failed} failed` : ''}</div>
            <div className="progress"><div style={{ width: `${scan.total ? (scan.done / scan.total) * 100 : 0}%` }} /></div>
            <div className="small muted" style={{ marginTop: 6 }}>{scan.source ? `${scan.source} · ` : ''}{pace(scan)}Companies are read from the filings only when something changed; you can keep using the app.</div>
            <PlanLine s={scan} />
            <Reasons reasons={scan.reasons} />
          </>
        )}
        {!scan?.running && last && (
          <div className="small" style={{ marginTop: 8 }}>
            <span className="muted">Last scan finished {ago(last.finished_at)} · {Math.max(0, (last.done || 0) - (last.failed || 0))} of {last.total} companies scanned{last.failed ? ` · ${last.failed} failed` : ''}{last.seconds ? ` · took ${dur(last.seconds)}` : ''}</span><span className="src-note muted"> · {last.source}</span>
            {(last.fetched > 0 || last.repriced > 0) && <div className="muted" style={{ marginTop: 2 }}>{num(last.fetched, 0)} read again from the filings · {num(last.repriced, 0)} scored again from saved financials and the latest close</div>}
            {last.stopped && <div style={{ color: last.stopped === 'Stopped by you.' ? 'var(--muted)' : 'var(--bad)', marginTop: 4 }}>{last.stopped}</div>}
            {!last.stopped && last.failed > 0 && last.errors?.length > 0 && <div className="muted" style={{ marginTop: 4 }}>Latest failures: {last.errors.slice(-3).join(' · ')}</div>}
          </div>
        )}
        {mk === 'US' && needsSec && <div className="card-inset" style={{ marginTop: 10 }}><b className="small">SEC needs your name and email</b><SecIdentity compact onSaved={() => setSecOk(true)} /></div>}
      </div>

      <div className="card">
        <div className="grid2">
          <select value={sort} onChange={(e) => setSort(e.target.value)}>{SORTS.map(([k, l]) => <option key={k} value={k}>Sort: {l}</option>)}</select>
          <select value={minCap} onChange={(e) => setMinCap(+e.target.value)}>
            {caps.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </div>
        <input style={{ width: '100%', marginTop: 10 }} placeholder="Filter by name, symbol or sector" value={q} onChange={(e) => setQ(e.target.value)} />
        {mk === 'IN' && <div className="row wrapflex" style={{ marginTop: 10, gap: 8 }}><UniverseChips /><FnoToggle count={fno ? rows.length : undefined} /></div>}
        <div style={{ marginTop: 10 }}>
          <span className="chip" style={{ cursor: 'pointer', color: !verdict ? 'var(--accent)' : null }} onClick={() => setVerdict('')}>All</span>
          {VERDICTS.map((v) => <span key={v} className="chip" style={{ cursor: 'pointer', color: verdict === v ? 'var(--accent)' : null }} onClick={() => setVerdict(v)}>{v}</span>)}
        </div>
      </div>

      {isDesktop() && rows.length > 0 ? (
        <div className="card" style={{ padding: 0 }}>
          <div className="tbl-wrap" style={{ border: 0 }}>
            <table className="tbl rank-tbl">
              <thead><tr><th>#</th><th>Company</th><th>Score</th><th>Verdict</th><th>Mkt cap</th><th>P/E</th><th>ROCE</th><th>Profit 5y</th><th>Sales 5y</th><th>D/E</th><th>Base 3y</th><th>Base 5y</th><th>Base 10y</th><th>🚩</th></tr></thead>
              <tbody>{rows.map((r, i) => (
                <tr key={r.symbol} className="click" onClick={() => go(`stock/${r.symbol}`)}>
                  <td className="muted">{i + 1}</td>
                  <td style={{ minWidth: 240 }}><div className="row" style={{ gap: 10 }}><Logo sym={r.symbol} name={r.name} size={30} /><div><b>{r.name}</b>{r.fno && <FnoBadge lot={r.lot} />}<div className="small muted">{ticker(r.symbol)} · {r.sector || '—'}</div></div></div></td>
                  <td><b style={{ color: scoreColor(r.overall) }}>{r.overall ?? '—'}</b></td>
                  <td><span className={`badge sm t-${r.tone} bg-${r.tone}`}>{r.verdict}</span></td>
                  <td>{cr(r.market_cap)}</td><td>{num(r.pe, 1)}</td><td>{pct(r.roce)}</td>
                  <td>{pct(r.profit_cagr_5)}</td><td>{pct(r.sales_cagr_5)}</td><td>{num(r.debt_to_equity, 2)}</td>
                  <td>{signed(r.base_3y, 1, '%')}</td><td><b>{signed(r.base_5y, 1, '%')}</b></td><td>{signed(r.base_10y, 1, '%')}</td>
                  <td className={r.high_flags ? 't-bad' : 'muted'}>{r.high_flags || '–'}</td>
                </tr>))}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
      <div className="card" style={{ padding: 0 }}>
        {rows.length === 0 ? (
          <div className="empty">{d ? 'No companies yet. Run a scan above, or open any stock — every stock you research is added here too.' : 'Loading…'}</div>
        ) : rows.map((r, i) => (
          <div key={r.symbol} className="rank-item" onClick={() => go(`stock/${r.symbol}`)}>
            <div className="rank-num">{i + 1}</div>
            <div className="ring-sm"><ScoreRing value={r.overall} size={44} /></div>
            <div className="grow">
              <div className="ellip"><Logo sym={r.symbol} name={r.name} size={20} /><b>{r.name}</b> <span className="small muted">{ticker(r.symbol)}</span>{r.fno && <FnoBadge lot={r.lot} />}</div>
              <div className="small muted ellip">{r.sector || '—'} · {cr(r.market_cap)} · P/E {num(r.pe, 1)}</div>
              <div className="small" style={{ marginTop: 3 }}>
                Base /yr: <b>{pct(r.base_3y)}</b> 3y · <b>{pct(r.base_5y)}</b> 5y · <b>{pct(r.base_10y)}</b> 10y
              </div>
              <div style={{ marginTop: 5 }}>
                <span className={`badge sm t-${r.tone} bg-${r.tone}`}>{r.verdict}</span>
                {r.high_flags > 0 && <span className="small t-bad"> · {r.high_flags} red flag{r.high_flags > 1 ? 's' : ''}</span>}
              </div>
            </div>
          </div>
        ))}
      </div>
      )}
      {rows.length > 0 && <div className="small muted" style={{ marginBottom: 12 }}>{rows.length} companies</div>}
      {rows.length > 0 && <ExplainList symbols={rows.map((r) => r.symbol)} title={`Top Picks sorted by ${sort}`} />}
      <p className="disclaimer">Rankings come from past numbers and stated assumptions. Treat the top of the list as a research shortlist, not a buy list.</p>
    </>
  )
}
