import { useRefresh } from '../refresh'
import { useEffect, useState } from 'react'
import { Logo, SearchBox, ScoreRing } from '../components/ui'
import { api, flag, getMarket, go, isDesktop, pct, recent, ticker, watchlist, signed, num, ok } from '../util'

// 'Today' strip: the day's key facts from data the app already keeps; refreshes itself (every minute in market hours).
const istNow = () => new Date(new Date().toLocaleString('en-US', { timeZone: 'Asia/Kolkata' }))
const inOpen = (d, a, b) => { const m = d.getHours() * 60 + d.getMinutes(); return d.getDay() > 0 && d.getDay() < 6 && m >= a && m <= b }
// NSE 09:15–15:30 IST, closing auction to 15:40 from 7 Dec 2026 · NYSE/Nasdaq 09:30–16:00 New York time (DST handled by the browser's own time-zone data)
const nseEnd = () => { const d = istNow(); const day = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; return day >= '2026-12-07' ? 940 : 930 }
const marketOpen = (mk = 'IN') => (mk === 'US' ? inOpen(new Date(new Date().toLocaleString('en-US', { timeZone: 'America/New_York' })), 570, 960) : inOpen(istNow(), 555, nseEnd()))
const usd = (v) => (ok(v) ? (v >= 1000 ? `$${num(v / 1000, 1)} B` : `$${num(v, 0)} M`) : null)
const TIME = { BMO: 'before open', AMC: 'after close' }
const crore = (v) => (ok(v) ? `${v < 0 ? '−' : '+'}₹${num(Math.abs(v))} Cr` : '—')
const tone = (v) => (!ok(v) ? 'var(--muted)' : v > 0 ? 'var(--good)' : v < 0 ? 'var(--bad)' : 'var(--muted)')

function TodayTile({ icon, tint, k, children, onClick, cls = '' }) {
  return (
    <div className={`today-tile ${onClick ? 'link' : ''} ${cls}`} onClick={onClick}>
      <div className="hd"><span className={`ic ${tint}`}>{icon}</span><span className="k">{k}</span></div>
      {children}
    </div>
  )
}
const Big = ({ children, c }) => <div className="big" style={c ? { color: c } : null}>{children}</div>
const Sub = ({ children, c }) => <div className="sub" style={c ? { color: c } : null}>{children}</div>
const dayLabel = (iso) => new Date(iso + 'T12:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })

function TodayStrip({ mk, d, moves, at }) {
  if (!d) return null
  const up = (moves || []).slice().sort((a, b) => b.ret['1D'] - a.ret['1D'])
  const pm = d.premarket, fd = d.fiidii, ip = d.ipo, rs = d.results, sec = d.sectors
  const open = marketOpen(mk)
  const ur = mk === 'US' ? d.results : null, ui = mk === 'US' ? d.ipo : null, bm = mk === 'US' ? d.bigmoney : null
  const callC = pm?.call === 'up' ? 'var(--good)' : pm?.call === 'down' ? 'var(--bad)' : 'var(--muted)'
  const fmax = fd ? Math.max(1, Math.abs(fd.fii || 0), Math.abs(fd.dii || 0)) : 1
  const Flow = ({ k, v }) => (
    <div className="flow">
      <div className="row between"><span>{k}</span><b style={{ color: tone(v) }}>{crore(v)}</b></div>
      <div className="fbar"><i style={{ width: `${(Math.abs(v || 0) / fmax) * 100}%`, background: tone(v) }} /></div>
    </div>
  )
  return (
    <div className="today">
      <div className="today-head">
        <div><b>Today</b> <span className="muted">· {new Date().toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' })}</span></div>
        <span className="small muted"><i className={`dot ${open ? 'on' : ''}`} />{mk === 'US' ? '🇺🇸 ' : ''}{open ? 'Market open · updates every minute' : 'Market closed · updates every 10 minutes'}{at ? ` · ${at.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}` : ''}</span>
      </div>
      <div className={`today-grid ${mk === 'US' ? 'us' : ''}`}>
        {mk !== 'US' && (
          <TodayTile icon="🌅" tint={pm?.call === 'down' ? 'red' : pm?.call === 'up' ? 'green' : 'grey'} k="NIFTY opening call" onClick={() => go('premarket')} cls={`hero ${pm?.call || ''}`}>
            {pm ? (
              <>
                <Big c={callC}>
                  {pm.is_latest ? <span className="small muted" style={{ fontWeight: 500, display: 'block', fontSize: 12 }}>Last call ({dayLabel(pm.day)})</span> : null}
                  {pm.call === 'up' ? '▲ ' : pm.call === 'down' ? '▼ ' : ''}{pm.label}
                  {pm.outcome === 'hit' && <span className="t-good" style={{ fontSize: 14, marginLeft: 6 }}>✓ Hit</span>}
                </Big>
                <Sub>
                  {pm.is_latest
                    ? `Next call 08:20 IST${ok(pm.accuracy) ? ` · ${num(pm.accuracy, 0)}% accuracy` : ''}`
                    : `Made ${String(pm.built || '').slice(-5)} · see its track record`}
                </Sub>
              </>
            ) : <><Big c="var(--muted)">No call yet</Big><Sub>It is made between 08:20 and 09:15 IST</Sub></>}
          </TodayTile>
        )}
        {mk !== 'US' && fd && (
          <TodayTile icon="🏦" tint="blue" k={`FII / DII · ${dayLabel(fd.date)}`} onClick={() => go('fiidii')}>
            <Flow k="FII" v={fd.fii} /><Flow k="DII" v={fd.dii} />
          </TodayTile>
        )}
        {mk !== 'US' && ip && (
          <TodayTile icon="🚀" tint="amber" k="IPOs open" onClick={() => go('ipo')}>
            <Big>{ip.open} <small>· {ip.open_main} mainboard</small></Big>
            {ip.closing_today.length > 0 ? <Sub c="var(--warn)">Closing today: {ip.closing_today.map((x) => `${x.symbol}${ok(x.times) ? ` ${num(x.times, 2)}x` : ''}`).join(', ')}</Sub>
              : ip.opening_next[0] ? <Sub>Next: {ip.opening_next[0].symbol} opens {dayLabel(ip.opening_next[0].start)}</Sub> : <Sub>None closing today</Sub>}
          </TodayTile>
        )}
        {mk !== 'US' && rs && (
          <TodayTile icon="📊" tint="violet" k="Results today" onClick={() => go('calendar')}>
            <Big>{rs.count}</Big>
            {rs.mine.length > 0 ? <Sub c="var(--accent)">★ Yours: {rs.mine.join(', ')}</Sub>
              : <Sub>{rs.top.length ? rs.top.slice(0, 3).map((x) => x.symbol).join(', ') : 'No board meetings for results today'}</Sub>}
          </TodayTile>
        )}
        {ur && (
          <TodayTile icon="📊" tint="violet" k={`US earnings · ${dayLabel(ur.day)}`} onClick={() => go('calendar')}>
            <Big>{ur.sp500} <small>S&P 500 · {ur.count} in all</small></Big>
            {ur.mine.length > 0 ? <Sub c="var(--accent)">★ Yours: {ur.mine.map((x) => x.replace('US:', '')).join(', ')}</Sub>
              : <Sub>{ur.top.length ? ur.top.slice(0, 3).map((x) => `${x.symbol.replace('US:', '')}${TIME[x.timing] ? ` (${TIME[x.timing]})` : ''}`).join(', ') : 'No companies report today'}</Sub>}
          </TodayTile>
        )}
        {ui && (
          <TodayTile icon="🚀" tint="amber" k="US IPOs" onClick={() => go('ipo')}>
            <Big>{ui.this_week} <small>expected to price this week</small></Big>
            {ui.next[0] ? <Sub>Next: {ui.next[0].symbol || ui.next[0].company} · {dayLabel(ui.next[0].expected)}{usd(ui.next[0].value_m) ? ` · ${usd(ui.next[0].value_m)}` : ''}</Sub>
              : ui.last[0] ? <Sub>Last priced: {ui.last[0].symbol || ui.last[0].company} · {dayLabel(ui.last[0].priced)}{ok(ui.last[0].price) ? ` at $${num(ui.last[0].price, 2)}` : ''}</Sub> : <Sub>None on the calendar</Sub>}
          </TodayTile>
        )}
        {bm && (
          <TodayTile icon="🏦" tint="blue" k={`Big money · S&P 500 futures · ${dayLabel(bm.date)}`} onClick={() => go('fiidii')}>
            {[['Asset managers', bm.asset_mgr], ['Hedge funds', bm.lev_funds]].map(([k, g]) => (
              <div key={k} className="row between mv"><span>{k}</span><b style={{ color: tone(g.net_pct) }}>{signed(g.net_pct, 1, '%')}{ok(g.change) ? <small className="muted"> ({signed(g.change, 1, '')} wk)</small> : null}</b></div>
            ))}
            <Sub>Net long as % of open interest (weekly)</Sub>
          </TodayTile>
        )}
        {up.length > 0 && (
          <TodayTile icon="⭐" tint="amber" k="Your watchlist" onClick={() => go('watch')}>
            {[up[0], up.length > 1 ? up[up.length - 1] : null].filter(Boolean).map((r) => (
              <div key={r.symbol} className="row between mv"><span>{ticker(r.symbol)}</span><b style={{ color: tone(r.ret['1D']) }}>{signed(r.ret['1D'], 1, '%')}</b></div>
            ))}
            <Sub>{up.filter((r) => r.ret['1D'] > 0).length} up · {up.filter((r) => r.ret['1D'] < 0).length} down</Sub>
          </TodayTile>
        )}
        {d.breadth && (
          <TodayTile icon="📈" tint={d.breadth.advances >= d.breadth.declines ? 'green' : 'red'} k="Market breadth" onClick={() => go('movers')}>
            <Big><span style={{ color: 'var(--good)' }}>{d.breadth.advances}</span><small> up · </small><span style={{ color: 'var(--bad)' }}>{d.breadth.declines}</span><small> down</small></Big>
            <div className="fbar" style={{ background: 'rgba(239,68,68,.45)' }}><i style={{ width: `${(d.breadth.advances / Math.max(1, d.breadth.advances + d.breadth.declines)) * 100}%`, background: 'var(--good)' }} /></div>
            <Sub>{d.breadth.above200}% above 200-day average · {d.breadth.new_highs} new 52-week highs</Sub>
          </TodayTile>
        )}
        <TodayTile icon="🧭" tint="blue" k="Sector pulse" onClick={() => go('heatmap')}>
          {sec ? (
            <>
              <div className="row between mv"><span className="ellip">{sec.best.sector}</span><b style={{ color: tone(sec.best.ret) }}>{signed(sec.best.ret, 1, '%')}</b></div>
              <div className="row between mv"><span className="ellip">{sec.worst.sector}</span><b style={{ color: tone(sec.worst.ret) }}>{signed(sec.worst.ret, 1, '%')}</b></div>
              <Sub>Top &amp; lagging sectors across {sec.count} groups</Sub>
            </>
          ) : <Sub>Sector figures are not available yet</Sub>}
        </TodayTile>
      </div>
    </div>
  )
}

export default function Home() {
  const [top, setTop] = useState([])
  const [todayData, setTodayData] = useState(null)
  const [moves, setMoves] = useState(null)
  const [at, setAt] = useState(null)
  const mk = getMarket()
  const desk = isDesktop()
  const loadTop = () => api(`/api/rankings?sort=overall&market=${mk}`).then((d) => setTop((d.rows || []).slice(0, 5))).catch(() => {})
  useEffect(() => { loadTop() }, [mk])
  useRefresh(loadTop)
  useEffect(() => {
    const syms = watchlist.all().map((w) => w.symbol).filter((s) => (mk === 'US' ? s.startsWith('US:') : !s.startsWith('US:')))
    const load = () => {
      api(`/api/today?market=${mk}&symbols=${encodeURIComponent(syms.join(','))}`).then((x) => { setTodayData(x); setAt(new Date()) }).catch(() => {})
      if (syms.length) api(`/api/watch/quotes?symbols=${encodeURIComponent(syms.slice(0, 40).join(','))}`).then((x) => setMoves(x.rows.filter((r) => ok(r.ret?.['1D'])))).catch(() => {})
    }
    load()
    const t = setInterval(load, marketOpen(mk) ? 60000 : 600000)
    return () => clearInterval(t)
  }, [mk])

  const inMk = (r) => (mk === 'US') === r.symbol.startsWith('US:')
  const rec = recent.all().filter(inMk), watch = watchlist.all().filter(inMk)
  const flips = todayData?.flips || []
  return (
    <>
    <TodayStrip mk={mk} d={todayData} moves={moves} at={at} />
    <div className="home-grid">
      <div>
      <div style={{ padding: '18px 2px 6px' }}>
        <h1 style={{ margin: '0 0 6px', fontSize: 24 }}>{mk === 'US' ? '🇺🇸 Research any US stock' : '🇮🇳 Research any Indian stock'}</h1>
        <div className="muted" style={{ marginBottom: desk ? 6 : 14 }}>
          {mk === 'US'
            ? 'NYSE & Nasdaq companies: 10+ years of financials, forensics, valuation, chart outlook and a 3 / 5 / 10-year view.'
            : 'NSE & BSE companies: 10+ years of financials, forensics, valuation, chart outlook and a 3 / 5 / 10-year view.'}
        </div>
        {!desk && <SearchBox autoFocus />}
      </div>

      {mk !== 'US' && (
        <div className="card guide-cta" onClick={() => go('premarket')}>
          <span style={{ fontSize: 30 }}>🌅</span>
          <div className="grow"><b>Pre-market: how is NIFTY likely to open?</b>
            <div className="small muted">Overnight US, Asia, crude, gold, Bitcoin, rupee and FII flows, the opening call and its real track record.</div></div>
          <span className="btn small primary">Open →</span>
        </div>
      )}

      <div className="card guide-cta" onClick={() => go('guide')}>
        <span style={{ fontSize: 30 }}>📘</span>
        <div className="grow"><b>New to stocks? Learn to read a company in 10 minutes</b>
          <div className="small muted">11 steps, a 10-question checklist and a glossary. Open a sample report as you go.</div></div>
        <span className="btn small primary">Start →</span>
      </div>

      {rec.length > 0 && (
        <div className="card" style={{ marginTop: 14 }}>
          <h3>Recent</h3>
          {rec.map((r) => <span key={r.symbol} className="chip chip-logo" style={{ cursor: 'pointer' }} onClick={() => go(`stock/${r.symbol}`)}><Logo sym={r.symbol} name={r.name} size={18} />{flag(r.symbol)} {ticker(r.symbol)}</span>)}
        </div>
      )}
      {watch.length > 0 && (
        <div className="card">
          <h3>Watchlist</h3>
          {watch.map((r) => <span key={r.symbol} className="chip chip-logo" style={{ cursor: 'pointer' }} onClick={() => go(`stock/${r.symbol}`)}><Logo sym={r.symbol} name={r.name} size={18} /><span style={{ color: '#f59e0b' }}>★</span> {flag(r.symbol)} {ticker(r.symbol)}</span>)}
        </div>
      )}
      {flips.length > 0 && (
        <div className="card">
          <div className="row between" style={{ marginBottom: 8 }}>
            <h3 style={{ margin: 0 }}>🚦 Entry flips today</h3>
            <span className="small muted">{flips.length} recent</span>
          </div>
          {flips.slice(0, 4).map((f) => (
            <div key={f.symbol} className="row between small" style={{ padding: '5px 0', cursor: 'pointer' }} onClick={() => go(`stock/${f.symbol}`)}>
              <span><b>{ticker(f.symbol)}</b> <span className="muted">{f.name}</span></span>
              <span className={`badge sm ${f.to === 'ENTER' ? 't-good bg-good' : 't-warn bg-warn'}`}>{f.from} → {f.to}</span>
            </div>
          ))}
        </div>
      )}

      </div>
      <div className="home-right">
      <div className="card" style={{ marginTop: rec.length ? 0 : 14, padding: 0 }}>
        <div className="row between" style={{ padding: '14px 14px 4px' }}>
          <h3 style={{ margin: 0 }}>Top picks by score</h3>
          <button className="btn small" onClick={() => go('rankings')}>See all</button>
        </div>
        {top.length === 0 ? (
          <div className="muted small" style={{ padding: '6px 14px 14px' }}>
            Rankings are not available yet. You can still search for a company.
          </div>
        ) : top.map((r, i) => (
          <div key={r.symbol} className="rank-item" onClick={() => go(`stock/${r.symbol}`)}>
            <div className="rank-num">{i + 1}</div>
            <div className="ring-sm"><ScoreRing value={r.overall} size={44} /></div>
            <div className="grow">
              <div className="ellip"><Logo sym={r.symbol} name={r.name} size={20} /><b>{r.name}</b></div>
              <div className="small muted ellip">{r.sector} · base 5y {pct(r.base_5y)}/yr</div>
              <span className={`badge sm t-${r.tone} bg-${r.tone}`} style={{ marginTop: 4 }}>{r.verdict}</span>
            </div>
          </div>
        ))}
      </div>

      <div className="card">
        <h3>How it works</h3>
        <ul className="list">
          <li><span className="ic" style={{ color: 'var(--accent)' }}>1</span>Pulls the company's public financials: 10–12 years of P&amp;L, balance sheet, cash flow, quarterly results, shareholding and peers.</li>
          <li><span className="ic" style={{ color: 'var(--accent)' }}>2</span>Scores growth, quality, balance-sheet strength, cash generation, ownership and valuation (0–100), and flags risks.</li>
          <li><span className="ic" style={{ color: 'var(--accent)' }}>3</span>Projects earnings and price for 3, 5 and 10 years under bear / base / bull assumptions you can see.</li>
        </ul>
        <p className="disclaimer">Model output from past numbers. It's a research aid, not investment advice — read the red flags and the company's own reports before investing.</p>
      </div>
      </div>
    </div>
    </>
  )
}
