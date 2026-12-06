// Things EquityLens works out and draws on the Terminal chart: levels from the higher timeframe and a chart pattern.
// Positions come from the chart itself (price -> y, candle -> x); dates map to the candle that holds them.

import { buildShapes, drawShapesCanvas, patKey } from './patternShapes'


// x of a date on this chart: the last candle on or before that day; null when the date is not on the chart
function xOfDate(r, date) {
  const days = r.days
  if (!days?.length || date < days[0]) return null
  let lo = 0, hi = days.length - 1
  while (lo < hi) { const m = (lo + hi + 1) >> 1; if (days[m] <= date) lo = m; else hi = m - 1 }
  return r.chart.timeScale().logicalToCoordinate(lo)
}

// labels already placed this frame (per side), so labels never pile on top of each other
let placed = { left: [], right: [] }
function label(ctx, x, y, text, fg, bg, align = 'right') {
  const side = align === 'right' ? placed.right : placed.left
  if (side.some((v) => Math.abs(v - y) < 15)) return
  side.push(y)
  ctx.font = '600 10.5px -apple-system, Segoe UI, sans-serif'
  const w = ctx.measureText(text).width + 8
  const x0 = align === 'right' ? x - w : x
  ctx.fillStyle = bg; ctx.fillRect(x0, y - 8, w, 16)
  ctx.fillStyle = fg; ctx.textBaseline = 'middle'; ctx.fillText(text, x0 + 4, y)
}

function hline(ctx, w, y, color, dash, text, dark) {
  if (y === null || y < -2) return
  ctx.save(); ctx.strokeStyle = color; ctx.lineWidth = 1; ctx.setLineDash(dash)
  ctx.beginPath(); ctx.moveTo(0, y + 0.5); ctx.lineTo(w, y + 0.5); ctx.stroke(); ctx.restore()
  if (text) label(ctx, w - 4, y, text, dark ? '#0b1016' : '#fff', color)
}

export const LEVEL_C = { prev: '#f59e0b', R: '#ef4444', S: '#22c55e', P: '#38bdf8', cpr: '#a78bfa', res: 'rgba(239,68,68,', sup: 'rgba(34,197,94,' }

export function drawOverlay(ctx, w, h, r, ov, dark) {
  if (!ov || !r?.main) return
  placed = { left: [], right: [] }
  const Y = (p) => r.main.priceToCoordinate(p)
  const L = ov.levels
  const on = ov.levelsOn || {}
  if (L?.ok) {
    const short = { day: 'PD', week: 'PW', month: 'PM' }[L.from] || 'P'
    if (on.zones) {
      for (const z of L.zones || []) {
        const y1 = Y(z.high), y2 = Y(z.low)
        if (y1 === null || y2 === null) continue
        const res = z.side !== 'support'
        ctx.fillStyle = (res ? LEVEL_C.res : LEVEL_C.sup) + (dark ? '0.13)' : '0.10)')
        ctx.fillRect(0, Math.min(y1, y2), w, Math.max(2, Math.abs(y2 - y1)))
        label(ctx, 6, (y1 + y2) / 2, `${z.touches} turns · held ${z.held}/${z.visits}`, '#fff', res ? '#b91c1c' : '#15803d', 'left')
      }
    }
    if (on.cpr) {
      const t = Y(L.pivots.TC), b = Y(L.pivots.BC)
      if (t !== null && b !== null) { ctx.fillStyle = 'rgba(167,139,250,0.14)'; ctx.fillRect(0, Math.min(t, b), w, Math.max(1, Math.abs(b - t))) }
      hline(ctx, w, t, LEVEL_C.cpr, [4, 3], `TC ${L.pivots.TC}`, dark)
      hline(ctx, w, b, LEVEL_C.cpr, [4, 3], `BC ${L.pivots.BC}`, dark)
    }
    if (on.piv) {
      for (const k of ['R3', 'R2', 'R1', 'P', 'S1', 'S2', 'S3']) hline(ctx, w, Y(L.pivots[k]), LEVEL_C[k[0]], [6, 4], `${k} ${L.pivots[k]}`, dark)
    }
    if (on.prev) {
      hline(ctx, w, Y(L.prev.high), LEVEL_C.prev, [], `${short}H ${L.prev.high}`, dark)
      hline(ctx, w, Y(L.prev.low), LEVEL_C.prev, [], `${short}L ${L.prev.low}`, dark)
      hline(ctx, w, Y(L.prev.close), LEVEL_C.prev, [2, 3], `${short}C ${L.prev.close}`, dark)
    }
  }
  // chart patterns: every live one drawn; the focused one in full (trigger, target, stop, measured move)
  const pats = ov.patterns || []
  const fk = ov.focus
  const order = [...pats].sort((a, b) => (patKey(a) === fk) - (patKey(b) === fk))
  for (const P of order) {
    const d = P.draw
    if (!d?.days?.length) continue
    const days = d.days
    const last = days.length - 1
    const xl = xOfDate(r, days[last])
    let step = null
    if (xl !== null) {
      for (let m = Math.min(5, last); m >= 1; m--) { const xa = xOfDate(r, days[last - m]); if (xa !== null && xl > xa) { step = (xl - xa) / m; break } }
      if (step === null) step = r.chart.timeScale().options().barSpacing || 6
    }
    const X = (i) => {
      if (i <= last) { const k = Math.max(0, Math.round(i)); return days[k] < (r.days?.[0] || '') ? null : xOfDate(r, days[k]) }
      return xl === null ? null : xl + (i - last) * step
    }
    const focus = fk ? patKey(P) === fk : pats.length === 1
    drawShapesCanvas(ctx, buildShapes(P, { focus }), X, Y, w, (y, text, c) => label(ctx, w - 4, y, text, '#fff', c))
  }
}
