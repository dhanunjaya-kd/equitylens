import { Fragment, useEffect, useMemo, useRef, useState } from 'react'
import { CandlestickSeries, ColorType, CrosshairMode, HistogramSeries, LineSeries, LineStyle, PriceScaleMode, createChart, createSeriesMarkers, createTextWatermark } from 'lightweight-charts'
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { palettes, useAppearance, workspaces } from '../appearance'
import { api, cssVar, getMarket, num, ok, saveLocal, signed } from '../util'
import { chime } from '../components/BreakingBar'
import { INDICATORS, BY_ID, calc as icalc } from '../indicators'
import IndicatorPicker, { addRecent } from '../components/IndicatorPicker'
import { drawOverlay } from '../components/overlay'
import { patKey } from '../components/patternShapes'
import { COLOURS, DRAW_C, TOOL, TOOL_GROUPS, drawShapes, hitTest, makeXY } from '../components/drawing'
import { useStudies, AIPanel, CandlesPanel, EventsPanel, FlowPanel, GapsPanel, LevelsPanel, NotesPanel, OrderFlowPanel, PatternPanel, ScannerPanel } from '../components/TermPanels'

// Live terminal: a screen, no orders. NSE stocks, index options, stock F&O, US stocks.
// Every panel shows the time its source stamped. A figure that fails a check is left out with the reason.
// IND view: Indian symbols only; US view: US symbols only (each market keeps its own watchlist)
const DEFAULT_WATCH = {
  IN: ['NIFTY', 'BANKNIFTY', 'FINNIFTY', 'RELIANCE', 'HDFCBANK', 'ICICIBANK', 'TCS', 'INFY', 'SBIN', 'BHARTIARTL'],
  US: ['US:SPX', 'US:NASDAQ', 'US:DOW', 'US:AAPL', 'US:NVDA', 'US:MSFT', 'US:AMZN', 'US:GOOGL', 'US:META', 'US:TSLA'],
}
const INDEX = ['NIFTY', 'BANKNIFTY', 'FINNIFTY', 'MIDCPNIFTY', 'US:SPX', 'US:NASDAQ', 'US:DOW', 'US:RUSSELL', 'US:VIX']
const US_NAMES = { 'US:SPX': 'S&P 500', 'US:NASDAQ': 'Nasdaq Composite', 'US:DOW': 'Dow Jones', 'US:RUSSELL': 'Russell 2000', 'US:VIX': 'CBOE VIX' }
const loadJ = (k, d) => { try { const v = JSON.parse(localStorage.getItem(k)); return v ?? d } catch { return d } }
const saveJ = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)) } catch { /* ignore */ } }
const loadDraw = (s) => {
  const all = loadJ('eql_term_draw', {})
  return all[s] ?? loadJ(`eql_draw_${s}`, [])
}
const saveDraw = (s, shapes) => {
  const all = { ...loadJ('eql_term_draw', {}), [s]: shapes }
  saveLocal('eql_term_draw', all)
}
const isUSs = (s) => s.startsWith('US:')
const isIdx = (s) => INDEX.includes(s)
const ist = () => new Date(new Date().toLocaleString('en-US', { timeZone: 'Asia/Kolkata' }))
const usOpen = () => { const d = new Date(new Date().toLocaleString('en-US', { timeZone: 'America/New_York' })); const m = d.getHours() * 60 + d.getMinutes(); return d.getDay() > 0 && d.getDay() < 6 && m >= 570 && m < 960 }
// NSE hours. From 7 Dec 2026 (SEBI): stocks trade to 15:30, then the closing auction sets the close by 15:40;
// F&O trades to 15:45, but expiring index contracts stop at 15:30 on their expiry day. Before that: stocks 15:30, F&O 15:40.
const NEW_TIMES = '2026-12-07'
const istDay = (d = ist()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const nseClose = (fno) => (istDay() >= NEW_TIMES ? (fno ? 945 : 940) : (fno ? 940 : 930))
const nseOpen = (fno = false) => { const d = ist(); const m = d.getHours() * 60 + d.getMinutes(); return d.getDay() > 0 && d.getDay() < 6 && m >= 555 && m <= nseClose(fno) }
const MON = { Jan: 1, Feb: 2, Mar: 3, Apr: 4, May: 5, Jun: 6, Jul: 7, Aug: 8, Sep: 9, Oct: 10, Nov: 11, Dec: 12 }
const expDay = (e) => { const m = /^(\d{1,2})-([A-Za-z]{3})-(\d{4})$/.exec(e || ''); return m ? `${m[3]}-${String(MON[m[2][0].toUpperCase() + m[2].slice(1, 3).toLowerCase()] || 0).padStart(2, '0')}-${m[1].padStart(2, '0')}` : null }
const tone = (v) => (!ok(v) ? 'var(--muted)' : v > 0 ? 'var(--good)' : v < 0 ? 'var(--bad)' : 'var(--muted)')
const px = (v, cur = '₹') => (ok(v) ? `${cur}${num(v, 2)}` : '—')
const big = (v) => (ok(v) ? (Math.abs(v) >= 1e7 ? `${num(v / 1e7, 2)} Cr` : Math.abs(v) >= 1e5 ? `${num(v / 1e5, 2)} L` : num(v)) : '—')

function usePoll(fn, ms, deps) {
  useEffect(() => {
    let alive = true
    const run = () => { if (alive && !document.hidden) fn() }
    run()
    const t = setInterval(run, ms)
    return () => { alive = false; clearInterval(t) }
  }, deps) // eslint-disable-line react-hooks/exhaustive-deps
}

// ---------------------------------------------------------------- chart (TradingView-style)
const FRAME_LABEL = { '1m': '1m', '3m': '3m', '5m': '5m', '15m': '15m', '30m': '30m', '1h': '1h', '4h': '4h', '1D': 'D', '1W': 'W' }
const SCALE_MODE = { normal: PriceScaleMode.Normal, log: PriceScaleMode.Logarithmic, pct: PriceScaleMode.Percentage }
const PERIOD = { '1m': 60, '3m': 180, '5m': 300, '15m': 900, '30m': 1800, '1h': 3600, '4h': 14400 }
const mmss = (s) => (s >= 3600 ? `${Math.floor(s / 3600)}:${String(Math.floor((s % 3600) / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}` : `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`)

function drawSessionPivots(view, data, seriesType, colours) {
  const pivots = data.pivots
  const key = JSON.stringify([pivots, data.bars.at(-1)?.t])
  if (key === view.pivotKey) return
  view.pivotKey = key
  for (const series of view.pivotSeries || []) view.chart.removeSeries(series)
  view.pivotSeries = []
  if (!pivots) return
  const points = data.bars.map(bar => bar.t + data.offset)
    .filter(t => new Date(t * 1000).toISOString().slice(0, 10) === pivots.session)
  for (const [title, value] of Object.entries(pivots.levels)) {
    const series = view.chart.addSeries(seriesType, {
      title, color: title === 'PP' ? colours[4] : title.startsWith('R') ? colours[1] : colours[0],
      lineWidth: 1, lineStyle: 2, priceLineVisible: false, lastValueVisible: true,
      pointMarkersVisible: points.length === 1, crosshairMarkerVisible: false,
    })
    series.setData(points.map(time => ({ time, value })))
    view.pivotSeries.push(series)
  }
}

function pivotCaption(data) {
  if (!('pivots' in data)) return ''
  const p = data.pivots
  return p ? ' · Classic pivots for ' + p.session + ' · prior session ' + p.basis +
    ' (H ' + p.high.toFixed(2) + ', L ' + p.low.toFixed(2) + ', C ' + p.close.toFixed(2) + ')'
    : ' · Daily pivot data unavailable'
}

const IND_KEY = (ind) => INDICATORS.filter((x) => ind[x.id]).map((x) => x.id).join(',')
const perYearOf = (frame, us) => ({ '1D': 252, '1W': 52 }[frame] || Math.round(252 * ((us ? 390 : 375) / ({ '1m': 1, '3m': 3, '5m': 5, '15m': 15, '30m': 30, '1h': 60, '4h': 240 }[frame] || 5))))

const RANGES = [['1D', '1m', 1], ['5D', '5m', 5], ['1M', '30m', 31], ['3M', '1h', 92], ['6M', '4h', 183], ['YTD', '1D', 'ytd'], ['1Y', '1D', 365], ['5Y', '1W', 1826], ['All', '1W', 0]]
const Ic = ({ d, children, s }) => <svg viewBox="0 0 24 24" className="tv-ic" style={s ? { width: s, height: s } : null} aria-hidden="true">{d ? <path d={d} /> : children}</svg>
function Clock({ us }) {
  const [t, setT] = useState(() => clockOf(us))
  useEffect(() => { setT(clockOf(us)); const i = setInterval(() => setT(clockOf(us)), 1000); return () => clearInterval(i) }, [us])
  return <span className="tx-clock" title={us ? 'New York time' : 'India time'}>{t} {us ? 'ET' : 'IST'}</span>
}
// a rail button (kept outside Chart so React reuses it instead of rebuilding every button on each update)
const RB = ({ label, on, onClick, children, dis, cls = '' }) => <button aria-label={label} title={label} className={`tx-tb ${on ? 'on' : ''} ${cls}`} onClick={onClick} disabled={dis}>{children}</button>
const clockOf = (us) => new Date().toLocaleTimeString('en-GB', { timeZone: us ? 'America/New_York' : 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', second: '2-digit' })

export function Chart({ sym, frame, setFrame, name, live, ltp, onAlert, expanded, setExpanded, head, status, overlay, classic }) {
  const box = useRef(), cv = useRef(), wrap = useRef()
  const ref = useRef(null)
  const [d, setD] = useState(null)
  const [err, setErr] = useState('')
  const ovRef = useRef(overlay)
  ovRef.current = overlay
  const [ind, setInd] = useState(() => ({ vol: true, vwap: true, ...loadJ('eql_term_ind', {}) }))
  const [line, setLine] = useState(() => loadJ('eql_term_line', false))
  const [picker, setPicker] = useState(false)
  const [typeMenu, setTypeMenu] = useState(false)
  const [leg, setLeg] = useState(null)
  const [tool, setTool] = useState('cursor')
  const [fly, setFly] = useState(null)                        // open tool group
  const [flyQ, setFlyQ] = useState('')
  const [flyPin, setFlyPin] = useState(() => loadJ('eql_fly_pin', false))
  const [hover, setHover] = useState(null)
  const [lastOf, setLastOf] = useState(() => loadJ('eql_tool_last', {}))
  const [pins, setPins] = useState(() => loadJ('eql_tool_pins', []))
  const [magnet, setMagnet] = useState(() => loadJ('eql_magnet', false))
  const [stay, setStay] = useState(() => loadJ('eql_draw_stay', false))
  const [lockAll, setLockAll] = useState(false)
  const [shapes, setShapesRaw] = useState(() => loadDraw(sym))
  const [undo, setUndo] = useState([])
  const [redo, setRedo] = useState([])
  const [hideDraw, setHideDraw] = useState(false)
  const [objOpen, setObjOpen] = useState(false)
  const [temp, setTemp] = useState(null)
  const [sel, setSel] = useState(-1)
  const [selPos, setSelPos] = useState(null)
  const [textAt, setTextAt] = useState(null)                  // { x, y, p } while typing a text drawing
  const [lab, setLab] = useState(null)
  const [scale, setScale] = useState(() => loadJ('eql_term_scale', 'normal'))
  const [auto, setAuto] = useState(true)
  const [rangeK, setRangeK] = useState(null)
  const { workspace, palette } = useAppearance()
  const mode = workspaces[workspace].mode
  const dark = mode === 'dark'
  const colours = palettes[palette][mode]
  // Terminal: always green up / red down candles, whatever the colour theme
  const [up, down, volumeUp, volumeDown] = ['#22c55e', '#ef4444', '#22c55e', '#ef4444']   // candles are green / red everywhere in EquityLens
  // Retain each indicator's identity across charts and legends.
  const indicatorColour = (indicator, index) => {
    if (indicator.id === 'st') return colours[index]
    if (indicator.id === 'adx') return [colours[4], up, down][index]
    const slot = (INDICATORS.indexOf(indicator) + index) % colours.length
    return colours[slot]
  }
  const daily = ['1D', '1W'].includes(frame)
  const setShapes = (s, record = true) => {
    if (record) { setUndo((u) => [...u.slice(-49), shapesRef.current]); setRedo([]) }
    setShapesRaw(s); saveDraw(sym, s)
  }
  const shapesRef = useRef(shapes)
  shapesRef.current = shapes
  const doUndo = () => { if (!undo.length) return; setRedo([...redo, shapes]); const prev = undo[undo.length - 1]; setUndo(undo.slice(0, -1)); setShapes(prev, false); setSel(-1) }
  const doRedo = () => { if (!redo.length) return; setUndo([...undo, shapes]); const nx = redo[redo.length - 1]; setRedo(redo.slice(0, -1)); setShapes(nx, false); setSel(-1) }
  useEffect(() => { setShapesRaw(loadDraw(sym)); setTemp(null); setSel(-1); setUndo([]); setRedo([]) }, [sym])
  const toggleInd = (k) => { const o = { ...ind, [k]: !ind[k] }; setInd(o); saveJ('eql_term_ind', o); if (o[k]) addRecent(k) }
  const pickTool = (k) => {
    setTool(k); setTemp(null); setSel(-1); setFlyQ('')
    if (!flyPin) setFly(null)
    if (k !== 'cursor' && TOOL[k]?.group) { const g = TOOL[k].group; const o = { ...lastOf, [g]: k }; setLastOf(o); saveJ('eql_tool_last', o) }
  }
  const togglePin = (k) => { const o = pins.includes(k) ? pins.filter((x) => x !== k) : [...pins, k]; setPins(o); saveJ('eql_tool_pins', o) }
  const ikey = IND_KEY(ind)
  useEffect(() => {
    let active = true
    const update = async () => {
      try {
        const next = await api(`/api/term/candles/${encodeURIComponent(sym)}?frame=${frame}`)
        if (active) { setD(next); setErr('') }
      } catch (error) { if (active) setErr(error.message) }
    }
    setD(null); setErr(''); setLeg(null); update()
    const timer = setInterval(() => { if (!document.hidden) update() }, daily ? 300000 : 30000)
    return () => { active = false; clearInterval(timer) }
  }, [sym, frame]) // eslint-disable-line react-hooks/exhaustive-deps

  // build the chart with one series per indicator line (price pane, or a pane of its own)
  useEffect(() => {
    if (!box.current) return undefined
    const bg = cssVar('--card'), txt = cssVar('--text'), border = cssVar('--line')
    const chart = createChart(box.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: bg }, textColor: txt, fontSize: 12, attributionLogo: false,
        fontFamily: '-apple-system, BlinkMacSystemFont, "Trebuchet MS", Roboto, Ubuntu, sans-serif', panes: { separatorColor: border } },
      grid: { vertLines: { visible: false }, horzLines: { color: dark ? 'rgba(139,152,165,0.07)' : 'rgba(19,23,34,0.05)' } },
      crosshair: { mode: CrosshairMode.Normal, vertLine: { color: dark ? '#758696' : '#9598a1', labelBackgroundColor: dark ? '#2a2e39' : '#131722' },
        horzLine: { color: dark ? '#758696' : '#9598a1', labelBackgroundColor: dark ? '#2a2e39' : '#131722' } },
      rightPriceScale: { borderColor: border, scaleMargins: { top: 0.08, bottom: 0.18 }, minimumWidth: 78, mode: SCALE_MODE[scale] },
      timeScale: { borderColor: border, timeVisible: true, secondsVisible: false, rightOffset: 8, barSpacing: 7 },
    })
    createTextWatermark(chart.panes()[0], { horzAlign: 'center', vertAlign: 'center',
      lines: [{ text: sym.replace('US:', ''), color: dark ? 'rgba(178,181,190,0.07)' : 'rgba(19,23,34,0.06)', fontSize: 64, fontStyle: 'bold' }] })
    const main = line
      ? chart.addSeries(LineSeries, { color: up, lineWidth: 2, lastValueVisible: false, priceLineStyle: LineStyle.Dotted })
      : chart.addSeries(CandlestickSeries, { upColor: up, downColor: down, borderUpColor: up, borderDownColor: down, wickUpColor: up, wickDownColor: down, lastValueVisible: false, priceLineStyle: LineStyle.Dotted })
    // the focused chart pattern's target and stop stay in view
    main.applyOptions({ autoscaleInfoProvider: (orig) => {
      const res = orig()
      const ov = ovRef.current
      const P = ov?.focus && (ov.patterns || []).find((x) => patKey(x) === ov.focus)
      if (!res?.priceRange || !P) return res
      const vals = [P.target, P.stop, P.level].filter((v) => v != null)
      return { ...res, priceRange: { minValue: Math.min(res.priceRange.minValue, ...vals), maxValue: Math.max(res.priceRange.maxValue, ...vals) } }
    } })
    const L = (ln, pane, own, color) => chart.addSeries(LineSeries, {
      color, lineWidth: ln.width || 1.5, priceLineVisible: false, lastValueVisible: own, crosshairMarkerVisible: false, title: ln.label,
      lineStyle: ln.dash ? LineStyle.Dashed : LineStyle.Solid, ...(ln.dots ? { lineVisible: false, pointMarkersVisible: true, pointMarkersRadius: 1.6 } : {}),
    }, pane)
    const s = {}
    let pane = 1
    for (const x of INDICATORS) {
      if (!ind[x.id]) continue
      if (x.intraday && daily) continue
      if (x.special === 'vol') { s.vol = chart.addSeries(HistogramSeries, { priceScaleId: 'vol', priceFormat: { type: 'volume' }, lastValueVisible: false, priceLineVisible: false }); s.vol.priceScale().applyOptions({ scaleMargins: { top: 0.86, bottom: 0 } }); continue }
      if (x.special === 'swings') { s.swings = createSeriesMarkers(main, []); continue }
      const own = x.pane === 'own'
      const p = own ? pane++ : 0
      const se = { lines: {}, hist: null }
      if (x.hist) se.hist = chart.addSeries(HistogramSeries, { priceLineVisible: false, lastValueVisible: !x.lines.length, title: x.lines.length ? '' : x.short }, p)
      x.lines.forEach((ln, i) => { se.lines[ln.k] = L(ln, p, own, indicatorColour(x, i)) })
      const first = Object.values(se.lines)[0] || se.hist
      for (const lv of x.levels || []) first?.createPriceLine({ price: lv, color: '#787b8688', lineStyle: LineStyle.Dashed, lineWidth: 1, axisLabelVisible: false })
      s[x.id] = se
    }
    ref.current = { chart, main, s, fitted: false }
    chart.subscribeCrosshairMove((pt) => {
      const r = ref.current
      if (!r || !pt || !pt.time || !r.byTime) { setLeg(null); return }
      setLeg(r.byTime.get(pt.time) || null)
    })
    setAuto(true)
    return () => { chart.remove(); ref.current = null }
  }, [sym, frame, line, workspace, colours, ikey]) // eslint-disable-line react-hooks/exhaustive-deps

  // price scale: normal / log / percent, and auto-fit
  useEffect(() => { ref.current?.chart.priceScale('right').applyOptions({ mode: SCALE_MODE[scale] }); saveJ('eql_term_scale', scale) }, [scale, d])
  useEffect(() => {
    const r = ref.current
    if (!r) return undefined
    const t = setInterval(() => { try { const a = r.chart.priceScale('right').options().autoScale; setAuto((x) => (x === a ? x : a)) } catch { /* gone */ } }, 700)
    return () => clearInterval(t)
  }, [d, line, ikey, workspace])

  // data
  useEffect(() => {
    const r = ref.current
    if (!r || !d || d.frame !== frame || d.symbol !== sym.toUpperCase()) return
    const off = d.offset || 0
    const bars = d.bars
    const T = (b) => b.t + off                                   // exchange local time on the axis
    r.main.setData(bars.map((b) => (line ? { time: T(b), value: b.c } : { time: T(b), open: b.o, high: b.h, low: b.l, close: b.c })))
    drawSessionPivots(r, d, LineSeries, colours)
    const put = (se, vals) => { if (se) se.setData(bars.map((b, i) => (ok(vals[i]) ? { time: T(b), value: vals[i] } : { time: T(b) }))) }
    const s = r.s
    const hasVol = bars.some((b) => b.v > 0)
    if (s.vol) s.vol.setData(hasVol ? bars.map((b) => ({ time: T(b), value: b.v, color: b.c >= b.o ? volumeUp + '99' : volumeDown + '99' })) : [])
    const ctx = { perYear: perYearOf(frame, isUSs(sym)), dayOf: (b) => new Date((b.t + off) * 1000).toISOString().slice(0, 10) }
    for (const x of INDICATORS) {
      const se = s[x.id]
      if (!se || x.special === 'vol') continue
      if (x.special === 'swings') {
        se.setMarkers(icalc.swings(bars).map((p) => ({ time: T(bars[p.i]), position: p.kind === 'H' ? 'aboveBar' : 'belowBar', color: p.kind === 'H' ? down : up, shape: p.kind === 'H' ? 'arrowDown' : 'arrowUp', size: 0.6 })))
        continue
      }
      if (x.special === 'vwap') { put(se.lines.v, daily ? [] : (d.vwap || [])); continue }
      if (x.special === 'zigzag') { const zz = icalc.zigzag(bars); se.lines.v.setData(zz.map((p) => ({ time: T(bars[p.i]), value: p.p }))); continue }
      const out = x.run(bars, ctx)
      for (const ln of x.lines) put(se.lines[ln.k], out[ln.k])
      if (se.hist) { const hv = out[x.hist]; se.hist.setData(bars.map((b, i) => (ok(hv[i]) ? { time: T(b), value: hv[i], color: x.id === 'rvol' ? (hv[i] >= 1 ? up + 'bb' : 'rgba(120,123,134,0.5)') : hv[i] >= 0 ? up + 'bb' : down + 'bb' } : { time: T(b) }))) }
    }
    const ps = r.chart.panes()
    if (ps.length > 1 && box.current) {
      const H = box.current.clientHeight - 30, extra = ps.length - 1, each = extra > 2 ? 95 : 120
      ps[0].setHeight(Math.max(200, H - each * extra))
      ps.slice(1).forEach((p) => p.setHeight(each))
    }
    r.byTime = new Map(bars.map((b, i) => [T(b), { ...b, prev: i ? bars[i - 1].c : (d.prev ?? b.o), i }]))
    r.bars = bars; r.off = off
    r.days = bars.map((b) => new Date((b.t + off) * 1000).toISOString().slice(0, 10))
    if (!r.fitted) {
      const n = bars.length
      const rg = RANGES.find((x) => x[0] === rangeK && x[1] === frame)
      if (rg && n) {
        const lastT = bars[n - 1].t
        const cut = rg[2] === 'ytd' ? Date.UTC(new Date((lastT + off) * 1000).getUTCFullYear(), 0, 1) / 1000 - off
          : rg[2] === 0 ? -Infinity : rg[0] === '1D' ? lastT - ((lastT + off) % 86400) : lastT - rg[2] * 86400
        const from = Math.max(0, bars.findIndex((b) => b.t >= cut))
        r.chart.timeScale().setVisibleLogicalRange({ from: from - 0.5, to: n + 4 })
      } else if (n > 160) r.chart.timeScale().setVisibleLogicalRange({ from: n - 150, to: n + 8 }); else r.chart.timeScale().fitContent()
      r.fitted = true
    }
  }, [d, frame, line, expanded, workspace, colours, ikey]) // eslint-disable-line react-hooks/exhaustive-deps

  // live: NSE's last price moves the current candle (only while that candle's period is running)
  useEffect(() => {
    const r = ref.current
    if (!r || !r.bars?.length || !ok(ltp) || !live) return
    const b = r.bars[r.bars.length - 1], now = Date.now() / 1000, per = PERIOD[frame]
    if (!per || now < b.t || now > b.t + per) return
    const nb = { ...b, h: Math.max(b.h, ltp), l: Math.min(b.l, ltp), c: ltp }
    r.bars[r.bars.length - 1] = nb
    r.main.update(line ? { time: b.t + r.off, value: ltp } : { time: b.t + r.off, open: nb.o, high: nb.h, low: nb.l, close: nb.c })
  }, [ltp]) // eslint-disable-line react-hooks/exhaustive-deps

  // the chart does not pan or zoom while a drawing tool is in use (a finger drag draws instead)
  useEffect(() => {
    const r = ref.current
    if (r) r.chart.applyOptions({ handleScroll: tool === 'cursor', handleScale: tool === 'cursor' })
  }, [tool, d, workspace, colours, ikey, line])

  // price label with the countdown to the candle close, and the drawings (redrawn every second and on every move)
  useEffect(() => {
    const tick = () => {
      const r = ref.current, c = cv.current
      if (!r || !c || !r.bars?.length) return
      const b = r.bars[r.bars.length - 1]
      const y = r.main.priceToCoordinate(b.c)
      const now = Math.floor(Date.now() / 1000)
      let left = null
      const per = PERIOD[frame]
      const local = (now + (r.off || 0)) % 86400, close = isUSs(sym) ? 57600 : 55800
      if (per && now >= b.t && now < b.t + per) left = Math.min(b.t + per, now - local + close) - now
      else if (frame === '1D' && local < close && local > close - 6.5 * 3600 && new Date((b.t + r.off) * 1000).getUTCDate() === new Date((now + r.off) * 1000).getUTCDate()) left = close - local
      const prev = r.bars.length > 1 ? r.bars[r.bars.length - 2].c : b.o
      const nl = y === null ? null : { y: Math.round(y), w: r.chart.priceScale('right').width(), price: b.c, left: left !== null && left > 0 && live ? left : null, up: b.c >= (line ? prev : b.o) }
      setLab((o) => (o && nl && o.y === nl.y && o.w === nl.w && o.price === nl.price && o.left === nl.left && o.up === nl.up ? o : nl))
      const rect = box.current.getBoundingClientRect(), dpr = window.devicePixelRatio || 1
      const w = rect.width - r.chart.priceScale('right').width(), h = r.chart.panes()[0].getHeight()
      if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); c.style.width = `${w}px`; c.style.height = `${h}px` }
      const ctx = c.getContext('2d'); ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      drawShapes(ctx, w, h, r.chart, r.main, hideDraw ? [] : shapes, temp, dark, sel)
      if (!hideDraw) drawOverlay(ctx, w, h, r, ovRef.current, dark)
      if (sel >= 0 && shapes[sel] && !hideDraw) {
        const { X, Y } = makeXY(r.chart, r.main)
        const pts = shapes[sel].p.map((p) => [X(p), Y(p)]).filter(([a, bb]) => a !== null && bb !== null)
        if (pts.length) {
          const x = Math.min(Math.max(...pts.map((p) => p[0])), w - 300), yy = Math.min(...pts.map((p) => p[1]))
          setSelPos((o) => { const nx = Math.round(Math.max(4, x - 60)), ny = Math.round(Math.max(4, yy - 50)); return o && o.x === nx && o.y === ny ? o : { x: nx, y: ny } })
        } else setSelPos(null)
      } else setSelPos(null)
    }
    tick()
    const t = setInterval(tick, 1000)
    const r = ref.current
    let raf = 0
    const onMove = () => { if (!raf) raf = requestAnimationFrame(() => { raf = 0; tick() }) }
    r?.chart.timeScale().subscribeVisibleLogicalRangeChange(onMove)
    r?.chart.subscribeCrosshairMove(onMove)
    return () => { clearInterval(t); cancelAnimationFrame(raf); try { r?.chart.timeScale().unsubscribeVisibleLogicalRangeChange(onMove); r?.chart.unsubscribeCrosshairMove(onMove) } catch { /* chart gone */ } }
  }, [d, shapes, temp, hideDraw, frame, line, live, workspace, colours, ikey, sel, overlay]) // eslint-disable-line react-hooks/exhaustive-deps

  // drawing with mouse, pen or finger (pointer events), state kept in refs so no tap is lost between renders
  const st = useRef({})
  st.current = { tool, temp, shapes, magnet, sel, hideDraw, stay, lockAll }
  useEffect(() => {
    const el = box.current
    if (!el) return undefined
    const local = (e) => { const rc = el.getBoundingClientRect(); return [e.clientX - rc.left, e.clientY - rc.top, rc] }
    const at = (e) => {
      const r = ref.current
      if (!r || !r.bars?.length) return null
      const [x, y, rc] = local(e)
      if (y > r.chart.panes()[0].getHeight() || x > rc.width - r.chart.priceScale('right').width()) return null
      const lg = r.chart.timeScale().coordinateToLogical(x)
      let v = r.main.coordinateToPrice(y)
      if (lg === null || v === null) return null
      const i = Math.max(0, Math.min(r.bars.length - 1, Math.round(lg)))
      const f = Math.max(-0.5, Math.min(0.5, lg - i))
      if (st.current.magnet) { const b = r.bars[i]; v = [b.o, b.h, b.l, b.c].reduce((a, q) => (Math.abs(q - v) < Math.abs(a - v) ? q : a), b.c) }
      return { t: r.bars[i].t + (r.off || 0), f: +f.toFixed(3), v: +(+v).toFixed(2), i }
    }
    let drag = null
    const finish = (sh) => {
      const tl = st.current.tool
      setShapes(sh); setTemp(null)
      if (!st.current.stay || tl === 'text') setTool('cursor')
    }
    const down = (e) => {
      const { tool: tl, shapes: sh } = st.current
      const tp = st.current.temp?.done ? null : st.current.temp
      if (e.button !== undefined && e.button !== 0) return
      if (tl === 'cursor') {                                  // tap a drawing to select it
        const r = ref.current, c = cv.current
        if (!r || !c || st.current.hideDraw || st.current.lockAll) return
        const [x, y, rc] = local(e)
        const i = hitTest(x, y, rc.width - r.chart.priceScale('right').width(), r.chart, r.main, sh, c.getContext('2d'))
        setSel(i)
        return
      }
      const pt = at(e)
      if (!pt) return
      e.preventDefault(); e.stopPropagation()
      const need = TOOL[tl].need
      const P = { t: pt.t, f: pt.f, v: pt.v }
      if (need === -1) { drag = { k: tl, p: [P] }; setTemp(drag); el.setPointerCapture?.(e.pointerId); return }
      if (tl === 'text') { const [x, y] = local(e); setTextAt({ x, y, p: P }); return }
      if (need === 1) { finish([...sh, { k: tl, p: [P] }]); return }
      if (need === 0) {                                       // path / polyline: tap point after point; tap the last point again (or Enter) to finish
        const fx = tp?.fixed || []
        if (fx.length >= 2) {
          const last = fx[fx.length - 1]
          if (last.t === P.t && Math.abs(last.v - P.v) / Math.max(1, Math.abs(P.v)) < 0.004) { finish([...sh, { k: tl, p: fx }]); return }
        }
        setTemp({ k: tl, fixed: [...fx, P], p: [...fx, P] }); return
      }
      if (!tp) { setTemp({ k: tl, fixed: [P], p: [P], i0: pt.i }); return }
      const pts = [...tp.fixed, P]
      if (pts.length >= need) {
        if (tl === 'zoom') {                                   // not kept: shows the chosen candles
          const a = Math.min(tp.i0 ?? pt.i, pt.i), b = Math.max(tp.i0 ?? pt.i, pt.i)
          if (b > a) ref.current?.chart.timeScale().setVisibleLogicalRange({ from: a - 0.5, to: b + 0.5 })
          setTemp(null); setTool('cursor'); return
        }
        if (tl === 'ruler') { setTemp({ ...tp, fixed: pts, p: pts, k: 'measure', bars: Math.abs(pt.i - (tp.i0 ?? pt.i)), done: true }); return }
        finish([...sh, { k: tl, p: pts.slice(0, need), bars: Math.abs(pt.i - (tp.i0 ?? pt.i)) }])
      } else setTemp({ ...tp, fixed: pts, p: pts })
    }
    const move = (e) => {
      const { temp: tp, tool: tl } = st.current
      if (drag) { const pt = at(e); if (pt) { drag = { ...drag, p: [...drag.p, { t: pt.t, f: pt.f, v: pt.v }] }; setTemp(drag) } e.preventDefault(); e.stopPropagation(); return }
      if (!tp || tl === 'cursor' || !tp.fixed || tp.done) return
      const pt = at(e)
      if (pt) setTemp({ ...tp, p: [...tp.fixed, { t: pt.t, f: pt.f, v: pt.v }], ...(tl === 'ruler' ? { k: 'measure', bars: Math.abs(pt.i - (tp.i0 ?? pt.i)) } : {}) })
    }
    const upE = () => {
      if (!drag) return
      const done = drag; drag = null
      if (done.p.length > 1) finish([...st.current.shapes, done]); else { setTemp(null) }
    }
    el.addEventListener('pointerdown', down, true)
    el.addEventListener('pointermove', move, true)
    el.addEventListener('pointerup', upE, true)
    el.addEventListener('pointercancel', upE, true)
    return () => { el.removeEventListener('pointerdown', down, true); el.removeEventListener('pointermove', move, true); el.removeEventListener('pointerup', upE, true); el.removeEventListener('pointercancel', upE, true) }
  }, [sym, frame]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const k = (e) => {
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) return
      const { temp: tp, sel: sl, shapes: sh } = st.current
      if (e.key === 'Escape') { setTemp(null); setTool('cursor'); setSel(-1); setFly(null); setObjOpen(false); setTypeMenu(false) }
      if (e.key === 'Enter' && (tp?.k === 'path' || tp?.k === 'polyline') && tp.fixed?.length >= 2) { setShapes([...sh, { k: tp.k, p: tp.fixed }]); setTemp(null); setTool('cursor') }
      if ((e.key === 'Delete' || e.key === 'Backspace') && sl >= 0 && !sh[sl]?.lock) { setShapes(sh.filter((_, i) => i !== sl)); setSel(-1) }
    }
    window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k)
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const shot = () => {
    const c = ref.current?.chart.takeScreenshot(true)
    if (!c) return
    const a = document.createElement('a'); a.href = c.toDataURL('image/png'); a.download = `${sym.replace('US:', '')}_${frame}.png`; a.click()
  }
  const zoomBy = (k) => { const ts = ref.current?.chart.timeScale(); if (!ts) return; const bs = ts.options().barSpacing; ts.applyOptions({ barSpacing: Math.max(1, Math.min(60, bs * k)) }) }
  const scrollBy = (n) => { const ts = ref.current?.chart.timeScale(); if (!ts) return; ts.scrollToPosition(ts.scrollPosition() + n, true) }
  // tapping a pattern brings it into view: its first candle to a little past its projected lines
  const focusKey = overlay?.focus
  useEffect(() => {
    const r = ref.current
    if (!focusKey || !r?.days?.length) return
    const P = (overlay?.patterns || []).find((x) => patKey(x) === focusKey)
    const days = P?.draw?.days
    if (!days?.length) return
    const idx = (t) => { let lo = 0, hi = r.days.length - 1; while (lo < hi) { const m = (lo + hi) >> 1; if (r.days[m] < t) lo = m + 1; else hi = m } return lo }
    const a = idx(days[0]), b = r.days.length - 1
    const pad = Math.max(8, Math.round((b - a) * 0.15)) + (P.draw.ahead || 0) * (P.tf === 'W' && frame === '1D' ? 5 : 1)
    r.chart.timeScale().setVisibleLogicalRange({ from: Math.max(0, a - 6), to: b + pad })
  }, [focusKey, d]) // eslint-disable-line react-hooks/exhaustive-deps
  const resetView = () => { const r = ref.current; if (!r) return; r.chart.timeScale().resetTimeScale(); r.chart.priceScale('right').applyOptions({ autoScale: true }); setAuto(true) }
  const pickRange = (rg) => {
    setRangeK(rg[0])
    if (rg[1] !== frame) setFrame(rg[1])
    else if (ref.current) { ref.current.fitted = false; setD((x) => (x ? { ...x } : x)) }
  }
  const updSel = (patch) => { if (sel < 0 || !shapes[sel]) return; setShapes(shapes.map((x, i) => (i === sel ? { ...x, ...patch } : x))) }
  const last = d?.bars?.length ? { ...d.bars[d.bars.length - 1], prev: d.bars.length > 1 ? d.bars[d.bars.length - 2].c : d.prev } : null
  const Lg = leg || last
  const ch = Lg && ok(Lg.prev) ? Lg.c - Lg.prev : null
  const exch = isUSs(sym) ? (isIdx(sym) ? 'US index' : 'US') : isIdx(sym) ? 'NSE index' : 'NSE'
  const f2 = (v) => (ok(v) ? num(v, 2) : '—')
  const active = INDICATORS.filter((x) => ind[x.id] && x.id !== 'vol' && !(x.intraday && daily))
  const T = TOOL[tool]
  const hint = tool === 'cursor' ? null : T.need === -1 ? `${T.label} · ${T.how || 'drag on the chart'} · Esc to cancel`
    : T.need === 0 ? `${T.label} · ${T.how} · Esc to cancel`
      : temp && !temp.done ? `${T.label} · point ${(temp.fixed?.length || 0) + 1} of ${T.need} · Esc to cancel` : temp?.done ? `${T.label} · tap again to measure again · Esc to stop` : `${T.label} · ${T.how || 'tap the chart'} · Esc to cancel`
  const commitText = (t) => { if (t && textAt) setShapes([...shapes, { k: 'text', p: [textAt.p], text: t }]); setTextAt(null); setTool('cursor') }
  const group = TOOL_GROUPS.find((g) => g.key === fly)
  const flyTools = group ? group.tools.filter(([, label]) => !flyQ || label.toLowerCase().includes(flyQ.toLowerCase())) : []
  const sections = [...new Set(flyTools.map((t) => t[4]))]
  const usOpenNow = isUSs(sym)
  const shown = (k) => TOOL[k]?.icon
  return (
    <div className={`tv tx-chart ${expanded ? 'big' : ''}`} ref={wrap}>
      <div className="tv-bar tx-top">
        {head}
        <div className="tv-frames">{Object.entries(FRAME_LABEL).map(([k, l]) => <button key={k} className={frame === k ? 'on' : ''} onClick={() => { setRangeK(null); setFrame(k) }}>{l}</button>)}</div>
        <div className="tv-menu-wrap">
          <button className="tv-btn" title="Chart type" onClick={() => setTypeMenu(!typeMenu)}>
            {line ? <Ic d="M3 17l5-6 4 3 5-7 4 4" /> : <Ic><path d="M7 4v16M17 4v16" /><rect x="5" y="8" width="4" height="7" /><rect x="15" y="6" width="4" height="9" /></Ic>}<Ic s={11} d="M6 9l6 6 6-6" /></button>
          {typeMenu && (
            <div className="tv-menu" style={{ width: 170 }}>
              <label onClick={() => { setLine(false); saveJ('eql_term_line', false); setTypeMenu(false) }}><Ic><path d="M7 4v16M17 4v16" /><rect x="5" y="8" width="4" height="7" /><rect x="15" y="6" width="4" height="9" /></Ic>Candles{!line ? ' ✓' : ''}</label>
              <label onClick={() => { setLine(true); saveJ('eql_term_line', true); setTypeMenu(false) }}><Ic d="M3 17l5-6 4 3 5-7 4 4" />Line{line ? ' ✓' : ''}</label>
            </div>
          )}
        </div>
        <button className={`tv-btn ${picker ? 'on' : ''}`} onClick={() => setPicker(true)}><Ic d="M3 18l5-7 4 4 6-9M17 6h3v3" /> Indicators{active.length ? <span className="tx-count">{active.length}</span> : null}</button>
        {onAlert && <button className="tv-btn" onClick={onAlert} title="Price alert"><Ic d="M6 17h12l-1.5-2V11a4.5 4.5 0 0 0-9 0v4zM10 20h4" /> Alert</button>}
        <span className="tv-sep" />
        <button className="tv-btn" title="Undo" aria-label="Undo" onClick={doUndo} disabled={!undo.length}><Ic d="M9 14L4 9l5-5M4 9h11a5 5 0 0 1 0 10h-3" /></button>
        <button className="tv-btn" title="Redo" aria-label="Redo" onClick={doRedo} disabled={!redo.length}><Ic d="M15 14l5-5-5-5M20 9H9a5 5 0 0 0 0 10h3" /></button>
        <span className="grow" />
        {status}
        <button className="tv-btn" title="Fit all candles" onClick={() => ref.current?.chart.timeScale().fitContent()}><Ic d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" /></button>
        <button className="tv-btn" title="Save a picture of the chart" onClick={shot}><Ic><rect x="3" y="7" width="18" height="13" rx="2" /><circle cx="12" cy="13.5" r="3.5" /><path d="M8 7l2-3h4l2 3" /></Ic></button>
        <button className={`tv-btn ${expanded ? 'on' : ''}`} title={expanded ? 'Normal size' : 'Full screen'} onClick={() => setExpanded(!expanded)}><Ic d={expanded ? 'M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5' : 'M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5M9 9l-4-4M15 9l4-4M9 15l-4 4M15 15l4 4'} /></button>
      </div>
      <div className="tv-body tx-body">
        <nav className="tx-rail" aria-label="Drawing tools">
          <RB label="Crosshair · tap a drawing to select it" on={tool === 'cursor'} cls="cross" onClick={() => pickTool('cursor')}><Ic><circle cx="12" cy="12" r="6" /><path d="M12 2v5M12 17v5M2 12h5M17 12h5" /></Ic></RB>
          <i className="tx-rsep" />
          {TOOL_GROUPS.map((g) => {
            const cur = TOOL[lastOf[g.key]] || TOOL[g.tools[0][0]]
            const on = TOOL[tool]?.group === g.key
            const many = g.tools.length > 1
            return (
              <RB key={g.key} label={many ? g.label : cur.label} on={on || fly === g.key} onClick={() => (many ? setFly(fly === g.key ? null : g.key) : pickTool(cur.k))}>
                <svg viewBox="0 0 24 24" className="tv-ic" aria-hidden="true">{(on ? TOOL[tool] : cur).icon}</svg>{many && <span className="tx-chev">›</span>}
              </RB>
            )
          })}
          <i className="tx-rsep" />
          <RB label="Ruler: measure between two points (not kept)" on={tool === 'ruler'} onClick={() => pickTool(tool === 'ruler' ? 'cursor' : 'ruler')}><Ic><rect x="3" y="8" width="18" height="8" rx="1.5" /><path d="M7 8v3M11 8v4M15 8v3M19 8v3" /></Ic></RB>
          <RB label="Zoom into an area: tap the first and last candle" on={tool === 'zoom'} onClick={() => pickTool(tool === 'zoom' ? 'cursor' : 'zoom')}><Ic><path d="M4 8V4h4M20 8V4h-4M4 16v4h4" /><circle cx="14" cy="14" r="4" /><path d="M20 20l-3-3" /></Ic></RB>
          <RB label={magnet ? 'Magnet on: points snap to the candle open, high, low or close' : 'Magnet off'} on={magnet} onClick={() => { setMagnet(!magnet); saveJ('eql_magnet', !magnet) }}><Ic d="M6 4v8a6 6 0 0 0 12 0V4h-4v8a2 2 0 0 1-4 0V4zM6 8h4M14 8h4" /></RB>
          <RB label={stay ? 'Keep drawing: on (the tool stays picked)' : 'Keep drawing: off'} on={stay} onClick={() => { setStay(!stay); saveJ('eql_draw_stay', !stay) }}><Ic><path d="M4 20l4-1 10-10-3-3L5 16zM14 7l3 3" /><circle cx="19" cy="19" r="2" /></Ic></RB>
          <RB label={lockAll ? 'Drawings locked: tap to unlock' : 'Lock all drawings'} on={lockAll} onClick={() => { setLockAll(!lockAll); setSel(-1) }}><Ic><rect x="5" y="11" width="14" height="9" rx="2" /><path d={lockAll ? 'M8 11V8a4 4 0 0 1 8 0v3' : 'M8 11V8a4 4 0 0 1 7.5-2'} /></Ic></RB>
          <RB label={hideDraw ? 'Show drawings' : 'Hide drawings'} on={hideDraw} onClick={() => setHideDraw(!hideDraw)}><Ic><path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6S2 12 2 12z" /><circle cx="12" cy="12" r="2.5" />{hideDraw && <path d="M4 4l16 16" />}</Ic></RB>
          <RB label="Indicators" on={picker} cls="fx" onClick={() => setPicker(true)}><span>fx</span></RB>
          {pins.length > 0 && <i className="tx-rsep" />}
          {pins.filter((k) => TOOL[k]).map((k) => <RB key={k} label={`Pinned: ${TOOL[k].label}`} on={tool === k} onClick={() => pickTool(k)}><svg viewBox="0 0 24 24" className="tv-ic" aria-hidden="true">{shown(k)}</svg></RB>)}
          <span className="grow" />
          <div className="tx-rel">
            <RB label={`Drawings on this chart (${shapes.length})`} on={objOpen} onClick={() => setObjOpen(!objOpen)}><Ic d="M12 3l9 5-9 5-9-5zM3 13l9 5 9-5" />{shapes.length > 0 && <b className="tx-badge">{shapes.length}</b>}</RB>
          </div>
          <RB label={sel >= 0 ? 'Delete the selected drawing' : 'Remove all drawings on this symbol'} cls="bad" dis={!shapes.length} onClick={() => {
            if (sel >= 0) { if (!shapes[sel]?.lock) { setShapes(shapes.filter((_, i) => i !== sel)); setSel(-1) } }
            else if (shapes.length && window.confirm?.('Remove every drawing on this symbol? Locked ones stay.') !== false) setShapes(shapes.filter((x) => x.lock))
          }}><Ic d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13" /></RB>
        </nav>
        <div className="tv-wrap" style={{ cursor: tool === 'cursor' ? 'default' : 'crosshair', touchAction: tool === 'cursor' ? 'auto' : 'none' }} onClick={() => { if (fly && !flyPin) setFly(null); if (typeMenu) setTypeMenu(false) }}>
          <div ref={box} className={`tv-chart ${expanded ? 'big' : ''}`} />
          <canvas ref={cv} className="tv-draw" />
          {textAt && (
            <input className="tv-textin" autoFocus placeholder="Type, then Enter" style={{ left: textAt.x, top: textAt.y - 14 }}
              onKeyDown={(e) => { if (e.key === 'Enter') commitText(e.currentTarget.value.trim()); if (e.key === 'Escape') { setTextAt(null); setTool('cursor') } }}
              onBlur={(e) => commitText(e.currentTarget.value.trim())} />
          )}
          {lab && (
            <div className="tv-last" style={{ top: lab.y - (lab.left ? 17 : 10), width: lab.w, background: lab.up ? up : down, color: dark ? '#101012' : '#fff' }}>
              <b>{num(lab.price, 2)}</b>{lab.left ? <span>{mmss(lab.left)}</span> : null}
            </div>
          )}
          <div className="tv-legend">
            <div className="t1"><b>{US_NAMES[sym] || name || sym.replace('US:', '')}</b> · {FRAME_LABEL[frame]} · {exch}</div>
            {Lg && <div className="t2">O<span style={{ color: Lg.c >= Lg.o ? up : down }}>{f2(Lg.o)}</span> H<span style={{ color: Lg.c >= Lg.o ? up : down }}>{f2(Lg.h)}</span> L<span style={{ color: Lg.c >= Lg.o ? up : down }}>{f2(Lg.l)}</span> C<span style={{ color: Lg.c >= Lg.o ? up : down }}>{f2(Lg.c)}</span>
              {ok(ch) && <span style={{ color: ch >= 0 ? up : down }}> {signed(ch, 2)} ({signed((ch / Lg.prev) * 100, 2, '%')})</span>}
              {Lg.v > 0 && ind.vol && <span className="muted"> · Vol {big(Lg.v)}</span>}</div>}
            {active.length > 0 && <div className="t3">{active.map((x) => <span key={x.id} className="tv-ichip" style={{ color: x.lines.length ? indicatorColour(x, 0) : 'var(--muted)' }}>{x.short}<button onClick={() => toggleInd(x.id)} title={`Remove ${x.name}`}>✕</button></span>)}</div>}
            {hint && <div className="t4">{hint}{(tool === 'path' || tool === 'polyline') && temp?.fixed?.length >= 2 && <button className="tv-done" onClick={() => { setShapes([...shapes, { k: tool, p: temp.fixed }]); setTemp(null); if (!stay) setTool('cursor') }}>Done</button>}</div>}
          </div>
          {selPos && sel >= 0 && shapes[sel] && tool === 'cursor' && (
            <div className="tx-seltb" style={{ left: selPos.x, top: selPos.y }} onPointerDown={(e) => e.stopPropagation()}>
              {COLOURS.map((c) => <button key={c} aria-label={`Colour ${c}`} className={(shapes[sel].c || DRAW_C) === c ? 'on' : ''} onClick={() => updSel({ c })}><i style={{ background: c }} /></button>)}
              <span className="tv-sep" />
              {[1.2, 2, 3].map((w) => <button key={w} aria-label={`Line width ${w}`} className={(shapes[sel].w || 1.6) === w ? 'on' : ''} onClick={() => updSel({ w })}><i className="ln" style={{ height: w }} /></button>)}
              <span className="tv-sep" />
              <button aria-label={shapes[sel].lock ? 'Unlock' : 'Lock'} title={shapes[sel].lock ? 'Unlock' : 'Lock'} onClick={() => updSel({ lock: !shapes[sel].lock })}>{shapes[sel].lock ? '🔒' : '🔓'}</button>
              <button aria-label="Delete drawing" title="Delete" className="bad" disabled={shapes[sel].lock} onClick={() => { setShapes(shapes.filter((_, i) => i !== sel)); setSel(-1) }}><Ic s={15} d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13" /></button>
            </div>
          )}
            {objOpen && (
            <div className="tx-pop tx-objs">
              <div className="tx-pop-h"><b>Drawings on {sym.replace('US:', '')}</b><button className="tx-x" aria-label="Close" onClick={() => setObjOpen(false)}>✕</button></div>
              {!shapes.length ? <div className="small muted" style={{ padding: '6px 10px 10px' }}>No drawings yet.</div> : shapes.map((x, i) => (
                <div key={i} className={`tx-obj ${sel === i ? 'on' : ''}`}>
                  <button onClick={() => { setSel(i); setLockAll(false) }}><svg viewBox="0 0 24 24" className="tv-ic" style={{ color: x.c || DRAW_C }} aria-hidden="true">{TOOL[x.k]?.icon}</svg>{TOOL[x.k]?.label || x.k}{x.text ? `: ${x.text}` : ''}</button>
                  <button title={x.lock ? 'Unlock' : 'Lock'} onClick={() => setShapes(shapes.map((y, j) => (j === i ? { ...y, lock: !y.lock } : y)))}>{x.lock ? '🔒' : '🔓'}</button>
                  <button title="Delete" disabled={x.lock} onClick={() => { setShapes(shapes.filter((_, j) => j !== i)); setSel(-1) }}>✕</button>
                </div>
              ))}
            </div>
          )}
          <div className="tx-zoom">
            <button aria-label="Zoom in" title="Zoom in" onClick={() => zoomBy(1.3)}><Ic s={16}><circle cx="11" cy="11" r="6" /><path d="M20 20l-4.5-4.5M8.5 11h5M11 8.5v5" /></Ic></button>
            <button aria-label="Zoom out" title="Zoom out" onClick={() => zoomBy(1 / 1.3)}><Ic s={16}><circle cx="11" cy="11" r="6" /><path d="M20 20l-4.5-4.5M8.5 11h5" /></Ic></button>
            <button aria-label="Reset view" title="Reset view" onClick={resetView}><Ic s={16} d="M4 12h16M4 8v8M20 8v8" /></button>
            <button aria-label="Scroll left" title="Scroll left" onClick={() => scrollBy(-15)}><Ic s={16} d="M15 6l-6 6 6 6" /></button>
            <button aria-label="Scroll right" title="Scroll right" onClick={() => scrollBy(15)}><Ic s={16} d="M9 6l6 6-6 6" /></button>
          </div>
          {group && (
            <section className="tx-fly" aria-label={group.label} onClick={(e) => e.stopPropagation()}>
              <div className="tx-fly-h">
                <div><b>{group.label}</b><small>{group.tools.length} tools · ★ pins a tool to the rail</small></div>
                <button aria-label="Keep this panel open" title={flyPin ? 'Stays open after picking a tool' : 'Closes after picking a tool'} className={flyPin ? 'on' : ''} onClick={() => { setFlyPin(!flyPin); saveJ('eql_fly_pin', !flyPin) }}><Ic s={15} d="M9 4h6l-1 6 3 3H7l3-3zM12 13v7" /></button>
                <button aria-label="Close" onClick={() => setFly(null)}><Ic s={15} d="M6 6l12 12M18 6L6 18" /></button>
              </div>
              {group.tools.length > 6 && <label className="tx-fly-q"><Ic s={14}><circle cx="11" cy="11" r="6" /><path d="M20 20l-4.5-4.5" /></Ic><input value={flyQ} onChange={(e) => setFlyQ(e.target.value)} placeholder="Find a tool" /></label>}
              <div className="tx-fly-b">
                {sections.map((sec) => (
                  <div key={sec}>
                    <div className="tx-fly-s">{sec}</div>
                    <div className="tx-tiles">
                      {flyTools.filter((t) => t[4] === sec).map(([k, label, , icon]) => (
                        <div key={k} className={`tx-tile ${tool === k ? 'on' : ''}`} onMouseEnter={() => setHover(k)} onMouseLeave={() => setHover(null)}>
                          <button className="pick" onClick={() => pickTool(k)}><svg viewBox="0 0 24 24" className="tv-ic" aria-hidden="true">{icon}</svg><span>{label}</span></button>
                          <button className={`star ${pins.includes(k) ? 'on' : ''}`} aria-label={pins.includes(k) ? `Unpin ${label}` : `Pin ${label} to the rail`} onClick={() => togglePin(k)}>★</button>
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
                {!flyTools.length && <div className="small muted" style={{ padding: 8 }}>No tool matches.</div>}
              </div>
              <div className="tx-fly-f">{hover ? `${TOOL[hover].label} · ${TOOL[hover].how}` : 'Point at a tool to see how it is placed'}</div>
            </section>
          )}
        </div>
      </div>
      <div className="tx-bottom">
        {RANGES.map((rg) => <button key={rg[0]} className={rangeK === rg[0] ? 'on' : ''} onClick={() => pickRange(rg)}>{rg[0]}</button>)}
        <span className="tv-sep" />
        <span className="small muted tx-src">{err ? <span style={{ color: 'var(--bad)' }}>{err}</span> : d ? <span className="src-note">{`${d.source} · ${d.yahoo}${pivotCaption(d)}${ind.vwap && !daily ? ' · VWAP from these candles' : ''}${ind.ichimoku ? ' · Ichimoku spans are not drawn beyond the last candle' : ''}`}</span> : 'Loading candles…'}</span>
        <span className="grow" />
        <span className={`tx-mkt ${live ? 'on' : ''}`}><i />{usOpenNow ? (live ? 'US open' : 'US closed') : live ? 'NSE open' : 'NSE closed'}</span>
        <Clock us={usOpenNow} />
        <button className={scale === 'pct' ? 'on' : ''} title="Percent scale" onClick={() => setScale(scale === 'pct' ? 'normal' : 'pct')}>%</button>
        <button className={scale === 'log' ? 'on' : ''} title="Log scale" onClick={() => setScale(scale === 'log' ? 'normal' : 'log')}>Log</button>
        <button className={auto ? 'on' : ''} title="Fit prices to the visible candles" onClick={() => { ref.current?.chart.priceScale('right').applyOptions({ autoScale: true }); setAuto(true) }}>Auto</button>
      </div>
      {picker && <IndicatorPicker on={ind} onToggle={toggleInd} onClose={() => setPicker(false)} intraday={!daily} />}
    </div>
  )
}

// ---------------------------------------------------------------- stats strip above the chart (replaces the side panel)
function Stats({ sym, q, t, y, list }) {
  const cur = isUSs(sym) ? '$' : isIdx(sym) ? '' : '₹'
  const items = q ? [
    ['Open', px(q.open, cur)], ['High', px(q.high, cur)], ['Low', px(q.low, cur)], ['Prev close', px(q.prev, cur)], ['VWAP', px(q.vwap, cur)],
    ['Circuit', ok(q.lower_circuit) ? `${num(q.lower_circuit, 2)} – ${num(q.upper_circuit, 2)}` : '—'],
    ['52W range', ok(q.wk_low) ? `${num(q.wk_low, 2)} – ${num(q.wk_high, 2)}` : '—'],
    ['Volume', big(t?.volume)], ['Value', ok(t?.value_cr) ? `₹${num(t.value_cr, 2)} Cr` : '—'],
    ['Delivery', ok(t?.delivery_pct) ? `${num(t.delivery_pct, 1)}%` : '—'], ['P/E', ok(q.pe) ? num(q.pe, 1) : '—'],
  ] : y ? (() => {
    const today = y.bars.filter((b) => new Date((b.t + y.offset) * 1000).toISOString().slice(0, 10) === new Date((y.bars[y.bars.length - 1].t + y.offset) * 1000).toISOString().slice(0, 10))
    return [['Open', px(today[0]?.o, cur)], ['High', px(today.length ? Math.max(...today.map((b) => b.h)) : null, cur)], ['Low', px(today.length ? Math.min(...today.map((b) => b.l)) : null, cur)], ['Prev close', px(y.prev, cur)]]
  })() : []
  if (!items.length) return list ? <div className="small muted tx-pad">Loading prices…</div> : null
  if (list) return <div className="tx-pad">{items.map(([k, v]) => <div key={k} className="term-r"><span>{k}</span><b>{v}</b></div>)}<div className="small muted src-note" style={{ marginTop: 6 }}>{q ? 'NSE quote' : 'Yahoo candles (today)'}</div></div>
  return <div className="tv-stats">{items.map(([k, v]) => <div key={k}><span>{k}</span><b>{v}</b></div>)}</div>
}

function Depth({ t, q }) {
  const dep = t?.depth
  if (!dep) return <div className="small muted">{t ? 'NSE shows no order book now (market closed or pre-open).' : 'Market depth is shown for NSE stocks.'}</div>
  if (!dep.ok) return <div className="small" style={{ color: 'var(--warn)' }}>Left out: {dep.why}</div>
  const maxQ = Math.max(1, ...dep.bids.map((b) => b.qty || 0), ...dep.asks.map((a) => a.qty || 0))
  return (
    <div className="term-depth-wrap">
      <div className="term-depth">
        <div className="hd"><span>Bid qty</span><span>Bid</span><span>Ask</span><span>Ask qty</span></div>
        {Array.from({ length: Math.max(dep.bids.length, dep.asks.length) }).map((_, i) => {
          const b = dep.bids[i], a = dep.asks[i]
          return (
            <div key={i} className="ln">
              <span className="q b"><i style={{ width: `${((b?.qty || 0) / maxQ) * 100}%` }} />{b ? num(b.qty) : ''}</span>
              <span style={{ color: 'var(--good)' }}>{b ? num(b.price, 2) : ''}</span>
              <span style={{ color: 'var(--bad)' }}>{a ? num(a.price, 2) : ''}</span>
              <span className="q a"><i style={{ width: `${((a?.qty || 0) / maxQ) * 100}%` }} />{a ? num(a.qty) : ''}</span>
            </div>
          )
        })}
      </div>
      {ok(dep.total_buy) && ok(dep.total_sell) && (
        <div className="term-press">
          <div><i style={{ width: `${(dep.total_buy / (dep.total_buy + dep.total_sell)) * 100}%` }} /></div>
          <span className="small"><b style={{ color: 'var(--good)' }}>{big(dep.total_buy)}</b> pending to buy ({num((dep.total_buy / (dep.total_buy + dep.total_sell)) * 100, 1)}%) · <b style={{ color: 'var(--bad)' }}>{big(dep.total_sell)}</b> pending to sell</span>
        </div>
      )}
      <div className="small muted src-note" style={{ marginTop: 6 }}>NSE order book{q?.time ? ` · as of ${q.time}` : ''}</div>
    </div>
  )
}

// ---------------------------------------------------------------- bottom: option chain / futures
function Chain({ sym, live, noFutures }) {
  const [d, setD] = useState(null)
  const [exp, setExp] = useState('')
  const [width, setWidth] = useState(10)
  usePoll(() => api(`/api/term/fno/${encodeURIComponent(sym)}${exp ? `?expiry=${encodeURIComponent(exp)}` : ''}`).then(setD).catch(() => {}), live ? 15000 : 120000, [sym, exp, live])
  if (!d) return <div className="small muted">Loading option chain…</div>
  const c = d.chain
  if (!c) return <div className="small" style={{ color: 'var(--bad)' }}>Option chain not available: {d.sources?.[0]?.error}</div>
  const i = c.rows.findIndex((r) => r.strike === c.atm)
  const rows = i < 0 ? c.rows : c.rows.slice(Math.max(0, i - width), i + width + 1)
  const maxOi = Math.max(1, ...rows.map((r) => Math.max(r.ce_oi || 0, r.pe_oi || 0)))
  const f = (v, d2 = 0) => (ok(v) ? num(v, d2) : '—')
  return (
    <div>
      <div className="row wrapflex" style={{ gap: 8, marginBottom: 8 }}>
        <select value={c.expiry || ''} onChange={(e) => setExp(e.target.value)}>{(c.expiries || []).map((e) => <option key={e} value={e}>{e}</option>)}</select>
        <select value={width} onChange={(e) => setWidth(+e.target.value)}>{[5, 10, 15, 25].map((w) => <option key={w} value={w}>±{w} strikes</option>)}</select>
        <span className="chip">Spot <b>{f(c.spot, 2)}</b></span>
        <span className="chip" title="put OI ÷ call OI, worked out from NSE's open interest">PCR <b>{f(c.pcr, 2)}</b></span>
        <span className="chip" title="strike where option buyers' total value is smallest, worked out from NSE's open interest">Max pain <b>{f(c.max_pain)}</b></span>
        {ok(c.straddle) && <span className="chip ipo-on" title="ATM Call + ATM Put premium">ATM Straddle <b>{num(c.straddle, 2)}</b>{ok(c.expected_move_pct) ? ` · ±${num(c.expected_move_pct, 2)}%` : ''}</span>}
        <span className="chip">Call OI <b>{big(c.ce_oi)}</b></span><span className="chip">Put OI <b>{big(c.pe_oi)}</b></span>
        <span className="small muted">{c.time ? `as of ${c.time}` : ''}<span className="src-note"> · NSE</span></span>
      </div>
      {isIdx(sym) && expDay(c.expiry) === istDay() && istDay() >= NEW_TIMES && (() => {
        const d = ist(), m = d.getHours() * 60 + d.getMinutes()
        return <div className="small" style={{ color: 'var(--warn)', marginBottom: 8 }}>{m >= 930 ? 'Expired today: this contract stopped trading at 3:30 PM. Other expiries trade until 3:45 PM.' : 'Expiry today: this contract stops trading at 3:30 PM (other expiries trade until 3:45 PM). It settles at the index\'s average price from 3:00 to 3:30 PM.'}</div>
      })()}
      <div className="term-oc-grid">
      <div className="tbl-wrap"><table className="tbl term-oc"><thead><tr>
        <th>Call OI</th><th>Chg OI</th><th>IV</th><th>Vol</th><th>LTP</th><th className="k">Strike</th><th>LTP</th><th>Vol</th><th>IV</th><th>Chg OI</th><th>Put OI</th>
      </tr></thead><tbody>
        {rows.map((r) => {
          const itmC = ok(c.spot) && r.strike < c.spot, itmP = ok(c.spot) && r.strike > c.spot
          return (
            <tr key={r.strike} className={r.strike === c.atm ? 'atm' : ''}>
              <td className={itmC ? 'itm' : ''}><div className="oi c"><i style={{ width: `${((r.ce_oi || 0) / maxOi) * 100}%` }} /><span>{big(r.ce_oi)}</span></div></td>
              <td className={itmC ? 'itm' : ''} style={{ color: tone(r.ce_oi_chg) }}>{big(r.ce_oi_chg)}</td>
              <td className={itmC ? 'itm' : ''}>{f(r.ce_iv, 1)}</td><td className={itmC ? 'itm' : ''}>{big(r.ce_vol)}</td>
              <td className={itmC ? 'itm' : ''}><b>{f(r.ce_ltp, 2)}</b></td>
              <td className="k"><b>{num(r.strike)}</b></td>
              <td className={itmP ? 'itm' : ''}><b>{f(r.pe_ltp, 2)}</b></td><td className={itmP ? 'itm' : ''}>{big(r.pe_vol)}</td>
              <td className={itmP ? 'itm' : ''}>{f(r.pe_iv, 1)}</td>
              <td className={itmP ? 'itm' : ''} style={{ color: tone(r.pe_oi_chg) }}>{big(r.pe_oi_chg)}</td>
              <td className={itmP ? 'itm' : ''}><div className="oi p"><i style={{ width: `${((r.pe_oi || 0) / maxOi) * 100}%` }} /><span>{big(r.pe_oi)}</span></div></td>
            </tr>
          )
        })}
      </tbody></table></div>
      {rows.length > 0 && (
        <div className="term-oc-charts">
          <div className="tile">
            <div className="k" style={{ marginBottom: 6 }}>OI Change by Strike (Call vs Put)</div>
            <ResponsiveContainer width="100%" height={180}>
              <BarChart data={rows.map((r) => ({ k: r.strike, call: r.ce_oi_chg || 0, put: r.pe_oi_chg || 0 }))}>
                <CartesianGrid stroke="var(--grid)" strokeDasharray="3 3" />
                <XAxis dataKey="k" stroke="var(--muted)" fontSize={10} />
                <YAxis stroke="var(--muted)" fontSize={10} width={42} />
                <Tooltip contentStyle={{ background: 'var(--card)', border: '1px solid var(--line)', borderRadius: 8, fontSize: 12 }} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar isAnimationActive={false} dataKey="put" name="Put OI Chg" fill="var(--chart-oi-a)" radius={[3, 3, 0, 0]} />
                <Bar isAnimationActive={false} dataKey="call" name="Call OI Chg" fill="var(--chart-oi-b)" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="tile" style={{ marginTop: 10 }}>
            <div className="k" style={{ marginBottom: 6 }}>Implied Volatility Skew (%)</div>
            <ResponsiveContainer width="100%" height={150}>
              <LineChart data={rows.filter((r) => ok(r.ce_iv) || ok(r.pe_iv)).map((r) => ({ k: r.strike, ce_iv: r.ce_iv, pe_iv: r.pe_iv }))}>
                <CartesianGrid stroke="var(--grid)" strokeDasharray="3 3" />
                <XAxis dataKey="k" stroke="var(--muted)" fontSize={10} />
                <YAxis stroke="var(--muted)" fontSize={10} width={34} />
                <Tooltip contentStyle={{ background: 'var(--card)', border: '1px solid var(--line)', borderRadius: 8, fontSize: 12 }} />
                <Line isAnimationActive={false} type="monotone" dataKey="ce_iv" name="Call IV" stroke="var(--chart-iv-a)" strokeWidth={2} dot={false} />
                <Line isAnimationActive={false} type="monotone" dataKey="pe_iv" name="Put IV" stroke="var(--chart-iv-b)" strokeWidth={2} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}
      </div>
      <div className="small muted" style={{ marginTop: 6 }}>Shaded = in the money. OI = open interest (contracts as NSE reports them). PCR, straddle and max pain are worked out from NSE's open interest.</div>
      {!noFutures && <Futures d={d.deriv} err={d.sources?.[1]?.error} />}
    </div>
  )
}

function Futures({ d, err }) {
  if (!d) return <div className="small" style={{ color: 'var(--bad)', marginTop: 10 }}>Futures not available{err ? `: ${err}` : ''}</div>
  if (!d.futures.length) return null
  return (
    <div style={{ marginTop: 12 }}>
      <h3>Futures</h3>
      <div className="tbl-wrap"><table className="tbl"><thead><tr><th style={{ textAlign: 'left' }}>Expiry</th><th>Price</th><th>Change</th><th>Basis vs spot</th><th>OI</th><th>OI change</th><th>Contracts</th></tr></thead><tbody>
        {d.futures.map((f) => (
          <tr key={f.expiry}><td style={{ textAlign: 'left' }}>{f.expiry}</td><td><b>{px(f.ltp)}</b></td><td style={{ color: tone(f.change) }}>{signed(f.change, 2)} ({signed(f.pchange, 2, '%')})</td>
            <td style={{ color: tone(f.basis) }}>{signed(f.basis, 2)}</td><td>{big(f.oi)}</td><td style={{ color: tone(f.oi_change) }}>{big(f.oi_change)}</td><td>{big(f.volume)}</td></tr>
        ))}
      </tbody></table></div>
      <div className="small muted" style={{ marginTop: 4 }}>Basis = futures price − spot ({px(d.spot)}){d.time ? ` · as of ${d.time}` : ''}<span className="src-note"> · NSE</span></div>
    </div>
  )
}

// ---------------------------------------------------------------- alerts (this browser)
const LA = 'eql_term_alerts'
const loadA = () => { try { return JSON.parse(localStorage.getItem(LA)) || [] } catch { return [] } }
function Alerts({ sym, head, alerts, setAlerts }) {
  const [p, setP] = useState('')
  const [tg, setTg] = useState(true)
  const add = async (dir) => {
    const v = parseFloat(p)
    if (!v) return
    const item = { id: Date.now(), sym, dir, price: v, telegram: tg }
    setAlerts([...alerts, item])
    setP('')
    try {
      const r = await api('/api/alerts/price', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ sym, dir, price: v, telegram: tg }) })
      if (r?.items) setAlerts(r.items)
    } catch { /* offline / member */ }
  }
  const drop = async (id) => {
    setAlerts(alerts.filter((x) => x.id !== id))
    try { await api(`/api/alerts/price/${id}`, { method: 'DELETE' }) } catch { /* ignore */ }
  }
  return (
    <div>
      <div className="row wrapflex" style={{ gap: 8 }}>
        <input type="number" placeholder={ok(head?.ltp) ? `e.g. ${num(head.ltp, 0)}` : 'price'} value={p} onChange={(e) => setP(e.target.value)} style={{ width: 140 }} />
        <button className="btn small" onClick={() => add('above')}>Alert when {sym} goes above</button>
        <button className="btn small" onClick={() => add('below')}>…goes below</button>
        <label className="row small muted" style={{ gap: 5, cursor: 'pointer' }}><input type="checkbox" checked={tg} onChange={(e) => setTg(e.target.checked)} /> Notify via Telegram even when closed</label>
      </div>
      <div style={{ marginTop: 10 }}>
        {alerts.length === 0 ? <div className="small muted">No alerts. Active price alerts sound here and dispatch via Telegram (when enabled in Settings).</div>
          : alerts.map((a) => (
            <div key={a.id} className="term-r"><span>{a.sym} {a.dir} {num(a.price, 2)}{a.telegram ? ' · 📨' : ''}{a.hit ? ` · hit ${a.hit}` : ''}</span><button className="chip" onClick={() => drop(a.id)}>remove</button></div>
          ))}
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- page: chart in the middle, drawing rail on the left, panels on the right
const PANELS = [
  ['watch', 'Watchlist', 'M12 4l2.4 4.9 5.4.8-3.9 3.8.9 5.4L12 16.4 7.2 18.9l.9-5.4L4.2 9.7l5.4-.8z', 1],
  ['ai', 'Lens AI', 'M5 18l-1 3 3-1a9 9 0 1 0-2-2zM12 8l1 2.5 2.5 1-2.5 1L12 15l-1-2.5-2.5-1 2.5-1z', 1],
  ['scanner', 'Scanner', 'M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3M9 12a3 3 0 1 0 6 0 3 3 0 1 0-6 0', 2],
  ['candles', 'Candles', 'M8 4v16M16 4v16M6 8h4v7H6zM14 7h4v8h-4z', 2],
  ['pattern', 'Pattern', 'M3 17l5-8 4 5 5-9 4 6', 2],
  ['levels', 'Levels', 'M3 7h18M3 12h18M3 17h18', 2],
  ['gaps', 'Gaps', 'M4 7h6M14 17h6M14 7a3 3 0 1 0 6 0 3 3 0 1 0-6 0M4 17a3 3 0 1 0 6 0 3 3 0 1 0-6 0', 2],
  ['flow', 'Flow', 'M5 4v16M9 7h10M9 11h7M9 15h9M9 19h4', 2],
  ['events', 'Events', 'M4 5h16v15H4zM4 10h16M9 3v4M15 3v4', 2],
  ['alerts', 'Alerts', 'M6 17h12l-1.5-2V11a4.5 4.5 0 0 0-9 0v4zM10 20h4', 3],
  ['notes', 'Notes', 'M5 4h14v12l-4 4H5zM15 20v-4h4M8 9h8M8 13h5', 3],
  ['oflow', 'Order flow', 'M4 20V10M8 20V4M12 20v-8M16 20V7M20 20v-5', 4],
  ['chain', 'Chain', 'M4 6h16M4 12h16M4 18h16M12 3v18', 4],
  ['futures', 'Futures', 'M4 17l5-5 4 3 7-8M15 7h5v5', 4],
  ['depth', 'Depth', 'M4 6h9M4 10h12M4 14h7M4 18h10M18 6v12', 4],
  ['data', 'Data', 'M4 4h16v16H4zM4 10h16M10 10v10', 4],
]
// panels whose items sit side by side in the wide drawer under the chart
const COLS = new Set(['candles', 'pattern', 'gaps', 'flow', 'events', 'data', 'alerts'])
const istToday = () => { const d = new Date(new Date().toLocaleString('en-US', { timeZone: 'Asia/Kolkata' })); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` }

function FuturesPanel({ sym, live }) {
  const [d, setD] = useState(null)
  usePoll(() => api(`/api/term/fno/${encodeURIComponent(sym)}`).then(setD).catch(() => {}), live ? 15000 : 120000, [sym, live])
  if (!d) return <div className="small muted tx-pad">Loading futures…</div>
  return <div className="tx-pad"><Futures d={d.deriv} err={d.sources?.[1]?.error} /></div>
}

function SymbolPicker({ sym, head, cur, watch, addSym, add, setAdd, addErr, setSym, wq, mk }) {
  const [open, setOpen] = useState(false)
  const box = useRef()
  useEffect(() => {
    if (!open) return undefined
    const off = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false) }
    document.addEventListener('pointerdown', off); return () => document.removeEventListener('pointerdown', off)
  }, [open])
  const q = add.trim().toUpperCase()
  const list = watch.filter((w) => !q || w.replace('US:', '').includes(q))
  return (
    <div className="tx-sym" ref={box}>
      <button className="tx-sym-btn" onClick={() => setOpen(!open)} aria-label="Search symbol">
        <svg viewBox="0 0 24 24" className="tv-ic" aria-hidden="true"><circle cx="11" cy="11" r="6" /><path d="M20 20l-4.5-4.5" /></svg>
        <b>{sym.replace('US:', '')}</b>
        <span className="tx-tag">{isUSs(sym) ? (isIdx(sym) ? 'US index' : 'US') : isIdx(sym) ? 'Index' : head?.fno ? 'NSE · F&O' : 'NSE'}</span>
      </button>
      {head && ok(head.ltp) && <span className="tx-px"><b>{cur}{num(head.ltp, 2)}</b><span style={{ color: tone(head.change) }}>{signed(head.change, 2)} ({signed(head.pchange, 2, '%')})</span></span>}
      {open && (
        <div className="tx-pop">
          <div className="row" style={{ gap: 6, padding: 8 }}>
            <input autoFocus value={add} onChange={(e) => setAdd(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') { addSym(); setOpen(false) } }} placeholder={mk === 'US' ? 'Type a symbol: MSFT, AMD…' : 'Type a symbol: TCS, NIFTY…'} style={{ flex: 1, minWidth: 0 }} />
            <button className="btn small" onClick={() => { addSym(); setOpen(false) }}>Open</button>
          </div>
          {addErr && <div className="small" style={{ color: 'var(--warn)', padding: '0 10px 6px' }}>{addErr}</div>}
          <div className="tx-list">
            {list.map((w) => (
              <button key={w} className={`tx-row ${w === sym ? 'on' : ''}`} onClick={() => { setSym(w); setOpen(false) }}>
                <span><b>{w.replace('US:', '')}</b><small>{US_NAMES[w] || (isIdx(w) ? 'Index' : '')}</small></span>
                <span>{wq[w]?.price ? num(wq[w].price, 2) : '—'}<small style={{ color: tone(wq[w]?.pchange) }}>{ok(wq[w]?.pchange) ? signed(wq[w].pchange, 2, '%') : ''}</small></span>
              </button>
            ))}
          </div>
          <div className="small muted tx-pad">Enter opens the symbol and adds it to your watchlist.</div>
        </div>
      )}
    </div>
  )
}

export default function Terminal() {
  const mk = getMarket() === 'US' ? 'US' : 'IN'
  const LS = `eql_term_watch_${mk}`
  const startList = () => {
    const synced = loadJ('eql_term_watch_v2', null)
    if (synced?.[mk]?.length) return synced[mk]
    const own = loadJ(LS, null)
    if (own) return own
    const old = loadJ('eql_term_watch', null)                 // the single list from before: split by market
    const mine = (old || []).filter((s) => (mk === 'US') === isUSs(s))
    return mine.length ? mine : DEFAULT_WATCH[mk]
  }
  // a symbol sent from another page (IPO table "Chart") opens first and joins the watchlist
  const [opened] = useState(() => { const o = loadJ('eql_term_open', null); try { localStorage.removeItem('eql_term_open') } catch { /* ignore */ } return typeof o === 'string' && (mk === 'US') === isUSs(o) ? o : null })
  const [watch, setWatch] = useState(() => { const w = startList(); return opened && !w.includes(opened) ? [...w, opened] : w })
  const [sym, setSym] = useState(() => opened || startList()[0])
  const [addErr, setAddErr] = useState('')
  const [frame, setFrameRaw] = useState(() => loadJ('eql_term_frame2', '5m'))
  const setFrame = (f) => { setFrameRaw(f); saveJ('eql_term_frame2', f) }
  const [panel, setPanelRaw] = useState(() => loadJ('eql_term_panel', window.innerWidth > 1100 ? 'watch' : null))
  const setPanel = (p) => { const v = p === panel ? null : p; setPanelRaw(v); saveJ('eql_term_panel', v) }
  const [panelFull, setPanelFullRaw] = useState(() => loadJ('eql_term_pfull', false))   // panel below the chart (default) or filling the area
  const setPanelFull = (v) => { setPanelFullRaw(v); saveJ('eql_term_pfull', v) }
  const [nseq, setNseq] = useState(null)
  const [yq, setYq] = useState(null)
  const [wq, setWq] = useState({})
  const [add, setAdd] = useState('')
  const [expanded, setExpanded] = useState(false)
  const [sseOn, setSseOn] = useState(false)
  const [alerts, setAlertsRaw] = useState(() => loadJ('eql_term_alerts', []))
  const setAlerts = (a) => { setAlertsRaw(a); saveLocal('eql_term_alerts', a) }
  const root = useRef()
  const [h, setH] = useState(null)
  const [patOn, setPatOnRaw] = useState(() => loadJ('eql_tx_pat', true))      // chart patterns drawn on the chart
  const setPatOn = (v) => { setPatOnRaw(v); saveJ('eql_tx_pat', v) }
  const [patFocus, setPatFocus] = useState(null)                              // the one drawn in full
  const [studies] = useStudies(patOn ? sym : null)
  const [lvOn, setLvOn] = useState(() => loadJ('eql_tx_levels', { prev: true, piv: false, cpr: false, zones: true, draw: false }))
  const setLevelsOn = (o) => { setLvOn(o); saveJ('eql_tx_levels', o) }
  const [lv, setLv] = useState(null)
  useEffect(() => { setPatFocus(null) }, [sym])
  const nse = !isUSs(sym) && !isIdx(sym)
  const live = mk === 'US' ? usOpen() : nseOpen(isIdx(sym))        // indices follow F&O hours, stocks the closing auction
  const liveFno = mk === 'US' ? false : nseOpen(true)
  const wantLv = lvOn.draw || panel === 'levels'
  useEffect(() => {
    if (!wantLv) return undefined
    let alive = true
    setLv(null)
    api(`/api/term/levels/${encodeURIComponent(sym)}?frame=${frame}&day=${istToday()}`).then((x) => alive && setLv(x)).catch((e) => alive && setLv({ ok: false, why: e.message }))
    return () => { alive = false }
  }, [sym, frame, wantLv])
  const overlay = useMemo(() => ({ levels: lvOn.draw ? lv : null, levelsOn: lvOn, patterns: patOn && studies?.ok ? studies.patterns || [] : [], focus: patFocus }), [lv, lvOn, patOn, studies, patFocus])
  // the terminal fills the window below the app's own header
  useEffect(() => {
    const fit = () => { const el = root.current; if (!el) return; const top = el.getBoundingClientRect().top + window.scrollY; setH(Math.max(520, window.innerHeight - top - 10)) }
    fit(); const t = setTimeout(fit, 400)
    window.addEventListener('resize', fit); return () => { clearTimeout(t); window.removeEventListener('resize', fit) }
  }, [])
  useEffect(() => {
    saveJ(LS, watch)
    const all = loadJ('eql_term_watch_v2', {})
    saveLocal('eql_term_watch_v2', { ...all, [mk]: watch })
  }, [watch, mk, LS])
  useEffect(() => { api('/api/alerts/price').then((r) => { if (r?.items?.length) setAlerts(r.items) }).catch(() => {}) }, []) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setNseq(null); setYq(null) }, [sym])
  useEffect(() => {
    let alive = true, es = null, timer = null
    const fetchOnce = () => {
      if (!alive || document.hidden) return
      if (nse) api(`/api/term/stock/${encodeURIComponent(sym)}`).then((x) => alive && setNseq(x)).catch(() => {})
      api(`/api/term/candles/${encodeURIComponent(sym)}?frame=5m`).then((x) => alive && setYq(x)).catch(() => {})
    }
    fetchOnce()
    if (live && typeof EventSource !== 'undefined') {
      try {
        es = new EventSource(`/api/stream/terminal/${encodeURIComponent(sym)}?frame=5m&nse=${nse}`)
        es.onopen = () => alive && setSseOn(true)
        es.onmessage = (e) => {
          if (!alive) return
          try {
            const p = JSON.parse(e.data)
            if (p.stock) setNseq(p.stock)
            if (p.candles) setYq(p.candles)
          } catch { /* ignore */ }
        }
        es.onerror = () => {
          if (!alive) return
          setSseOn(false)
          es?.close()
          if (!timer) timer = setInterval(fetchOnce, 3000)
        }
      } catch {
        timer = setInterval(fetchOnce, 3000)
      }
    } else {
      setSseOn(false)
      timer = setInterval(fetchOnce, live ? 3000 : 60000)
    }
    return () => { alive = false; setSseOn(false); es?.close(); clearInterval(timer) }
  }, [sym, live, nse])
  usePoll(() => api(`/api/term/watch?symbols=${encodeURIComponent(watch.join(','))}`).then((x) => setWq(Object.fromEntries(x.rows.map((r) => [r.symbol, r])))).catch(() => {}), 15000, [watch.join(',')])
  const q = nseq?.quote
  const head = q ? { ltp: q.ltp, change: q.change, pchange: q.pchange, name: q.name, time: q.time, src: 'NSE', fno: q.fno }
    : yq ? { ltp: yq.price, change: yq.change, pchange: yq.pchange, name: yq.name, time: yq.time ? new Date(yq.time * 1000).toLocaleTimeString('en-IN') : null, src: 'Yahoo' } : null
  // price alerts: checked against every quote and watchlist update
  useEffect(() => {
    const prices = { ...Object.fromEntries(Object.entries(wq).map(([k, v]) => [k, v.price])), ...(head?.ltp ? { [sym]: head.ltp } : {}) }
    let changed = false
    const next = alerts.map((a) => {
      const p0 = prices[a.sym]
      if (a.hit || !ok(p0) || !((a.dir === 'above' && p0 >= a.price) || (a.dir === 'below' && p0 <= a.price))) return a
      changed = true
      try { chime() } catch { /* ignore */ }
      try { if (window.Notification && Notification.permission === 'granted') new Notification(`${a.sym} ${a.dir} ${a.price}`, { body: `Now ${p0}` }) } catch { /* ignore */ }
      return { ...a, hit: new Date().toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' }) }
    })
    if (changed) setAlerts(next)
  }, [wq, head?.ltp]) // eslint-disable-line react-hooks/exhaustive-deps
  const hasChain = isIdx(sym) || !!head?.fno
  const cur = isUSs(sym) ? '$' : isIdx(sym) ? '' : '₹'
  const addSym = () => {
    let s = add.trim().toUpperCase().replace(/\s+/g, '')
    if (!s) return
    if (mk === 'US') { if (!s.startsWith('US:')) s = `US:${s}` } else if (s.startsWith('US:')) { setAddErr('US symbols belong to the US view: switch to 🇺🇸 US at the top.'); return }
    setAddErr('')
    if (!watch.includes(s)) setWatch([...watch, s])
    setSym(s); setAdd('')
  }
  const pickSym = (s) => {
    let x = s
    if (mk === 'US' && !x.startsWith('US:')) x = `US:${x}`
    if (!watch.includes(x)) setWatch([...watch, x])
    setSym(x)
  }
  const nAlerts = alerts.filter((a) => !a.hit).length
  const why = { chain: hasChain ? null : 'Option chain is for indices and F&O stocks', futures: hasChain ? null : 'Futures are for indices and F&O stocks', depth: nse ? null : 'Market depth is shown for NSE stocks' }
  const p = panel && !why[panel] ? panel : null
  const title = PANELS.find((x) => x[0] === p)?.[1]
  const liveTag = <span className={`tx-live ${sseOn || live ? 'on' : ''}`}><i />{sseOn ? 'Live · SSE' : mk === 'US' ? (live ? 'US open' : 'Last prices') : live ? 'Live · 3 s' : 'Last prices'}{head?.time ? <small className="src-note"> {head.src} {head.time}</small> : null}</span>
  return (
    <div className={`tx ${expanded ? 'expanded' : ''}`} ref={root} style={h && !expanded ? { height: h } : null}>
      <div className="tx-grid">
        <div className="tx-col">
        <div className="tx-center card" style={p && !expanded && panelFull ? { display: 'none' } : null}>
          <Chart sym={sym} frame={frame} setFrame={setFrame} name={head?.name} live={live} ltp={q?.ltp} onAlert={() => setPanelRaw('alerts')} expanded={expanded} setExpanded={setExpanded}
            head={<SymbolPicker sym={sym} head={head} cur={cur} watch={watch} addSym={addSym} add={add} setAdd={setAdd} addErr={addErr} setSym={setSym} wq={wq} mk={mk} />}
            status={liveTag} overlay={overlay} classic />
        </div>
        {p && !expanded && (
          <aside className={`tx-drawer ${panelFull ? 'full' : 'below'} card`} aria-label={title}>
            <div className="tx-panel-h">
              {panelFull && <button className="btn small" onClick={() => setPanelFull(false)} title="Show the chart again, with this panel below it">← Chart</button>}
              <b>{title}</b><span className="small muted">{sym.replace('US:', '')}{head && ok(head.ltp) ? ` · ${cur}${num(head.ltp, 2)}` : ''}</span><span className="grow" />
              <button className="btn small" onClick={() => setPanelFull(!panelFull)} title={panelFull ? 'Chart on top, this panel below' : 'Give this panel the whole area'}>{panelFull ? '⤓ Below the chart' : '⤢ Full screen'}</button>
              <button className="tx-x" aria-label="Close panel" onClick={() => setPanel(null)}>✕</button></div>
            <div className={`tx-panel-b ${COLS.has(p) ? 'cols' : ''} ${p === 'watch' ? 'wcols' : ''}`}>
              {p === 'watch' && (
                <div>
                  <div className="row" style={{ gap: 6, padding: '0 10px 8px' }}>
                    <input aria-label="Add symbol" value={add} onChange={(e) => setAdd(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && addSym()} placeholder={mk === 'US' ? 'Add: MSFT, AMD…' : 'Add: TCS, NIFTY…'} style={{ flex: 1, minWidth: 0, padding: '7px 9px' }} />
                    <button className="btn small" aria-label="Add" onClick={addSym}>+</button>
                  </div>
                  {addErr && <div className="small" style={{ color: 'var(--warn)', padding: '0 10px 6px' }}>{addErr}</div>}
                  <div className="tx-whead"><span>Symbol</span><span>Last</span><span>Chg%</span></div>
                  {watch.map((w) => {
                    const x = wq[w]
                    return (
                      <div key={w} className={`term-w tx-w ${w === sym ? 'on' : ''}`} onClick={() => setSym(w)}>
                        <span className="s">{w.replace('US:', '')}{isIdx(w) && <small> IDX</small>}</span>
                        <span className="p">{x?.price ? num(x.price, 2) : '—'}</span>
                        <span className="c" style={{ color: tone(x?.pchange) }}>{ok(x?.pchange) ? signed(x.pchange, 2, '%') : ''}</span>
                        <button className="x" title="Remove" onClick={(e) => { e.stopPropagation(); setWatch(watch.filter((z) => z !== w)) }}>×</button>
                      </div>
                    )
                  })}
                  <div className="small muted src-note tx-pad">Watchlist prices: Yahoo, every 15 s</div>
                </div>
              )}
              {p === 'data' && <Stats sym={sym} q={q} t={nseq?.trade} y={!q ? yq : null} list />}
              {p === 'chain' && <div className="tx-pad"><Chain key={sym} sym={sym} live={liveFno} noFutures /></div>}
              {p === 'futures' && <FuturesPanel sym={sym} live={liveFno} />}
              {p === 'depth' && <div className="tx-pad"><Depth t={nseq?.trade} q={q} /></div>}
              {p === 'alerts' && <div className="tx-pad"><Alerts sym={sym} head={head} alerts={alerts} setAlerts={setAlerts} /></div>}
              {p === 'ai' && <AIPanel sym={sym} name={head?.name} isIndex={isIdx(sym)} />}
              {p === 'scanner' && <ScannerPanel sym={sym} onPick={pickSym} />}
              {p === 'candles' && <CandlesPanel sym={sym} />}
              {p === 'pattern' && <PatternPanel sym={sym} on={patOn} setOn={setPatOn} focus={patFocus} setFocus={setPatFocus} />}
              {p === 'levels' && <LevelsPanel sym={sym} isIndex={isIdx(sym)} data={lv} on={lvOn} setOn={setLevelsOn} frame={frame} />}
              {p === 'oflow' && <OrderFlowPanel sym={sym} />}
              {p === 'gaps' && <GapsPanel sym={sym} />}
              {p === 'flow' && <FlowPanel sym={sym} />}
              {p === 'events' && <EventsPanel sym={sym} />}
              {p === 'notes' && <NotesPanel sym={sym} />}
            </div>
          </aside>
        )}
        </div>
        <nav className="tx-prail" aria-label="Panels">
          {PANELS.map(([k, label, icon, g], i) => (
            <Fragment key={k}>
              {i > 0 && PANELS[i - 1][3] !== g && <i className="tx-psep" />}
              <button className={p === k ? 'on' : ''} disabled={!!why[k]} title={why[k] || label} onClick={() => setPanel(k)}>
                <svg viewBox="0 0 24 24" className="tv-ic" aria-hidden="true"><path d={icon} /></svg><span>{label}</span>
                {k === 'alerts' && nAlerts > 0 && <b className="tx-badge warn">{nAlerts}</b>}
              </button>
            </Fragment>
          ))}
        </nav>
      </div>
    </div>
  )
}
