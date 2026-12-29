import { lazy, Suspense, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useFeed } from '../refresh'
import { num, signed } from '../util'

const Plot = lazy(() => import('./MarketPlot'))
const periods = { '1W': 7, '1M': 31, '3M': 92, '1Y': 365, '5Y': Infinity }
const empty = []
const hasCandle = (b) => [b.o, b.h, b.l, b.c].every(Number.isFinite)

function Choices({ label, options, current, choose }) {
  return <div className="mc-choices" role="group" aria-label={label}>
    {options.map((value) => <button type="button" key={value} aria-pressed={current === value}
      onClick={() => choose(value)}>{value}</button>)}
  </div>
}

function displayDate(t, market) {
  if (!t) return ''
  const intraday = typeof t === 'number'
  const us = market === 'US'
  return new Date(intraday ? t * 1000 : t + 'T00:00:00Z').toLocaleString('en-GB', {
    day: 'numeric', month: 'short', year: 'numeric',
    ...(intraday ? { hour: '2-digit', minute: '2-digit', hour12: false, timeZone: us ? 'America/New_York' : 'Asia/Kolkata' }
      : { timeZone: 'UTC' }),
  }) + (intraday ? us ? ' ET' : ' IST' : '')
}

function chartWindow(bars, period) {
  if (period === '1D' || !bars.length || !Number.isFinite(periods[period])) return bars
  const since = Date.parse(bars.at(-1).t) - periods[period] * 86400000
  return bars.filter((b) => Date.parse(b.t) >= since)
}

export default function MarketChart({ item, demo, onClose, children }) {
  const dialog = useRef(null)
  const isIndex = !!item.symbol
  const [basis, setBasis] = useState(isIndex ? 'Index' : item.india ? 'India' : item.inr ? 'World ₹' : 'World $')
  const [period, setPeriod] = useState(item.intraday?.length > 1 ? '1D' : '1M')
  const [style, setStyle] = useState('Line')
  const [point, setPoint] = useState(null)
  const local = basis === 'India'
  const day = period === '1D'
  const world = !isIndex && !local
  const usd = basis === 'World $'
  const path = !day && !local ? '/api/market-chart?instrument=' + encodeURIComponent(item.symbol || item.id) : ''
  const [data, error, retry] = useFeed(path, 300000)
  const rows = useMemo(() => {
    if (local) return (item.india?.series || []).map(([t, c]) => ({ t, c }))
    if (day) return item.intraday || empty
    return chartWindow((isIndex || usd ? data?.bars : data?.inr) || empty, period)
  }, [item, data, local, day, isIndex, usd, period])
  const candle = rows.length > 1 && rows.every(hasCandle)
  const last = rows.at(-1)
  const base = day && item.prev_close ? item.prev_close : rows[0]?.c
  const delta = day && item.change_pct != null ? item.change_pct : base && last ? (last.c / base - 1) * 100 : null
  const prefix = isIndex ? '' : usd ? '$' : '₹'
  const unit = isIndex ? '' : usd ? item.usd_unit?.replace('$/', 'per ') : (local ? item.india?.unit : item.inr_unit)?.replace('₹ ', '')
  const selected = point && rows.includes(point) ? point : last
  const label = item.name + (local ? ' · India' : world ? ' · World' : '')
  const positive = item.kind === 'vix' ? delta <= 0 : delta >= 0

  // The chart measures its host when mounted, including when its lazy chunk is already cached.
  useLayoutEffect(() => {
    const node = dialog.current
    node.showModal()
    const hide = () => node.close()
    window.addEventListener('hashchange', hide)
    return () => window.removeEventListener('hashchange', hide)
  }, [])

  return (
    <dialog className="market-chart" ref={dialog} aria-labelledby="mc-title" onClose={onClose}
      onClick={(e) => { if (e.target === dialog.current) dialog.current.close() }}>
      <div className="mc-body">
        <div className="row between">
          <div>
            <h2 id="mc-title">{label}</h2>
            <div className="small muted">{(demo || data?.demo) && 'Demo · '}{local ? '999 · Published rates' : day ? '5 min' : 'Daily'}{last && ' · ' + displayDate(last.t, item.market)}</div>
          </div>
          <button type="button" className="mc-close" aria-label="Close chart" onClick={() => dialog.current.close()}>×</button>
        </div>
        <div className="mc-price row wrapflex">
          <b>{last ? prefix + num(day ? item.price ?? last.c : last.c, 2) : '—'}</b>
          {unit && <span className="small muted">{unit}</span>}
          {delta !== null && rows.length > 1 && <strong className={positive ? 't-good' : 't-bad'}>{signed(delta, 2, '%')} · {local ? 'since ' + displayDate(rows[0].t) : period}</strong>}
        </div>
        <div className="row between wrapflex mc-controls">
          {!local && <Choices label="Period" options={isIndex && item.intraday?.length > 1 ? ['1D', ...Object.keys(periods)] : Object.keys(periods)}
            current={period} choose={setPeriod} />}
          {!isIndex && <Choices label="Price basis" options={[...(item.india ? ['India'] : []), ...(item.inr ? ['World ₹'] : []), 'World $']}
            current={basis} choose={setBasis} />}
          {candle && <Choices label="Chart type" options={['Line', 'Candles']} current={style} choose={setStyle} />}
        </div>
        {rows.length > 1 ? <>
          <div className="mc-readout small muted">
            <span>{displayDate(selected.t, item.market)}</span>
            {(candle ? ['o', 'h', 'l', 'c'] : ['c']).map(k => <span key={k}>{candle ? k.toUpperCase() : 'Price'} <b>{prefix}{num(selected[k], 2)}</b></span>)}
          </div>
          <Suspense fallback={<div className="mc-plot empty">Loading chart…</div>}>
            <Plot bars={rows} candles={candle && style === 'Candles'} positive={positive} market={item.market} inspect={setPoint} />
          </Suspense>
          <div className="row between wrapflex muted small mc-dates">
            <span>{displayDate(rows[0].t, item.market)} – {displayDate(last.t, item.market)}</span>
            <span>{rows.length} {day ? 'bars' : 'sessions'}</span>
          </div>
        </> : <div className="mc-plot empty" role="status">
          {path && !data && !error ? 'Loading price history…' : <>
            <span>{error || 'Too few prices to chart this period.'}</span>
            {path && <button className="btn small" onClick={retry}>Retry</button>}
          </>}
        </div>}
        {error && rows.length > 1 && <div role="status" className="small t-warn">Showing saved history. {error}</div>}
        {children}
      </div>
    </dialog>
  )
}
