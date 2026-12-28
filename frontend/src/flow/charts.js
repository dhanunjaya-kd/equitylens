// Pure SVG layout. The React view owns controls, hit areas, focus and all data fetching.
// Escape *all* data text here. Only numeric geometry and palette constants go into attributes.
import { lengths, periods, typeNames, shorts, sum, nums, sign, pct, val, money, multi } from './model.js'

const light = {
  bg: '#ffffff',
  surface: '#f4f7fb',
  ink: '#102138',
  sub: '#51657d',
  faint: '#718099',
  line: '#e3e9f1',
  accent: '#5142cf',
  violet: '#6756e3',
  sel: '#efedff',
  pos: '#00735f',
  neg: '#c62f54',
  green: '#02ac8a',
  red: '#ed4c71',
  cool: '#e5f8f1',
  warm: '#fff0f2',
  dash: '#c6d0e0',
  blue: '#236cb6',
  second: '#087aaa',
}
const dark = {
  bg: '#101723',
  surface: '#192433',
  ink: '#edf3ff',
  sub: '#b3c1d6',
  faint: '#94a7c4',
  line: '#2b394d',
  accent: '#bcb2ff',
  violet: '#a19aff',
  sel: '#272847',
  pos: '#55e4bc',
  neg: '#ff89a1',
  green: '#1ad8aa',
  red: '#ff668d',
  cool: '#13342f',
  warm: '#3c2232',
  dash: '#536078',
  blue: '#89c4ff',
  second: '#62d3ff',
}

export function draw({
  state,
  width,
  touch,
  model,
  context,
  stars,
  isDark,
  hover,
  cursor,
  reduced,
  oldCurves,
  uid,
  colors,
}) {
  const { db, names, ids, dates, total } = model

  const index = () => state.day,
    win = () => lengths[state.period]
  const chosen = (id, d, k) => db[id].flow.slice(d - k + 1, d + 1)
  const series = (members, n) => model.series(members, n, index(), win())
  const stats = (members) => model.stats(members, index(), win())
  const pal = { ...(isDark ? dark : light), ...colors }
  const currentSet = context.byId.get(state.pin)
  const hits = [],
    nextCurves = new Map()
  let height = 0,
    graph = '',
    legend = [],
    count = 0,
    page = 0
  const limit = state.view === 4 || state.view === 5 ? 15 : 12
  function paginate(list, extremes = false) {
    count = list.length
    page = Math.max(0, Math.min(state.page, Math.ceil(count / limit) - 1))
    if (count <= limit) return list
    if (extremes) {
      const h = limit / 2
      // Keep a pinned row visible when replay or a new time window changes its rank.
      const index = list.findIndex((g) => g.id === state.pin)
      if (index >= 0) page = index < h || index >= count - h ? 0 : 1 + Math.floor((index - h) / limit)
      if (!page) return [...list.slice(0, h), ...list.slice(-h)]
      return list.slice(h, -h).slice((page - 1) * limit, page * limit)
    }
    return list.slice(page * limit, (page + 1) * limit)
  }
  const tone = (v) => (v > 0 ? pal.pos : v < 0 ? pal.neg : pal.sub),
    mark = (v) => (v < 0 ? pal.red : pal.green)
  const safe = (s) =>
    String(s).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;')
  const text = (x, y, s, z = 12, color = pal.ink, weight = 500, anchor = 'start', extra = '') =>
    `<text x="${x}" y="${y}" font-size="${z}" fill="${color}" font-weight="${weight}" text-anchor="${anchor}" ${extra}>${safe(s)}</text>`
  const rect = (x, y, w, h, fill, r = 0, opacity = 1) =>
    `<rect x="${x}" y="${y}" width="${Math.max(0, w)}" height="${Math.max(0, h)}" rx="${r}" fill="${fill}" opacity="${opacity}"/>`
  const circle = (cx, cy, r, fill, extra = '') => `<circle cx="${cx}" cy="${cy}" r="${r}" fill="${fill}" ${extra}/>`
  const path = (d, stroke, sw = 1, extra = '') =>
    `<path d="${d}" fill="none" stroke="${stroke}" stroke-width="${sw}" ${extra}/>`
  const rule = (y, x = 0, r = width) => path(`M${x},${y}H${r}`, pal.line, 0.85)
  const stamp = (x, y, s, anchor = 'start') => text(x, y, s, 11, pal.sub, 600, anchor, 'letter-spacing=".38"')
  const mini = (n) =>
    Math.abs(n) >= 100000
      ? (Math.abs(n) / 100000).toFixed(1) + 'L'
      : Math.abs(n) >= 10000
        ? (Math.abs(n) / 1000).toFixed(1) + 'k'
        : nums(n)
  const shortName = (s) => (Object.hasOwn(shorts, s) ? shorts[s] : s)
  const scale = (r, a, b) => a + (b - a) * r
  const small = () => width < 560

  function hit(x, y, w, h, act, label, selected = false) {
    hits.push({ x, y, w, h, act, label, selected })
  }
  const spark = (values, x, y, w, h, style = pal.accent, dot = true) => {
    if (values.length < 2) return ''
    const lo = Math.min(...values),
      hi = Math.max(...values)
    const pts = values.map((v, i) => [x + (i * w) / (values.length - 1), y + h - ((v - lo) * h) / (hi - lo || 1)])
    return (
      path(
        pts.map(([a, b], i) => (i ? 'L' : 'M') + a.toFixed(1) + ',' + b.toFixed(1)).join(' '),
        style,
        1.65,
        'stroke-linejoin="round" stroke-linecap="round"',
      ) + (dot ? circle(...pts.at(-1), 2.2, style) : '')
    )
  }

  function drawKey(nodes, tail = '') {
    legend = [...nodes, [null, tail]]
  }
  const signKey = (extra) =>
    drawKey(
      [
        [pal.green, 'Inflow'],
        [pal.red, 'Outflow'],
      ],
      extra,
    )
  const modeLabel = () => typeNames[state.by]
  function ribbon(id, x, y, tx, ty, amount, weight, velocity, opacity = 1) {
    if (!amount || tx <= x) return ''
    const len = tx - x
    const curve = `M${x},${y} C${x + len * 0.41},${y} ${tx - len * 0.42},${ty} ${tx},${ty}`
    const prior = oldCurves.get(id)
    nextCurves.set(id, curve)
    const animate =
      prior && prior !== curve && !reduced && !state.frozen && !hovering()
        ? `<animate attributeName="d" from="${prior}" to="${curve}" dur=".34s" calcMode="spline" keySplines=".2 .7 .2 1" keyTimes="0;1" fill="freeze"/>`
        : ''
    const ink = mark(amount),
      gradient = uid + (amount > 0 ? 'in' : 'out')
    const speed = Math.max(0.55, Math.min(2.6, velocity || 1))
    const draw = (color, w, opts) =>
      `<path d="${curve}" fill="none" stroke="${color}" stroke-width="${w}" ${opts}>${animate}</path>`
    let s =
      draw(y === ty ? ink : 'url(#' + gradient + ')', weight, y === ty ? 'opacity=".24"' : '') +
      draw(ink, 0.8, 'opacity=".59"')
    if (opacity > 0.4 && velocity != null) {
      const trail = small() ? 14 : 19
      s += draw(
        ink,
        Math.min(2.7, weight * 0.28 + 1.1),
        `stroke-linecap="round" class="eq-trail" stroke-dasharray="0.4 ${trail - 0.4}" style="--travel:${-Math.round(speed * 112) * trail}px" opacity=".95"`,
      )
      if (weight > 10)
        s += draw(
          ink,
          1,
          `stroke-linecap="round" opacity=".45" stroke-dasharray="1 4" transform="translate(0,-${weight * 0.28})"`,
        )
    }
    return `<g opacity="${opacity}">${s}</g>`
  }
  const defs = () =>
    `<defs>${[pal.green, pal.red].map((ink, i) => `<linearGradient id="${uid}${i ? 'out' : 'in'}"><stop stop-color="${ink}" stop-opacity=".37"/><stop offset=".46" stop-color="${ink}" stop-opacity=".15"/><stop offset="1" stop-color="${ink}" stop-opacity=".47"/></linearGradient>`).join('')}</defs>`
  const unitTitle = () => periods[state.period] + ' · ₹ cr'
  function donut(x, y, r, ratio, accent, label, amount, caption, side = 0) {
    const l = 2 * Math.PI * (r - 3),
      a = ratio * l
    const smallRing = r < 40
    let s =
      circle(x, y, r + 2, pal.bg) +
      circle(x, y, r - 3, 'none', `stroke="${pal.line}" stroke-width="${r > 48 ? 5 : 3.5}"`)
    s += circle(
      x,
      y,
      r - 3,
      'none',
      `stroke="${accent}" stroke-width="${r > 48 ? 5 : 3.5}" stroke-dasharray="${Math.max(0, a)} ${l}" stroke-linecap="round" transform="rotate(-90 ${x} ${y})"`,
    )
    s += circle(x, y, r - 9, accent, 'opacity=".05"')
    if (!smallRing && r >= 49)
      for (let i = 0; i < 48; i++) {
        const rad = (Math.PI * 2 * i) / 48 - Math.PI / 2
        const xx = x + (r + 3) * Math.cos(rad),
          yy = y + (r + 3) * Math.sin(rad)
        s += circle(xx, yy, i % 4 === 0 ? 1.25 : 0.75, i / 48 < ratio ? accent : pal.dash)
      }
    const v = r < 46 ? mini(amount) : nums(amount)
    const signColor = side ? tone(side) : pal.ink
    s += text(x, y - (smallRing ? 3 : r < 49 ? 7 : 14), label, smallRing ? 11 : 11.5, signColor, 650, 'middle')
    const digits = (side ? '' : sign(amount)) + (r > 33 ? '₹' : '') + v
    const font = Math.min(r >= 50 ? 18 : 14, Math.max(11, (r * 1.63) / Math.max(2, digits.length * 0.6)))
    s += text(
      x,
      y + (smallRing ? 11 : r < 49 ? 10 : 6),
      digits,
      font,
      signColor,
      710,
      'middle',
      'letter-spacing="-.45"',
    )
    if (r >= 49) s += text(x, y + 22, caption, 11, pal.sub, 500, 'middle')
    return s
  }
  function constrained(x, y, s, box, z = 12, color = pal.ink, weight = 600, anchor = 'start') {
    if (s.length > box / (z * 0.55) + 1) s = s.slice(0, Math.max(2, Math.floor(box / (z * 0.55)) - 1)) + '…'
    const len =
      Array.from(s).reduce(
        (a, q) =>
          a +
          ('IMW'.includes(q)
            ? q === 'I'
              ? 0.31
              : 0.92
            : 'ilrjt .,'.includes(q)
              ? 0.32
              : '0123456789'.includes(q)
                ? 0.57
                : q === q.toUpperCase()
                  ? 0.705
                  : 0.565),
        0,
      ) * z
    return text(
      x,
      y,
      s,
      z,
      color,
      weight,
      anchor,
      len > box ? `textLength="${box}" lengthAdjust="spacingAndGlyphs"` : '',
    )
  }
  function groupLabel(g, x, cy, w, active, compact = false) {
    const wide = w >= 254,
      twoLine = w < 218 || compact
    let s = active ? rect(x, cy - 20, w, 40, pal.sel, 6) : ''
    const offset = wide ? 29 : 3
    if (wide) s += text(x + 5, cy + 4, String(g.rank).padStart(2, '0'), 11, pal.faint, 550)
    const name = w < 121 ? shortName(g.name) : g.name
    if (twoLine) {
      s += constrained(
        x + 3,
        cy - 4,
        name,
        w - 6,
        w >= 136 ? 13 : width < 355 ? 11.4 : 12,
        active ? pal.accent : pal.ink,
        650,
      )
      s += text(x + 3, cy + 12, w < 152 ? sign(g.v) + mini(g.v) : val(g.v), 11.5, tone(g.v), 650)
      if (w >= 152) s += spark(series(g.members, 12), x + w - 51, cy + 3, 43, 9, mark(g.v), false)
      else if (w >= 92) s += text(x + w - 3, cy + 12, multi(g.activity), 11, pal.sub, 450, 'end')
    } else {
      const lineWidth = wide ? Math.min(61, w - 211) : 37
      s += constrained(
        x + offset,
        cy + 4,
        g.name,
        w - offset - lineWidth - 79,
        12.5,
        active ? pal.accent : pal.ink,
        620,
      )
      s += spark(series(g.members, 14), x + w - 74 - lineWidth, cy - 7, lineWidth, 14, mark(g.v), false)
      s += text(x + w - 8, cy + 4, val(g.v), 12.6, tone(g.v), 670, 'end')
    }
    return s
  }
  function leaderLabel(stock, amount, x, cy, w, rest = 0) {
    const full = w > 190,
      row = w > 147
    const name = rest ? 'Other ' + rest : stock.name
    let s = ''
    if (row) {
      const dot = stars.has(stock?.id) && !rest
      s += constrained(
        x + 5,
        cy + 4,
        (dot ? '★ ' : '') + name,
        w - (full ? 115 : 66),
        rest ? 11.5 : 12.3,
        rest ? pal.sub : pal.ink,
        rest ? 500 : 650,
      )
      if (full && !rest) s += text(x + w - 74, cy + 4, pct(stock.price), 11.5, tone(stock.price), 500, 'end')
      s += text(x + w - 3, cy + 4, val(amount), 12.3, tone(amount), 650, 'end')
    } else {
      s += constrained(x + 2, cy - 3, name, w - 3, w < 96 ? 11.3 : 12, rest ? pal.sub : pal.ink, rest ? 500 : 660)
      s += text(x + 2, cy + 12, val(amount), 11.5, tone(amount), 620)
      if (!rest && w >= 111) s += text(x + w - 3, cy + 12, pct(stock.price), 11, tone(stock.price), 500, 'end')
    }
    return s
  }
  const hovering = () => hover !== null && state.pin === null
  function mapView() {
    const full = width >= 700,
      mob = small(),
      gList = paginate(context.groups, true)
    const current = context.byId.get(state.pin ?? hover)
    const chosenGroup = current || context.market
    const L = mob ? Math.min(137, width * 0.295) : Math.min(313, width * 0.318)
    const R = mob ? Math.min(126, width * 0.255) : width * 0.26,
      rx = width - R
    const gap = rx - L
    const cx = L + gap * (mob ? 0.56 : 0.553)
    const rad = Math.min(61, gap * (mob ? 0.214 : 0.197))
    const cap = mob ? 28 : 33,
      step = touch || mob ? 46 : 40
    const body = Math.max(touch || mob ? 460 : 406, step * gList.length)
    height = cap + body + 4
    const row = body / gList.length
    const slot = (i) => cap + row * (i + 0.5)
    let ribbons = '',
      labels = '',
      cals = ''
    const heading = full ? modeLabel().toUpperCase() + '  /  NET' : modeLabel().toUpperCase()
    labels += stamp(3, 18, heading) + stamp(width - 3, 18, mob ? 'STOCKS' : 'STOCKS  /  NET', 'end')
    if (!mob)
      labels += constrained(
        cx,
        18,
        current ? current.name.toUpperCase() : 'ESTIMATED FLOW',
        gap - 12,
        11,
        pal.sub,
        600,
        'middle',
      )
    else labels += text(cx, 18, unitTitle(), 11, pal.sub, 570, 'middle')
    const max = Math.max(1, ...gList.flatMap((g) => [g.p, g.n]))
    gList.forEach((g, i) => {
      const cy = slot(i),
        active = g.id === current?.id
      if (i > 0) labels += rule(cy - row / 2, 0, L - 1)
      labels += groupLabel(g, 0, cy, L - 1, active)
      hit(
        0,
        cy - row / 2,
        L,
        row,
        'pick:' + g.id,
        g.name + ', net ' + money(g.v) + ' cr, ' + multi(g.activity) + ' activity',
        g.id === state.pin,
      )
    })
    const sums = chosenGroup.p + chosenGroup.n
    for (const dir of [1, -1]) {
      const isIn = dir === 1,
        k = isIn ? 'p' : 'n'

      const cy = cap + body * (isIn ? 0.245 : 0.755)
      const slotHeight = body * 0.49
      const items = chosenGroup.members
        .map((i) => context.stocks[i])
        .filter((x) => dir * x.v > 0)
        .sort((a, b) => (b.v - a.v) * dir)
      const nRows = Math.min(items.length, 5)
      const stepRight = Math.min(slotHeight / Math.max(nRows, 1), mob ? 69 : 61)
      const largest = Math.max(...items.map((x) => Math.abs(x.v)), 1)
      const count = gList.length
      if (chosenGroup[k]) {
        const participating = gList.filter((g) => g[k] > 0)
        const pos = participating.reduce((s, g) => s + g[k], 0)
        let used = 0
        for (let i = 0; i < count; i++) {
          const g = gList[i],
            v = g[k]
          if (!v) continue
          const progress = (used + v / 2) / pos
          used += v
          const singled = current?.id === g.id
          const angle = singled ? 0 : scale(progress, -1.02, 1.02)
          const x = cx - Math.cos(angle) * rad,
            y = cy + Math.sin(angle) * rad
          const y0 = slot(i) - dir * (mob ? 4.6 : 5.8)
          const w = 1.5 + Math.sqrt(v / max) * (mob ? 9 : 14)
          const alpha = current && !singled ? 0.13 : 1
          ribbons += ribbon('join' + i + k, L + 1, y0, x + 3, y, dir * v, w, g.activity, alpha)
          labels += circle(L + 1, y0, mob ? 1.75 : 2.2, mark(dir), 'opacity="' + alpha + '"')
        }
      }
      cals += donut(
        cx,
        cy,
        rad,
        sums ? chosenGroup[k] / sums : 0,
        mark(dir),
        rad >= 49 ? (isIn ? 'INFLOW' : 'OUTFLOW') : isIn ? 'IN' : 'OUT',
        chosenGroup[k],
        items.length + ' stocks',
        dir,
      )
      if (items.length)
        hit(
          cx - rad,
          cy - rad,
          rad * 2,
          rad * 2,
          'hub:' + dir,
          'All ' + (isIn ? 'inflows' : 'outflows') + ', ' + nums(chosenGroup[k]) + ' crore',
        )
      if (!items.length) labels += text(width - 3, cy + 4, isIn ? 'No inflows' : 'No outflows', 11, pal.sub, 500, 'end')
      for (let i = 0; i < nRows; i++) {
        const rest = i === 4 && items.length > 5 ? items.length - 4 : 0,
          v = rest ? sum(items.slice(i).map((x) => x.v)) : items[i].v
        const y = cy + (i - (nRows - 1) / 2) * stepRight
        const angle = (i - (nRows - 1) / 2) * 0.395
        const x0 = cx + rad * Math.cos(angle),
          y0 = cy + rad * Math.sin(angle)
        ribbons += ribbon(
          'exit' + i + k,
          x0 - 3,
          y0,
          rx - 2,
          y,
          v,
          2 + Math.min(1.3, Math.sqrt(Math.abs(v) / largest)) * (mob ? 6 : 9),
          rest ? null : items[i].activity,
        )
        labels += circle(rx - 2, y, mob ? 1.9 : 2.6, mark(dir))
        labels += leaderLabel(items[i], v, rx, y, R, rest)
        hit(
          rx - 1,
          y - stepRight / 2,
          R + 1,
          stepRight,
          rest ? 'hub:' + dir : 'stock:' + items[i].id,
          rest
            ? 'See all ' + items.length + ' stocks'
            : items[i].name + ' ' + money(v) + ' crore, price ' + pct(items[i].price),
        )
      }
    }
    graph = defs() + ribbons + labels + cals
    signKey(
      mob
        ? 'Width = value · Speed = activity'
        : 'Wider streams show larger estimates · Faster dots show higher delivery activity',
    )
  }
  function drillView() {
    const mobile = small(),
      groups = paginate(context.groups, true)
    const span = touch || mobile ? 50 : 47,
      rr = Math.min(width * 0.081, 68)
    const pad = mobile ? 0 : Math.max(0, rr + 9 - (span * groups.length) / 2),
      start = 30 + pad
    height = start + span * groups.length + 4 + pad
    const cx = rr + 7,
      cy = start + (span * groups.length) / 2
    const gl = mobile ? 0 : width * 0.286,
      gw = mobile ? width * 0.495 : width * 0.36
    const sx = mobile ? width * 0.63 : width * 0.76,
      sw = width - sx
    const max = Math.max(1, ...groups.map((g) => Math.abs(g.v)))
    const m = context.market
    graph =
      defs() +
      stamp(gl + 3, 18, modeLabel().toUpperCase()) +
      stamp(width - 3, 18, mobile ? 'TOP STOCK' : 'LARGEST CONTRIBUTOR', 'end')
    if (!mobile) graph += stamp(cx, 18, 'UNIVERSE', 'middle')
    const active = context.byId.get(hover)
    groups.forEach((g, i) => {
      const y = start + (i + 0.5) * span,
        stock = context.stocks[g.best],
        alpha = active && active.id !== g.id ? 0.19 : 1
      const angle = (i / Math.max(1, groups.length - 1) - 0.5) * 1.54
      if (!mobile)
        graph += ribbon(
          'tree' + g.id,
          cx + rr * Math.cos(angle) - 3,
          cy + rr * Math.sin(angle),
          gl,
          y,
          g.v,
          2 + (Math.abs(g.v) / max) * 13,
          g.activity,
          alpha,
        )
      graph += ribbon(
        'lead' + g.id,
        gl + gw,
        y,
        sx,
        y,
        stock.v,
        2 + Math.min(9, (Math.abs(stock.v) / max) * 9),
        stock.activity,
        alpha,
      )
      graph +=
        rect(gl, y - span / 2 + 2, gw, span - 4, active?.id === g.id ? pal.sel : pal.surface, 7) +
        rect(gl, y - span / 2 + 6, 3, span - 12, mark(g.v), 1.5)
      graph += constrained(gl + 10, y - 3, gw < 176 ? shortName(g.name) : g.name, gw - 20, 12.4, pal.ink, 650)
      const detail = gw < 161 ? g.members.length + ' stocks' : g.members.length + ' stocks · ' + multi(g.activity)
      graph +=
        text(gl + 10, y + 12, detail, 11, pal.sub) + text(gl + gw - 7, y + 12, val(g.v), 11.7, tone(g.v), 620, 'end')
      graph += circle(sx, y, 2.6, mark(stock.v)) + leaderLabel(stock, stock.v, sx + 3, y, sw - 3)
      hit(
        gl,
        y - span / 2,
        gw,
        span,
        'drill:' + g.id,
        g.name + ', ' + g.members.length + ' stocks, ' + money(g.v) + ' crore',
      )
      hit(sx, y - span / 2, sw, span, 'stock:' + stock.id, stock.name + ' ' + money(stock.v) + ' crore')
    })
    if (!mobile)
      graph += donut(cx, cy, rr, m.p / (m.p + m.n || 1), pal.violet, 'NSE', m.v, m.members.length + ' stocks')
    signKey('Largest stock by absolute net flow · Activity uses matched stocks · ₹ cr')
  }
  const barMini = (x, y, w, value, max) => {
    const z = x + w / 2,
      amt = (Math.abs(value) / (max || 1)) * (w / 2 - 1)
    return (
      rect(x, y - 3, w, 6, pal.surface, 3) +
      rect(z - (value < 0 ? amt : 0), y - 3, amt, 6, mark(value), 2) +
      rect(z - 0.5, y - 6, 1, 12, pal.dash)
    )
  }
  function rotationView() {
    const mob = small(),
      gap = mob ? 3 : 6,
      left = width * (mob ? 0.305 : 0.26),
      tail = mob ? 0 : width * 0.243
    const cell = (width - left - tail) / 4,
      h = touch || mob ? 45 : 39,
      y0 = touch ? 49 : 37
    const allGroups = context.groups.map((g) => ({
      ...g,
      windows: lengths.map((k) => model.windowSummary(g.bucket, index(), k)),
    }))
    const groups = paginate(allGroups)
    const available = (i) => lengths[i] <= state.day + 1
    const max = periods.map((p, i) => Math.max(...allGroups.map((g) => Math.abs(g.windows[i].v || 0))))
    height = y0 + groups.length * h + 3
    graph = stamp(3, y0 / 2 + 4, modeLabel().toUpperCase())
    periods.forEach((p, j) => {
      const x = left + cell * j,
        on = state.period === j
      graph += text(x + cell / 2, y0 / 2 + 4, p + (on ? ' ↓' : ''), 12, on ? pal.accent : pal.sub, 660, 'middle')
      if (available(j)) hit(x, 0, cell, y0, 'sort:' + j, 'Sort by ' + p, on)
    })
    if (!mob) graph += stamp(width - tail + 10, y0 / 2 + 4, 'RANK Δ') + stamp(width - 3, y0 / 2 + 4, 'ACTIVITY', 'end')
    groups.forEach((g, i) => {
      const cy = y0 + h * (i + 0.5)
      const change = g.shift === null ? '—' : g.shift > 0 ? '↑' + g.shift : g.shift < 0 ? '↓' + -g.shift : '0'
      graph += constrained(
        2,
        cy + (mob ? -2 : 4),
        mob ? shortName(g.name) : g.name,
        left - 8,
        mob ? 11.5 : 13,
        pal.ink,
        630,
      )
      if (mob) graph += text(2, cy + 12, 'Rank ' + change, 11, tone(g.shift))
      if (!mob)
        graph +=
          text(width - tail + 11, cy + 4, change, 12, tone(g.shift), 600) +
          text(width - 3, cy + 4, multi(g.activity), 12, pal.ink, 600, 'end')
      hit(0, cy - h / 2, left, h, 'drill:' + g.id, g.name + ', open members')
      g.windows.forEach(({ v, count }, j) => {
        const x = left + cell * j
        if (v == null) {
          graph += text(x + cell / 2, cy + 4, '—', 12, pal.sub, 500, 'middle')
          return
        }
        const f = Math.abs(v) / Math.max(1, max[j])
        graph += rect(x + gap / 2, cy - h / 2 + 2, cell - gap, h - 4, mark(v), 5, 0.052 + 0.285 * Math.pow(f, 0.67))
        const s = sign(v) + (mob ? mini(v) : nums(v))
        graph += constrained(x + cell / 2, cy - 1, s, cell - gap - 3, mob ? 11.3 : 13, tone(v), 640, 'middle')
        graph += text(x + cell / 2, cy + 12, count + (mob ? '' : ' stocks'), 10, pal.sub, 500, 'middle')
        hit(
          x,
          cy - h / 2,
          cell,
          h,
          'cell:' + g.id + ':' + j,
          g.name + ' ' + periods[j] + ' ' + money(v) + ' crore, ' + count + ' complete stocks, trace flow',
        )
      })
    })
    signKey(
      '₹ cr · Each period uses complete stocks · Rank change uses matched stocks vs prior ' + periods[state.period],
    )
  }
  const groupFor = (id) => context.byId.get(id)
  function driverView(saved = false) {
    const cur = saved ? null : context.byId.get(state.pin)
    const base = saved ? [...stars] : (cur || context.market).members
    const items = base
      .map((i) => context.stocks[i])
      .filter((s) => s?.v != null && (!state.subset || s.v * state.subset > 0))
      .sort((a, b) => Math.abs(b.v) - Math.abs(a.v))

    const slim = small(),
      list = paginate(items)
    const summary = items.length ? stats(items.map((x) => x.id)) : null

    if (!list.length) {
      height = 150
      graph = text(width / 2, 69, saved ? 'No saved stocks' : 'No stocks on this side', 15, pal.ink, 650, 'middle')
      graph += text(
        width / 2,
        94,
        saved ? 'Stars on stock profiles appear here.' : 'Try another period or side.',
        12,
        pal.sub,
        500,
        'middle',
      )
      return
    }
    const max = Math.max(...items.map((s) => Math.abs(s.v)), 1)
    const barX = width * (slim ? 0.34 : 0.235),
      barW = width * (slim ? 0.36 : 0.31)
    const pX = width * 0.696,
      priorX = width * 0.84
    const h = touch || slim ? 49 : 44,
      start = 37
    const allGross = summary.p + summary.n
    height = start + h * list.length + 5
    graph =
      stamp(3, 23, 'STOCK') +
      stamp(barX + barW * 0.5, 23, slim ? 'WEIGHT' : 'CONTRIBUTION', 'middle') +
      stamp(width - 4, 23, 'NET ₹ CR', 'end')
    if (!slim) graph += stamp(pX, 23, 'PRICE', 'end') + stamp(priorX, 23, 'PRIOR', 'end')
    list.forEach((x, i) => {
      const cy = start + (i + 0.5) * h
      const share = allGross ? (Math.abs(x.v) / allGross) * 100 : 0
      graph += rule(cy - h / 2)
      graph += constrained(3, cy - 2, (stars.has(x.id) ? '★ ' : '') + x.name, barX - 8, slim ? 11.8 : 13, pal.ink, 650)
      graph += constrained(
        3,
        cy + 13,
        slim ? pct(x.price) : names[0][db[x.id].groups[0][0]],
        barX - 8,
        11.3,
        slim ? tone(x.price) : pal.sub,
        500,
      )
      graph +=
        barMini(barX, cy - 5, barW, x.v, max) +
        text(barX + barW / 2, cy + 13, share.toFixed(1) + '%', 11, pal.sub, 500, 'middle')
      if (!slim)
        graph +=
          text(pX, cy + 4, pct(x.price), 12.3, tone(x.price), 550, 'end') +
          text(priorX, cy + 4, val(x.old), 12.3, pal.sub, 500, 'end')
      graph +=
        text(width - 5, cy - 2, val(x.v), slim ? 12.3 : 13, tone(x.v), 680, 'end') +
        text(width - 5, cy + 13, multi(x.activity), 11.3, pal.sub, 500, 'end')
      hit(
        0,
        cy - h / 2,
        width,
        h,
        'stock:' + x.id,
        x.name + ' ' + money(x.v) + ' crore, ' + share.toFixed(1) + '% of gross flow',
      )
    })
    signKey('Weight = share of total absolute stock flows')
  }
  const running = (members) => {
    let vals = [0]
    for (let t = index() - win() + 1; t <= index(); t++) vals.push(vals.at(-1) + sum(members.map((i) => db[i].flow[t])))
    return vals
  }
  const trace = (pts, stroke, sw = 2.5) =>
    path(
      pts.map(([x, y], i) => (i ? 'L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1)).join(' '),
      stroke,
      sw,
      'stroke-linejoin="round" stroke-linecap="round"',
    )

  function chart(a, b, y, h, price = false) {
    const mobile = small(),
      l = mobile ? 42 : 57,
      r = width - 9,
      top = y + 36,
      bottom = y + h - 25
    const raw = price ? a : [...a, ...b]
    const bound = Math.max(1, Math.max(...raw.map(Math.abs)))
    const max =
      Math.ceil(bound / Math.pow(10, Math.floor(Math.log10(bound)) - 1)) *
      Math.pow(10, Math.floor(Math.log10(bound)) - 1)
    const hi = Math.max(...raw) >= 0 ? max : 0,
      lo = Math.min(...raw) < 0 ? -max : 0
    const yOf = (n) => bottom - ((n - lo) / (hi - lo || 1)) * (bottom - top),
      xOf = (i) => l + ((r - l) * i) / (a.length - 1)
    const tag = price ? 'Net delivery estimate · ₹ cr' : 'Cumulative net flow · ₹ cr'
    let s = text(1, y + 16, tag, 12.3, pal.ink, 640)
    const seq = hi > 0 && lo < 0 ? [hi, 0, lo] : [hi, (lo + hi) / 2, lo]
    for (const n of seq)
      s +=
        path(`M${l},${yOf(n)}H${r}`, n === 0 ? pal.dash : pal.line, n === 0 ? 1.3 : 1) +
        text(l - 5, yOf(n) + 4, (n < 0 ? '−' : '') + mini(n), 11, pal.sub, 500, 'end')
    const colors = price ? [tone(a.at(-1))] : [pal.violet, pal.second]
    const samples = price ? [a] : [a, b]
    samples.forEach((values, k) => {
      const pts = values.map((v, i) => [xOf(i), yOf(v)])
      const d = pts.map(([xx, yy], i) => (i ? 'L' : 'M') + xx + ' ' + yy).join(' ')
      s +=
        `<path fill="${colors[k]}" opacity="${price ? 0.09 : 0.055}" d="${d}L${r} ${yOf(0)}L${l} ${yOf(0)}Z"/>` +
        trace(pts, colors[k])
      if (values.length <= 7)
        for (const pt of pts) s += circle(...pt, 3.2, colors[k], `stroke="${pal.bg}" stroke-width="1.3"`)
      else s += circle(...pts.at(-1), 3.4, colors[k])
    })
    const ts = win() <= 1 ? [0, 1] : [0, Math.floor(win() / 2), win()]
    for (const i of ts)
      s += text(
        xOf(i),
        bottom + 18,
        dates[index() - win() + i] || 'Start',
        11,
        pal.sub,
        520,
        !i ? 'start' : i === win() ? 'end' : 'middle',
      )
    if (cursor !== null && cursor <= win()) {
      const j = cursor,
        xx = xOf(j)
      s += path(`M${xx},${top}V${bottom}`, pal.sub, 1, 'stroke-dasharray="3 3"')
      samples.forEach((v, k) => {
        s += circle(xx, yOf(v[j]), 4.6, colors[k], `stroke="${pal.bg}" stroke-width="2"`)
      })
      const tipw = mobile ? 109 : 128,
        tipx = xx > width * 0.59 ? xx - tipw - 8 : xx + 8,
        tipy = top + 4
      s += rect(tipx, tipy, tipw, price ? 48 : 67, pal.ink, 6)
      s += text(tipx + 9, tipy + 16, dates[index() - win() + j] || 'Start', 11, pal.bg, 560)
      samples.forEach((v, k) => {
        s +=
          circle(tipx + 12, tipy + 32 + 18 * k, 3.5, colors[k]) +
          text(tipx + 22, tipy + 36 + 18 * k, money(v[j]), 12, pal.bg, 630)
      })
    }
    hit(l, top - 8, r - l, bottom - top + 16, 'probe', 'Inspect a session. Use the left and right arrow keys.')
    return s
  }
  function compareView() {
    const stock = state.compareStocks
    const at = (i) => (stock ? context.stocks[i] : groupFor(i))
    const A = at(state.pair[0]),
      B = at(state.pair[1]),
      mob = small()
    const mid = width / 2
    graph = ''
    ;[A, B].forEach((g, j) => {
      const x = mid * j + 3
      graph += text(x, 29, money(g.v) + ' cr', mob ? 17 : 21, tone(g.v), 700)
      graph += text(x, 48, (stock ? 'Prior ' : 'Prior matched ') + money(g.old) + ' cr', 11.7, pal.sub)
    })
    const end = mob ? 286 : 306
    graph += chart(running(A.members), running(B.members), 65, end - 65)
    const data = [
      ...(!stock
        ? [
            ['Matched stocks', A.matched + ' / ' + A.members.length, B.matched + ' / ' + B.members.length],
            ['Matched now', money(A.comparable), money(B.comparable)],
          ]
        : []),
      [stock ? 'Change vs prior' : 'Matched change', money(A.delta), money(B.delta)],
      [stock ? 'Price change' : 'Median return', pct(A.price), pct(B.price)],
      ['Delivery activity', multi(A.activity), multi(B.activity)],
      ...(stock
        ? [
            [
              'Up sessions',
              chosen(A.id, index(), win()).filter((x) => x > 0).length + ' / ' + win(),
              chosen(B.id, index(), win()).filter((x) => x > 0).length + ' / ' + win(),
            ],
          ]
        : [
            ['Positive stocks', A.up + ' / ' + A.members.length, B.up + ' / ' + B.members.length],
            ['Top driver', ids[A.best], ids[B.best]],
          ]),
    ]
    const start = end + 18
    data.forEach(([name, x, y], i) => {
      const cy = start + 17 + i * 36
      graph +=
        rule(cy - 19) +
        constrained(2, cy + 3, x, width * 0.3, 12, pal.accent, 670) +
        text(mid, cy + 3, name, 11.5, pal.sub, 500, 'middle') +
        constrained(width - 2, cy + 3, y, width * 0.3, 12, pal.second, 670, 'end')
    })
    height = start + data.length * 36 + 1
    drawKey(
      [
        [pal.violet, A.name],
        [pal.second, B.name],
      ],
      '₹ crore',
    )
  }
  function stockView() {
    const x = context.stocks[state.detail],
      stk = db[x.id],
      m = small()
    const owner = groupFor(stk.groups[state.by][0])
    const comp = context.byId.has(state.pin) && currentSet.members.includes(x.id) ? currentSet : owner
    const side = comp ? (x.v >= 0 ? comp.p : comp.n) : null
    const share = side ? Math.abs(x.v) / side : 0
    const labels = ['Net estimate', 'Price change', 'Activity'],
      values = [money(x.v), pct(x.price), multi(x.activity)]
    graph = ''
    labels.forEach((s, i) => {
      const pos = [3, width * 0.405, width - 3][i],
        align = i === 2 ? 'end' : 'start'
      graph +=
        text(pos, 25, s, 11.5, pal.sub, 500, align) +
        text(pos, 47, values[i], m ? 17 : 20, [tone(x.v), tone(x.price), pal.ink][i], 680, align)
    })
    const prior = money(x.old),
      sideName = x.v >= 0 ? 'inflow' : 'outflow'
    graph += text(3, 72, 'Prior ' + periods[state.period] + '   ' + prior + ' cr', 11.4, pal.sub, 500)
    graph += text(
      width - 3,
      72,
      x.v * x.price < 0 ? 'Price and flow diverge' : x.v * x.old < 0 ? 'Flow reversal' : 'Change ' + money(x.delta),
      11.4,
      pal.accent,
      620,
      'end',
    )
    const end = m ? 291 : 320
    graph += chart(running([x.id]), null, 88, end - 88, true)
    if (comp) {
      graph +=
        constrained(
          2,
          end + 22,
          'Share of ' + (m ? shortName(comp.name) : comp.name) + ' ' + sideName,
          width - 62,
          12,
          pal.sub,
          550,
        ) + text(width - 2, end + 22, (100 * share).toFixed(1) + '%', 13, tone(x.v), 670, 'end')
      graph += rect(2, end + 34, width - 4, 7, pal.surface, 4) + rect(2, end + 34, (width - 4) * share, 7, mark(x.v), 4)
    } else graph += text(2, end + 22, 'No group in this selection', 12, pal.sub)
    const bottom = end + 67
    graph += text(2, bottom, 'Net flow by period · ₹ cr', 12, pal.ink, 630)
    periods.forEach((p, i) => {
      const w = width / 4,
        l = w * i,
        tot = total(x.id, index(), lengths[i])
      graph +=
        rect(l + 2, bottom + 12, w - 4, 54, state.period === i ? pal.sel : pal.surface, 6) +
        text(l + w / 2, bottom + 31, p, 11.5, state.period === i ? pal.accent : pal.sub, 640, 'middle') +
        constrained(l + w / 2, bottom + 51, val(tot), w - 8, 13, tone(tot), 660, 'middle')
      if (tot != null)
        hit(l, bottom + 12, w, 54, 'period:' + i, 'Show ' + p + ' ' + money(tot) + ' crore', state.period === i)
    })
    height = bottom + 70
    drawKey([[mark(x.v), 'Cumulative signed delivery value']], '₹ crore')
  }

  if (state.detail !== null) stockView()
  else if (state.view === 0) mapView()
  else if (state.view === 1) drillView()
  else if (state.view === 2) rotationView()
  else if (state.view === 3) compareView()
  else driverView(state.view === 5)
  return { graph, hits, height, legend, curves: nextCurves, count, page, limit }
}
