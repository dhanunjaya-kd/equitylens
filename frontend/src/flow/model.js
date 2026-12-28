// All series are oldest first. Prefix sums keep replay and group changes local.
// Missing sessions invalidate a window. An explicit zero is a real observation.
export const lengths = [1, 5, 21, 63]
export const periods = ['1D', '1W', '1M', '3M']
export const typeNames = ['Sectors', 'Industries', 'Themes']
export const sum = (a) => a.reduce((p, q) => p + q, 0)
const median = (a) => {
  if (!a.length) return null
  a.sort((a, b) => a - b)
  return (a[(a.length - 1) >> 1] + a[a.length >> 1]) / 2
}
const labels = {
  'Financial Services': 'Financials',
  'Information Technology': 'IT',
  'Fast Moving Consumer Goods': 'FMCG',
  'Automobile and Auto Components': 'Auto & parts',
  'Consumer Durables': 'Durables',
  'Capital Goods': 'Capital goods',
  'Oil Gas & Consumable Fuels': 'Oil & gas',
}
export const shorts = {
  ...labels,
  'Capital markets': 'Capital mkts',
  'Electric vehicles': 'EVs',
  'Rail equipment': 'Rail equip.',
  'Power equipment': 'Power equip.',
  'Auto components': 'Auto parts',
  'Data centres': 'Data centres',
  'Clean energy': 'Clean power',
  Consumption: 'Consumer',
}
export const val = (v) => (v == null ? '—' : sign(v) + nums(v))
export const sign = (v) => (v > 0 ? '+' : v < 0 ? '−' : '')
export const nums = (v) =>
  v !== 0 && Math.abs(v) < 0.005
    ? '<0.01'
    : Math.abs(v).toLocaleString('en-IN', { maximumFractionDigits: Math.abs(v) < 10 ? 2 : 0 })
export const money = (v) => (v == null ? '—' : sign(v) + '₹' + nums(v))
export const pct = (v) => (v == null ? '—' : sign(v) + Math.abs(v).toFixed(Math.abs(v) < 1 ? 2 : 1) + '%')
export const multi = (v) => (v == null ? '—' : v.toFixed(1) + '×')
export const paint = (v) => (v > 0 ? 'eq-up' : v < 0 ? 'eq-down' : '')
export function cashNet(rows, d, k) {
  if (!rows || d + 1 < k) return null
  const a = rows.slice(d - k + 1, d + 1)
  return a.length === k && a.every(Number.isFinite) ? sum(a) : null
}
function prefix(row) {
  const signed = [0],
    gross = [0],
    gaps = [0],
    change = [0],
    flow = []
  row.value.forEach((v, i) => {
    const ppm = row.ppm[i]
    const valid = Number.isFinite(v) && v >= 0 && Number.isFinite(ppm) && ppm > -1e6
    // Sum paise before converting to crore.
    const amount = valid ? Math.round(v * 100) : 0
    const delta = valid ? amount * Math.sign(ppm) : 0
    signed.push(signed[i] + delta)
    gross.push(gross[i] + amount)
    gaps.push(gaps[i] + Number(!valid))
    change.push(change[i] + (valid ? Math.log1p(ppm / 1e6) : 0))
    flow.push(valid ? delta / 1e9 : null)
  })
  return { signed, gross, gaps, change, flow }
}
export function buildHistory(data) {
  const names = [[], [], []],
    ids = [],
    lookup = new Map()
  const db = data.stocks.map((row, id) => {
    ids.push(row.symbol)
    lookup.set(row.symbol, id)
    const groups = [[row.sector || 'Unclassified'], [row.industry || 'Unclassified'], row.themes].map((keys, by) =>
      [...new Set(keys)].map((label) => {
        if (!names[by].includes(label)) names[by].push(label)
        return names[by].indexOf(label)
      }),
    )
    return { ...prefix(row), id, groups, name: row.symbol, company: row.name }
  })
  const dates = data.dates.map((d) =>
    new Date(d + 'T12:00:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }),
  )
  function total(i, d, k) {
    const a = db[i],
      lo = d + 1 - k
    if (!a || lo < 0 || d >= dates.length || a.gaps[lo] !== a.gaps[d + 1]) return null
    return (a.signed[d + 1] - a.signed[lo]) / 1e9
  }
  function aggregate(members, d, k) {
    let v = 0
    for (const i of members) {
      const amount = total(i, d, k)
      if (amount == null) return null
      v += amount
    }
    return v
  }
  function windowSummary(members, d, k) {
    let count = 0,
      value = 0
    for (const i of members) {
      const amount = total(i, d, k)
      if (amount != null) {
        value += amount
        count++
      }
    }
    return { v: count ? value : null, count }
  }
  function stats(members, d, k) {
    const valid = [],
      prices = []
    let p = 0,
      n = 0,
      up = 0,
      down = 0,
      best = null,
      peak = -1,
      gross = 0,
      base = 0,
      matched = 0,
      prior = 0,
      comparable = 0
    const hi = d + 1,
      lo = hi - k
    for (const i of members) {
      const v = total(i, d, k)
      if (v == null) continue
      valid.push(i)
      if (v > 0) {
        p += v
        up++
      }
      if (v < 0) {
        n -= v
        down++
      }
      const a = db[i]
      prices.push(Math.expm1(a.change[hi] - a.change[lo]) * 100)
      const before = total(i, d - k, k)
      if (before != null) {
        matched++
        comparable += v
        prior += before
        gross += a.gross[hi] - a.gross[lo]
        base += a.gross[lo] - a.gross[lo - k]
      }
      if (Math.abs(v) > peak) {
        best = i
        peak = Math.abs(v)
      }
    }
    const old = matched ? prior : null
    const v = valid.length ? p - n : null
    return {
      members: valid,
      v,
      old,
      matched,
      comparable: matched ? comparable : null,
      p,
      n,
      up,
      down,
      best,
      price: median(prices),
      activity: old != null && base > 0 ? gross / base : null,
      delta: old == null ? null : comparable - old,
    }
  }
  function snapshot(d, k, by) {
    const buckets = names[by].map(() => []),
      members = []
    const stocks = db.map((a) => {
      const row = { id: a.id, name: a.name, ...stats([a.id], d, k) }
      if (a.groups[by].length) {
        if (row.v !== null) members.push(a.id)
        a.groups[by].forEach((g) => buckets[g].push(a.id))
      }
      return row
    })
    const groups = buckets
      .map((bucket, id) => ({ name: names[by][id], id, bucket, ...stats(bucket, d, k) }))
      .filter((g) => g.members.length)
      .sort((a, b) => b.v - a.v)
    const prev = groups.filter((g) => g.old != null).sort((a, b) => b.old - a.old)
    const matchedNow = [...prev].sort((a, b) => b.comparable - a.comparable)
    groups.forEach((g, i) => {
      g.rank = i + 1
      g.shift = prev.length === groups.length ? prev.indexOf(g) - matchedNow.indexOf(g) : null
    })
    return { stocks, groups, market: stats(members, d, k), byId: new Map(groups.map((g) => [g.id, g])) }
  }
  const series = (members, n, d, k) => {
    const points = []
    for (let j = d; j >= k - 1 && points.length < n; j--) {
      const v = aggregate(members, j, k)
      if (v == null) break
      points.unshift(v)
    }
    return points
  }
  return { ids, names, dates, db, lookup, total, stats, series, snapshot, aggregate, windowSummary }
}
