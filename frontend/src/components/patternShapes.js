// How a chart pattern is marked up, the way a trader draws it by hand. Each pattern family is drawn its own way:
//   double / triple tops and bottoms -> the W or M through the swing points, the neckline, B1 B2 (T1 T2) on the turns
//   head and shoulders               -> the swing path, the sloped neckline, LS / H / RS on the shoulders and head
//   triangles and wedges             -> both trendlines through the touches (numbered), projected dashed to the apex, shaded inside
//   rectangles and channels          -> both edges, the range shaded
//   broadening formations            -> the two widening lines, numbered touches
// Every pattern then gets its breakout trigger (with % still to go), target and stop (with % from the last close),
// the height it was measured on (bracket) and that move copied from the breakout to the target (arrow).
// Every number here is the pattern engine's own (backend/app/patterns.py): lines, swing points, level, target, stop.
// Shapes are in "window space": i = candle number inside the pattern's own window, p = price. Renderers map them.

export const PC = { res: '#ef4444', sup: '#22c55e', neck: '#f59e0b', trig: '#f59e0b', tgt: '#16a34a', stop: '#dc2626', mm: '#8b5cf6', path: '#94a3b8' }

const r2 = (v) => (v == null ? '' : Math.abs(v) >= 1000 ? Math.round(v).toLocaleString('en-IN') : Number(v).toFixed(2))
const pct = (a, b) => (b ? ((a / b - 1) * 100) : null)
const sg = (v) => (v == null ? '' : `${v >= 0 ? '+' : '−'}${Math.abs(v).toFixed(1)}%`)

export const patKey = (p) => `${p.type}|${p.tf}|${p.formed}`

// one pattern -> list of shapes. focus = drawn in full (levels, tags, measured move); otherwise lines + name only.
export function buildShapes(P, { focus = true } = {}) {
  const d = P.draw
  if (!d) return []
  const lines = d.lines_i || d.lines || []
  const piv = d.pivots_i || d.pivots || []
  const roles = d.roles || []
  const fam = d.fam || 'converge'
  const end = d.end ?? Math.max(0, ...(d.bars || [[0]]).map((_, i) => i))
  const ahead = d.ahead || 0
  const failed = P.status === 'failed'
  const alpha = failed ? 0.45 : focus ? 1 : 0.5
  const out = []
  const bearish = P.dir === 'down' || P.bias === 'down'
  const bullish = P.dir === 'up' || P.bias === 'up'
  const at = (ln, i) => ln[1] + (ln[3] - ln[1]) * ((i - ln[0]) / Math.max(1e-9, ln[2] - ln[0]))
  const up = lines.find((l) => l[4] === 'upper'), lo = lines.find((l) => l[4] === 'lower')

  if (fam === 'double' || fam === 'triple' || fam === 'hs') {
    // the W / M / head-and-shoulders path through the swing points
    out.push({ t: 'path', pts: piv.map((q) => [q[0], q[1]]), c: bullish ? PC.sup : bearish ? PC.res : PC.path, w: 1.6, alpha: alpha * 0.85 })
    const neck = up || lo
    if (neck) {
      out.push({ t: 'seg', a: [neck[0], neck[1]], b: [neck[2], neck[3]], c: PC.neck, w: 2, alpha, name: 'Neckline' })
      if (ahead) out.push({ t: 'seg', a: [neck[2], neck[3]], b: [neck[2] + ahead, at(neck, neck[2] + ahead)], c: PC.neck, w: 1.4, dash: [5, 4], alpha })
    }
    if (focus) piv.forEach((q, k) => {
      const role = roles[k]
      if (!role || role === 'N') return
      out.push({ t: 'chip', at: [q[0], q[1]], text: role, c: q[2] === 'L' ? PC.sup : PC.res, below: q[2] === 'L', alpha })
    })
  } else {
    // two trendlines; inside shaded; projected to the apex
    if (up && lo) {
      const shade = fam === 'range' ? PC.neck : bullish ? PC.sup : bearish ? PC.res : PC.mm
      out.push({ t: 'poly', pts: [[up[0], up[1]], [up[2], up[3]], [lo[2], lo[3]], [lo[0], lo[1]]], c: shade, alpha: alpha * (fam === 'range' ? 0.1 : 0.07) })
    }
    for (const ln of [up, lo]) {
      if (!ln) continue
      const c = ln[4] === 'upper' ? PC.res : PC.sup
      out.push({ t: 'seg', a: [ln[0], ln[1]], b: [ln[2], ln[3]], c, w: 2, alpha, name: ln[4] === 'upper' ? 'Resistance' : 'Support' })
      if (ahead) out.push({ t: 'seg', a: [ln[2], ln[3]], b: [ln[2] + ahead, at(ln, ln[2] + ahead)], c, w: 1.4, dash: [5, 4], alpha })
    }
    if (focus) piv.forEach((q, k) => {
      const role = roles[k] || ''
      const isUp = role.startsWith('u') || (!role && q[2] === 'H')
      out.push({ t: 'num', at: [q[0], q[1]], text: role.slice(1) || String(k + 1), c: isUp ? PC.res : PC.sup, below: !isUp, alpha })
    })
  }

  // the name, once, above the pattern's highest point
  const hiQ = piv.length ? piv.reduce((a, b) => (b[1] > a[1] ? b : a)) : null
  const arrow = bullish ? '▲' : bearish ? '▼' : '◆'
  const state = failed ? 'back inside' : P.status === 'breakout' ? (P.dir === 'down' ? 'broke down' : 'broke out') : 'forming'
  if (hiQ) out.push({ t: 'name', at: [piv[0][0], hiQ[1]], text: `${arrow} ${P.name} · ${P.tf === 'W' ? '1W' : '1D'} · ${state}`, c: bullish ? PC.sup : bearish ? PC.res : PC.mm, alpha: Math.max(alpha, 0.75) })
  if (!focus) return out

  // measured height (bracket) and the same move copied from the breakout to the target
  const close = P.close
  if (d.height && d.height[2] > d.height[1]) {
    const [hi, a, b] = d.height
    out.push({ t: 'bracket', i: hi, p0: a, p1: b, c: PC.mm, text: `height ${((b - a) / a * 100).toFixed(1)}%`, alpha })
  }
  const from = d.brk != null ? d.brk : end
  if (P.level != null && P.target != null) out.push({ t: 'arrow', i: end + Math.max(2, Math.round(ahead / 2) || 2), p0: P.level, p1: P.target, c: PC.mm, alpha })
  if (P.level != null) {
    const g = pct(P.level, close)
    const txt = P.status === 'forming' ? `Trigger ${r2(P.level)}${g != null ? ` · ${Math.abs(g).toFixed(1)}% to go` : ''}` : `Broke ${r2(P.level)}`
    out.push({ t: 'h', from, p: P.level, c: PC.trig, dash: [2, 3], tag: txt, alpha })
  }
  if (P.target != null) out.push({ t: 'h', from, p: P.target, c: PC.tgt, dash: [6, 4], tag: `Target ${r2(P.target)} · ${sg(pct(P.target, close))}`, alpha })
  if (P.stop != null) out.push({ t: 'h', from, p: P.stop, c: PC.stop, dash: [6, 4], tag: `Stop ${r2(P.stop)} · ${sg(pct(P.stop, close))}`, alpha })
  if (d.brk != null) {
    const bar = d.bars?.[d.brk]
    const p = bar ? (P.dir === 'down' ? bar[1] : bar[2]) : P.level
    out.push({ t: 'brk', at: [d.brk, p], down: P.dir === 'down', c: P.dir === 'down' ? PC.res : PC.sup, alpha })
  }
  return out
}

// ---------------------------------------------------------------- canvas renderer (Terminal chart)
// X(i) -> pixel or null (candle not on this chart); Y(p) -> pixel or null. tags = function(y, text, color) for right-edge tags.
export function drawShapesCanvas(ctx, shapes, X, Y, w, tagFn) {
  const clipStart = (a, b) => {
    // a segment that starts before the first candle on this chart starts at the first candle that is on it
    let xa = X(a[0])
    if (xa !== null) return [a, xa]
    for (let i = Math.ceil(a[0]); i <= b[0]; i++) {
      const x = X(i)
      if (x !== null) { const f = (i - a[0]) / Math.max(1e-9, b[0] - a[0]); return [[i, a[1] + (b[1] - a[1]) * f], x] }
    }
    return [null, null]
  }
  ctx.save()
  for (const s of shapes) {
    ctx.globalAlpha = s.alpha ?? 1
    if (s.t === 'seg') {
      const [a, xa] = clipStart(s.a, s.b)
      const xb = X(s.b[0]), ya = a && Y(a[1]), yb = Y(s.b[1])
      if (!a || xb === null || ya === null || yb === null) continue
      ctx.strokeStyle = s.c; ctx.lineWidth = s.w || 1.5; ctx.setLineDash(s.dash || [])
      ctx.beginPath(); ctx.moveTo(xa, ya); ctx.lineTo(xb, yb); ctx.stroke()
    } else if (s.t === 'path' || s.t === 'poly') {
      const pts = s.pts.map(([i, p]) => [X(i), Y(p)]).filter(([x, y]) => x !== null && y !== null)
      if (pts.length < 2) continue
      ctx.setLineDash([]); ctx.beginPath(); pts.forEach(([x, y], k) => (k ? ctx.lineTo(x, y) : ctx.moveTo(x, y)))
      if (s.t === 'poly') { ctx.closePath(); ctx.fillStyle = s.c; ctx.fill() } else { ctx.strokeStyle = s.c; ctx.lineWidth = s.w || 1.5; ctx.stroke() }
    } else if (s.t === 'num' || s.t === 'chip') {
      const x = X(s.at[0]), y = Y(s.at[1])
      if (x === null || y === null) continue
      const yy = y + (s.below ? 13 : -13)
      ctx.setLineDash([])
      ctx.font = '700 10px -apple-system, Segoe UI, sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'
      if (s.t === 'num') {
        ctx.fillStyle = s.c; ctx.beginPath(); ctx.arc(x, yy, 7, 0, Math.PI * 2); ctx.fill()
        ctx.fillStyle = '#fff'; ctx.fillText(s.text, x, yy + 0.5)
      } else {
        const tw = ctx.measureText(s.text).width + 10
        ctx.fillStyle = s.c; roundRect(ctx, x - tw / 2, yy - 8, tw, 16, 4); ctx.fill()
        ctx.fillStyle = '#fff'; ctx.fillText(s.text, x, yy + 0.5)
      }
      ctx.fillStyle = s.c; ctx.beginPath(); ctx.arc(x, y, 2.8, 0, Math.PI * 2); ctx.fill()
      ctx.textAlign = 'left'
    } else if (s.t === 'name') {
      const x = X(s.at[0]), y = Y(s.at[1])
      if (y === null) continue
      ctx.setLineDash([]); ctx.font = '700 11px -apple-system, Segoe UI, sans-serif'; ctx.textBaseline = 'middle'
      const tw = ctx.measureText(s.text).width + 12
      const x0 = Math.max(4, Math.min(w - tw - 70, (x ?? 4) - 4)), y0 = Math.max(78, y - 30)
      ctx.fillStyle = s.c; roundRect(ctx, x0, y0 - 9, tw, 18, 9); ctx.fill()
      ctx.fillStyle = '#fff'; ctx.fillText(s.text, x0 + 6, y0 + 0.5)
    } else if (s.t === 'bracket') {
      const x = X(s.i), y0 = Y(s.p0), y1 = Y(s.p1)
      if (x === null || y0 === null || y1 === null) continue
      const bx = x - 10
      ctx.strokeStyle = s.c; ctx.lineWidth = 1.4; ctx.setLineDash([])
      ctx.beginPath(); ctx.moveTo(bx + 4, y0); ctx.lineTo(bx, y0); ctx.lineTo(bx, y1); ctx.lineTo(bx + 4, y1); ctx.stroke()
      ctx.save(); ctx.translate(bx - 4, (y0 + y1) / 2); ctx.rotate(-Math.PI / 2)
      ctx.font = '600 10px -apple-system, Segoe UI, sans-serif'; ctx.textAlign = 'center'; ctx.fillStyle = s.c; ctx.fillText(s.text, 0, 0); ctx.restore()
    } else if (s.t === 'arrow') {
      const x = X(s.i), y0 = Y(s.p0), y1 = Y(s.p1)
      if (x === null || y0 === null || y1 === null) continue
      ctx.strokeStyle = s.c; ctx.lineWidth = 1.4; ctx.setLineDash([4, 3])
      ctx.beginPath(); ctx.moveTo(x, y0); ctx.lineTo(x, y1); ctx.stroke(); ctx.setLineDash([])
      const dir = y1 < y0 ? 1 : -1
      ctx.fillStyle = s.c; ctx.beginPath(); ctx.moveTo(x, y1); ctx.lineTo(x - 5, y1 + 8 * dir); ctx.lineTo(x + 5, y1 + 8 * dir); ctx.closePath(); ctx.fill()
    } else if (s.t === 'h') {
      const x = X(s.from), y = Y(s.p)
      if (y === null) continue
      ctx.strokeStyle = s.c; ctx.lineWidth = 1.2; ctx.setLineDash(s.dash || [])
      ctx.beginPath(); ctx.moveTo(x ?? 0, y + 0.5); ctx.lineTo(w, y + 0.5); ctx.stroke()
      if (tagFn) { ctx.restore(); tagFn(y, s.tag, s.c); ctx.save(); }
    } else if (s.t === 'brk') {
      const x = X(s.at[0]), y = Y(s.at[1])
      if (x === null || y === null) continue
      const yy = s.down ? y + 10 : y - 10, k = s.down ? -1 : 1
      ctx.setLineDash([]); ctx.fillStyle = s.c
      ctx.beginPath(); ctx.moveTo(x, yy - 6 * k); ctx.lineTo(x - 6, yy + 4 * k); ctx.lineTo(x + 6, yy + 4 * k); ctx.closePath(); ctx.fill()
    }
  }
  ctx.restore()
}

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r)
  ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath()
}
