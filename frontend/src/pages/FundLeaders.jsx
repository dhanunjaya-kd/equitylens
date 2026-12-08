import { useEffect, useMemo, useState } from 'react'
import { api, go, num, ok, pct } from '../util'

// Funds & Bonds → Category Leaders. Every Direct-Growth fund in one SEBI category, on the same dates.
const day = (d) => (d ? new Date(`${d}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '—')
// AMFI's file sometimes arrives with a curly apostrophe read as three Latin-1 characters ("Childrenâs"); undo that.
const fixText = (t) => { try { return /[\u00c2-\u00e2][\u0080-\u00bf]/.test(t) ? decodeURIComponent(escape(t)) : t } catch { return t } }
const shortCat = (c) => fixText((c || '').replace(/^.*?-\s*/, ''))
const GROUP_ORDER = ['Equity Scheme', 'Hybrid Scheme', 'Debt Scheme', 'Other Scheme', 'Solution Oriented Scheme']
const tone = (v) => (!ok(v) ? '' : v >= 0 ? 't-good' : 't-bad')
function Why({ children }) {
  return <div className="small" style={{ background: 'var(--card2)', borderRadius: 8, padding: '8px 10px', marginTop: 8 }}><b>How to read it:</b> {children}</div>
}
const COLS = [
  ['rank', 'Rank over 3 yrs', (f) => f.rank?.median_rank],
  ['topq', 'Weeks in top ¼', (f) => f.rank?.top_q],
  ['1Y', '1 yr', (f) => f.periods['1Y']], ['3Y', '3 yrs, a yr', (f) => f.periods['3Y']], ['5Y', '5 yrs, a yr', (f) => f.periods['5Y']],
  ['worst', 'Worst fall, 5 yrs', (f) => f.worst5], ['beat', 'Beat index', (f) => f.beat], ['ter', 'Expense ratio', (f) => f.ter],
]

export default function FundLeaders({ category: initial = '' }) {
  const [cats, setCats] = useState([]), [cat, setCat] = useState(decodeURIComponent(initial || ''))
  const [d, setD] = useState(null), [err, setErr] = useState(''), [sort, setSort] = useState('rank'), [pick, setPick] = useState([])
  useEffect(() => { api('/api/funds/categories').then((r) => setCats(r.categories)).catch((e) => setErr(e.message)) }, [])
  useEffect(() => {
    if (!cat) return
    go(`fundleaders/${encodeURIComponent(cat)}`, { replace: true })
    let alive = true, t = null
    const load = () => api(`/api/funds/leaders?category=${encodeURIComponent(cat)}`).then((r) => {
      if (!alive) return
      setD(r); setErr('')
      if (r.status === 'loading') t = setTimeout(load, 3000)
    }).catch((e) => alive && setErr(e.message))
    setD(null); setPick([]); load()
    return () => { alive = false; clearTimeout(t) }
  }, [cat])
  const groups = useMemo(() => {
    const g = {}
    for (const c of cats) { const k = fixText(c.category.split(' - ')[0]); (g[k] = g[k] || []).push(c) }
    const rank = (k) => { const i = GROUP_ORDER.findIndex((x) => k.startsWith(x)); return i < 0 ? 99 : i }
    return Object.fromEntries(Object.entries(g).sort(([a], [b]) => rank(a) - rank(b) || a.localeCompare(b)).map(([k, list]) => [k, list.sort((a, b) => b.funds - a.funds)]))
  }, [cats])
  const rows = useMemo(() => {
    if (d?.status !== 'ready') return []
    const col = COLS.find(([k]) => k === sort)
    const low = sort === 'ter'
    return [...d.funds].sort((a, b) => {
      const x = col[2](a), y = col[2](b)
      if (!ok(x) && !ok(y)) return 0
      if (!ok(x)) return 1
      if (!ok(y)) return -1
      return low ? x - y : y - x
    })
  }, [d, sort])
  const toggle = (c) => setPick((p) => (p.includes(c) ? p.filter((x) => x !== c) : p.length < 4 ? [...p, c] : p))
  return (
    <div>
      <div className="card">
        <h2 style={{ margin: '0 0 6px' }}>Category Leaders</h2>
        <div className="small muted" style={{ marginBottom: 8 }}>Every Direct-Growth fund in one SEBI category, ranked on the same dates.</div>
        {!cats.length && !err && <div className="small muted">Loading categories…</div>}
        {Object.entries(groups).map(([g, list]) => (
          <div key={g} style={{ marginBottom: 8 }}>
            <div className="small muted" style={{ fontWeight: 700, textTransform: 'uppercase', letterSpacing: '.04em', fontSize: 11, marginBottom: 4 }}>{g.replace(/ Scheme$/, '')}</div>
            <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
              {list.map((c) => <button key={c.category} className={`btn ghost small${c.category === cat ? ' active' : ''}`} onClick={() => setCat(c.category)}>
                {shortCat(c.category)} <span className="muted">{c.funds}</span></button>)}
            </div>
          </div>
        ))}
        {!cat && cats.length > 0 && <div className="small muted">Pick a category above to rank every fund in it.</div>}
      </div>
      {err && <div className="card t-bad">{err}</div>}
      {cat && d?.status === 'loading' && <div className="card small muted">Reading each fund's daily NAVs… {d.total ? `${d.done} of ${d.total}` : ''} The first time takes a minute or two; after that the list is kept for a day.</div>}
      {d?.status === 'unavailable' && <div className="card small muted">Not available: {d.reason}</div>}
      {d?.status === 'ready' && (
        <div className="card">
          <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
            <h3 style={{ margin: 0 }}>{shortCat(d.category)} — {d.funds.length} funds, returns to {day(d.end)}</h3>
            {pick.length >= 2 && <button className="btn" onClick={() => go(`fundcompare/${pick.join(',')}`)}>Compare {pick.length} picked</button>}
          </div>
          {/index|etf|fund of funds|fof/i.test(d.category) && <div className="small t-warn" style={{ marginTop: 4 }}>This category mixes funds on different indices and assets (for example NASDAQ, Nifty 50, gilt or gold), so a high rank here mostly shows which market did best, not which fund is better. Compare index funds only with others on the same index.</div>}
          <div className="tbl-wrap" style={{ marginTop: 6 }}>
            <table className="tbl">
              <thead><tr><th></th><th style={{ textAlign: 'left' }}>Fund</th>
                {COLS.map(([k, label]) => <th key={k} onClick={() => setSort(k)} style={{ cursor: 'pointer', textDecoration: sort === k ? 'underline' : 'none' }}>{label}</th>)}</tr></thead>
              <tbody>{rows.map((f) => (
                <tr key={f.code}>
                  <td><input type="checkbox" checked={pick.includes(f.code)} onChange={() => toggle(f.code)} title="Pick up to 4 to compare" /></td>
                  <td style={{ textAlign: 'left' }}><a href={`#/funds/${f.code}`}>{f.name.split(' - ')[0]}</a><div className="small muted">{f.amc} · NAV from {day(f.since)}</div></td>
                  <td>{f.rank?.short ? <span className="muted small">only {f.rank.weeks} wks</span> : f.rank ? <b>{f.rank.median_rank}</b> : <span className="muted small">under 3 yrs</span>}</td>
                  <td>{f.rank && !f.rank.short ? `${f.rank.top_q}%` : '—'}</td>
                  {['1Y', '3Y', '5Y'].map((k) => <td key={k} className={tone(f.periods[k])}>{ok(f.periods[k]) ? pct(f.periods[k]) : '—'}</td>)}
                  <td>{ok(f.worst5) ? pct(f.worst5) : '—'}</td>
                  <td>{ok(f.beat) ? `${f.beat}%` : '—'}</td>
                  <td>{ok(f.ter) ? `${f.ter}%` : '—'}</td>
                </tr>))}</tbody>
            </table>
          </div>
          {d.failed?.length > 0 && <div className="small t-warn" style={{ marginTop: 6 }}>{d.failed.length} fund{d.failed.length > 1 ? 's' : ''} could not be read this time and {d.failed.length > 1 ? 'are' : 'is'} left out.</div>}
          <Why>
            <b>Rank over 3 yrs</b>: every week of the last three years, each fund's 3-year return is ranked against the others that week; 100 = best in the category, 0 = worst, and the number shown is the fund's typical (median) rank. <b>Weeks in top ¼</b>: how often it was in the best quarter. These are steadier than one 3-year return, which depends on the day it is measured. Funds under about three years old can't be ranked yet, and a fund needs at least 52 of these weekly ranks before it is ranked (“only N wks” marks the ones still short of that).
            {d.bench ? <> <b>Beat index</b>: share of rolling 3-year stretches in the fund's history that it beat the {d.bench}.</> : ' No NSE index is matched to this category, so "beat index" is empty.'}
            {' '}Click a column to sort. Tick up to four funds to compare them side by side.
          </Why>
          <div className="small muted src-note" style={{ marginTop: 4 }}>AMFI NAVs (mfapi.in), NSE Total Return Indices, AMFI expense ratios · built {d.built}</div>
        </div>
      )}
      <p className="disclaimer">Past returns do not guarantee future returns. Research aid, not investment advice.</p>
    </div>
  )
}
