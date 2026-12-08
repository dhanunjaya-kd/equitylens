import { useEffect, useRef, useState } from 'react'
import { api, go, num } from '../util'

// Order flow (footprint) from the user's own broker feed. Every number comes from what EquityLens recorded from
// Fyers / Upstox while connected; the buy / sell split is the quote rule, which the panel states.
const TFS = [1, 3, 5, 15, 30]
const RATIOS = [2, 3, 4]
const post = (u, b) => api(u, { method: 'POST', ...(b ? { body: JSON.stringify(b), headers: { 'Content-Type': 'application/json' } } : {}) })
const kfmt = (v) => (Math.abs(v) >= 1e5 ? `${num(v / 1e5, 1)}L` : Math.abs(v) >= 1000 ? `${num(v / 1000, 1)}k` : num(v, v % 1 ? 1 : 0))
const hhmm = (t) => new Date((t + 19800) * 1000).toISOString().slice(11, 16)

function draw(cv, d, opt, scroll) {
  const ctx = cv.getContext('2d'), dpr = window.devicePixelRatio || 1
  const W = cv.clientWidth, H = cv.clientHeight
  cv.width = W * dpr; cv.height = H * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  const css = getComputedStyle(document.documentElement)
  const fg = css.getPropertyValue('--text').trim() || '#e6edf3', mut = css.getPropertyValue('--muted').trim() || '#8b98a5', line = css.getPropertyValue('--line').trim() || '#223040'
  ctx.clearRect(0, 0, W, H)
  const bars = d?.bars || []
  if (!bars.length) return
  const AX = 64, FOOT = 46, colW = 118
  const n = Math.max(1, Math.floor((W - AX) / colW))
  const end = Math.max(0, bars.length - scroll), vis = bars.slice(Math.max(0, end - n), end)
  if (!vis.length) return
  const plotH = H - FOOT - 8
  // rows: the chosen row size, merged into wider rows (2x, 5x, 10x...) only when the price range can't fit on screen
  const base = d.row || 0.05
  const rawHi = Math.max(...vis.map((b) => b.h)), rawLo = Math.min(...vis.map((b) => b.l))
  let step = base
  for (const k of [1, 2, 4, 5, 10, 20, 25, 50, 100, 200, 500]) { step = +(base * k).toFixed(6); if (((rawHi - rawLo) / step + 2) * 13 <= plotH) break }
  const snap = (p) => +(Math.round(p / step) * step).toFixed(6)
  const hi = snap(rawHi), lo = snap(rawLo)
  const rows = Math.max(1, Math.round((hi - lo) / step) + 1)
  const rowH = Math.min(22, plotH / rows)
  const top = 4
  const Y = (p) => top + (hi - p) / step * rowH + rowH / 2
  opt.shownRow = step
  const merged = vis.map((b) => {
    const m = new Map()
    for (const [p, buy, sell] of b.cells) { const k = snap(p); const c = m.get(k) || [k, 0, 0]; c[1] += buy; c[2] += sell; m.set(k, c) }
    const cells = [...m.values()]
    const poc = cells.length ? cells.reduce((a, c) => (c[1] + c[2] > a[1] + a[2] ? c : a))[0] : null
    return { ...b, cells, poc }
  })
  ctx.font = '11px ui-monospace, Menlo, Consolas, monospace'
  ctx.textBaseline = 'middle'
  // price axis
  ctx.fillStyle = mut
  const every = Math.max(1, Math.ceil(16 / rowH))
  for (let i = 0; i < rows; i += every) { const p = hi - i * step; ctx.fillText(num(p, 2), W - AX + 6, Y(p)) }
  ctx.strokeStyle = line; ctx.beginPath(); ctx.moveTo(W - AX + 0.5, 0); ctx.lineTo(W - AX + 0.5, H); ctx.stroke()
  const bigs = d.big || []
  merged.forEach((b, i) => {
    const x0 = i * colW + 4, cw = colW - 8
    const maxV = Math.max(1, ...b.cells.map((c) => c[1] + c[2]))
    const at = new Map(b.cells.map((c) => [c[0], c]))
    // candle wick + body on the left edge
    const up = b.c >= b.o
    ctx.fillStyle = up ? '#22c55e' : '#ef4444'
    ctx.fillRect(x0, Y(b.h) - rowH / 2, 2, Y(b.l) - Y(b.h) + rowH)
    ctx.fillRect(x0 - 1, Math.min(Y(b.o), Y(b.c)) - rowH / 2, 4, Math.abs(Y(b.o) - Y(b.c)) + rowH)
    for (const c of b.cells) {
      const [p, buy, sell] = c
      const y = Y(p)
      if (y < -rowH || y > plotH + rowH) continue
      const tot = buy + sell
      ctx.fillStyle = buy >= sell ? `rgba(34,197,94,${0.08 + 0.42 * tot / maxV})` : `rgba(239,68,68,${0.08 + 0.42 * tot / maxV})`
      ctx.fillRect(x0 + 6, y - rowH / 2 + 0.5, cw - 6, rowH - 1)
      // diagonal imbalance: buying at a price vs selling one row below (and the reverse)
      const below = at.get(+(p - step).toFixed(6)), above = at.get(+(p + step).toFixed(6))
      const buyImb = !!below && below[2] > 0 && buy >= opt.ratio * below[2]
      const sellImb = !!above && above[1] > 0 && sell >= opt.ratio * above[1]
      if (rowH >= 11) {
        ctx.font = `${sellImb ? 'bold ' : ''}11px ui-monospace, Menlo, Consolas, monospace`
        ctx.fillStyle = sellImb ? '#f87171' : fg; ctx.textAlign = 'right'; ctx.fillText(kfmt(sell), x0 + 6 + (cw - 6) / 2 - 6, y)
        ctx.font = `${buyImb ? 'bold ' : ''}11px ui-monospace, Menlo, Consolas, monospace`
        ctx.fillStyle = buyImb ? '#4ade80' : fg; ctx.textAlign = 'left'; ctx.fillText(kfmt(buy), x0 + 6 + (cw - 6) / 2 + 6, y)
        ctx.textAlign = 'left'
      }
      if (p === b.poc) { ctx.strokeStyle = '#f59e0b'; ctx.lineWidth = 1.5; ctx.strokeRect(x0 + 6.5, y - rowH / 2 + 1, cw - 7, rowH - 2); ctx.lineWidth = 1 }
    }
    for (const g of bigs) {
      if (g.t < b.t || g.t >= b.t + d.tf * 60) continue
      const y = Y(snap(g.p))
      ctx.strokeStyle = g.side === 'buy' ? '#22c55e' : g.side === 'sell' ? '#ef4444' : mut; ctx.lineWidth = 2
      ctx.beginPath(); ctx.arc(x0 + cw - 8, y, Math.min(rowH / 2 + 3, 9), 0, Math.PI * 2); ctx.stroke(); ctx.lineWidth = 1
    }
    // footer: time, delta, volume
    ctx.textAlign = 'center'
    ctx.fillStyle = b.delta >= 0 ? '#4ade80' : '#f87171'; ctx.fillText(`Δ ${b.delta >= 0 ? '+' : ''}${kfmt(b.delta)}`, x0 + cw / 2, H - FOOT + 10)
    ctx.fillStyle = mut; ctx.fillText(`V ${kfmt(b.v)} · ${hhmm(b.t)}`, x0 + cw / 2, H - FOOT + 26)
    ctx.textAlign = 'left'
    ctx.strokeStyle = line; ctx.beginPath(); ctx.moveTo(x0 + cw + 3.5, 0); ctx.lineTo(x0 + cw + 3.5, H - FOOT); ctx.stroke()
  })
  ctx.strokeStyle = line; ctx.beginPath(); ctx.moveTo(0, H - FOOT + 0.5); ctx.lineTo(W, H - FOOT + 0.5); ctx.stroke()
}

export function OrderFlowPanel({ sym }) {
  const [st, setSt] = useState(null)
  const [inst, setInst] = useState(null)
  const [err, setErr] = useState('')
  const [d, setD] = useState(null)
  const [opt, setOpt] = useState(() => { try { return { tf: 1, row: 0, ratio: 3, lots: true, ...JSON.parse(localStorage.getItem('eql_of_opt') || '{}') } } catch { return { tf: 1, row: 0, ratio: 3, lots: true } } })
  const [day, setDay] = useState('')
  const [scroll, setScroll] = useState(0)
  const cv = useRef()
  const setO = (o) => { const x = { ...opt, ...o }; setOpt(x); try { localStorage.setItem('eql_of_opt', JSON.stringify(x)) } catch { /* ignore */ } }
  useEffect(() => { api('/api/orderflow/status').then(setSt).catch((e) => setErr(e.message)) }, [])
  const broker = st?.broker
  useEffect(() => {
    if (!broker) return
    setErr(''); setInst(null); setScroll(0)
    post(`/api/orderflow/watch/${encodeURIComponent(sym)}`).then(setInst).catch((e) => setErr(e.message))
  }, [sym, broker])
  useEffect(() => {
    if (!broker) return undefined
    let alive = true
    const load = () => api(`/api/orderflow/data/${encodeURIComponent(sym)}?tf=${opt.tf}&row=${opt.row || 0}&lots=${opt.lots}${day ? `&day=${day}` : ''}`).then((x) => { if (alive) { setD(x); setSt(x.status) } }).catch(() => {})
    load()
    const t = setInterval(() => { if (!document.hidden && !day) load() }, 2000)
    return () => { alive = false; clearInterval(t) }
  }, [sym, broker, opt.tf, opt.row, opt.lots, day])
  useEffect(() => {
    const c = cv.current
    if (!c) return undefined
    const redraw = () => draw(c, d, opt, scroll)
    redraw()
    const ro = new ResizeObserver(redraw); ro.observe(c)
    return () => ro.disconnect()
  }, [d, opt, scroll])
  if (!st && !err) return <div className="small muted tx-pad">Checking your broker connection…</div>
  if (st && !broker) {
    return (
      <div className="tx-pad">
        <b>Connect a broker to see order flow</b>
        <div className="small muted" style={{ margin: '6px 0 10px', maxWidth: 680 }}>Order flow needs the live trade-by-trade feed that only a broker gives. Log in with your own Fyers or Upstox API key in Settings → Live market data. EquityLens only reads prices; it can never place orders.</div>
        <button className="btn small primary" onClick={() => go('settings/broker')}>Open Settings</button>
      </div>
    )
  }
  const last = d?.bars?.[d.bars.length - 1]
  const stTxt = { live: 'Recording live', connecting: 'Connecting…', error: 'Feed error', off: 'Feed stopped' }[st?.status] || st?.status
  return (
    <div className="of">
      <div className="of-bar">
        <b>{inst?.label || sym}</b>
        <span className={`tx-live ${st?.status === 'live' ? 'on' : ''}`}><i />{stTxt}{broker ? ` · ${broker === 'fyers' ? 'Fyers' : 'Upstox'}` : ''}</span>
        <div className="tv-frames">{TFS.map((t) => <button key={t} className={opt.tf === t ? 'on' : ''} onClick={() => setO({ tf: t })}>{t}m</button>)}</div>
        <label className="small">Row <input type="number" min="0" step="0.05" value={opt.row || ''} placeholder={`${d?.row ?? 'tick'}`} onChange={(e) => setO({ row: +e.target.value || 0 })} style={{ width: 70, padding: '4px 6px' }} /></label>
        <label className="small">Imbalance <select value={opt.ratio} onChange={(e) => setO({ ratio: +e.target.value })}>{RATIOS.map((r) => <option key={r} value={r}>{r}:1</option>)}</select></label>
        {d?.lot > 1 && <label className="small"><input type="checkbox" checked={opt.lots} onChange={() => setO({ lots: !opt.lots })} /> in lots of {num(d.lot)}</label>}
        {d?.days?.length > 0 && <select value={day} onChange={(e) => { setDay(e.target.value); setScroll(0) }} aria-label="Day"><option value="">Today</option>{d.days.map((x) => <option key={x} value={x}>{x}</option>)}</select>}
        <button className="btn small" onClick={() => setScroll(Math.min((d?.bars?.length || 1) - 1, scroll + 3))}>◀</button>
        <button className="btn small" disabled={!scroll} onClick={() => setScroll(Math.max(0, scroll - 3))}>▶</button>
        <button className="btn small" disabled={!scroll} onClick={() => setScroll(0)}>Latest</button>
        {last && <span className="small muted">CVD <b style={{ color: last.cvd >= 0 ? 'var(--good)' : 'var(--bad)' }}>{kfmt(last.cvd)}</b></span>}
      </div>
      {err && <div className="small tx-pad" style={{ color: 'var(--warn)' }}>{err}</div>}
      {st?.message && st.status !== 'live' && <div className="small tx-pad" style={{ color: st.status === 'error' ? 'var(--warn)' : 'var(--muted)' }}>{st.message}</div>}
      {d && !d.bars.length ? <div className="small muted tx-pad">Nothing recorded for {day || 'today'} yet. Trades are recorded from the moment this panel opens while the market is open (9:15 AM–3:30 PM stocks, to 3:45 PM futures); past trades can't be fetched from the broker.</div>
        : <canvas ref={cv} className="of-cv" onWheel={(e) => setScroll(Math.max(0, Math.min((d?.bars?.length || 1) - 1, scroll + (e.deltaY > 0 ? -1 : 1))))} />}
      <div className="small muted tx-note">Each cell: sold × bought at that price (left × right); bold = {opt.ratio}:1 imbalance against the row diagonally below / above; orange box = most traded price of the bar; circles = single trades of at least {st?.settings?.big_lots || 'the set'} lots. {st?.method}</div>
    </div>
  )
}

// Settings → Live market data: which broker feeds order flow, and the big-trade size
export function LiveDataCard() {
  const [st, setSt] = useState(null)
  const [list, setList] = useState(null)
  const [msg, setMsg] = useState('')
  const load = () => { api('/api/orderflow/status').then(setSt).catch(() => {}); api('/api/brokers').then((r) => setList(r.brokers)).catch(() => {}) }
  useEffect(load, [])
  const connect = async (id) => {
    setMsg('')
    try {
      const r = await post(`/api/brokers/${id}/connect?back=settings`)
      if (r.url) window.location.href = r.url; else load()
    } catch (e) { setMsg(e.message) }
  }
  const save = async (b) => { try { await post('/api/orderflow/settings', b); load() } catch (e) { setMsg(e.message) } }
  const rows = (list || []).filter((b) => b.id === 'fyers' || b.id === 'upstox')
  return (
    <div className="card">
      <h3 style={{ marginTop: 0 }}>📡 Live market data (order flow)</h3>
      <div className="small muted">Log in with your own broker API to see order flow in the Terminal. EquityLens only reads prices with it; it can never place orders. Your key stays encrypted on this laptop. Brokers end logins daily, so tap Reconnect once a day.</div>
      <div className="row wrapflex" style={{ gap: 10, marginTop: 10 }}>
        {rows.map((b) => (
          <div key={b.id} className="of-brk">
            <b>{b.name}</b> <span className="small" style={{ color: b.connected ? 'var(--good)' : 'var(--muted)' }}>{b.connected ? '● connected' : b.configured ? 'keys saved' : 'not set up'}</span>
            <div className="row" style={{ gap: 6, marginTop: 6 }}>
              {b.configured ? <button className="btn small primary" onClick={() => connect(b.id)}>{b.connected ? 'Reconnect' : 'Connect'}</button>
                : <button className="btn small" onClick={() => document.querySelector('.pc')?.scrollIntoView({ behavior: 'smooth' })}>Set up keys</button>}
              {b.connected && <label className="small"><input type="radio" name="ofb" checked={st?.broker === b.id} onChange={() => save({ broker: b.id })} /> use for order flow</label>}
            </div>
            {b.error && <div className="small" style={{ color: 'var(--warn)' }}>{b.error}</div>}
          </div>
        ))}
      </div>
      <div className="row" style={{ gap: 8, marginTop: 10, alignItems: 'center' }}>
        <span className="small">Mark single trades of at least</span>
        <input type="number" min="0" defaultValue={st?.settings?.big_lots ?? ''} key={st?.settings?.big_lots ?? 'x'} placeholder="lots" style={{ width: 80, padding: '5px 8px' }} onBlur={(e) => save({ big_lots: +e.target.value || 0 })} />
        <span className="small muted">lots (shares for stocks)</span>
      </div>
      {st?.status && st.status !== 'off' && <div className="small muted" style={{ marginTop: 8 }}>Feed: {st.status}{st.message ? ` · ${st.message}` : ''}</div>}
      {msg && <div className="small" style={{ color: 'var(--warn)', marginTop: 6 }}>{msg}</div>}
      <div className="small muted" style={{ marginTop: 8 }}>Keys are set up once in Your connections above (the same Fyers / Upstox app gives holdings and live data).</div>
    </div>
  )
}
