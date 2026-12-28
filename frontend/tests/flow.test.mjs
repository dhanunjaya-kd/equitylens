import test from 'node:test'
import assert from 'node:assert/strict'
import { buildHistory, cashNet, lengths } from '../src/flow/model.js'
import { draw } from '../src/flow/charts.js'

const dates = Array.from({ length: 145 }, (_, i) => new Date(Date.UTC(2026, 0, i + 1)).toISOString().slice(0, 10))
const cr = 1e7
function stock(symbol, values, ppm, sector = symbol, themes = []) {
  return {
    symbol,
    name: symbol,
    value: values.map((v) => (v == null ? null : v * cr)),
    ppm,
    sector,
    industry: 'Industry',
    themes,
  }
}
function history(stocks) {
  return buildHistory({ dates: dates.slice(0, stocks[0].value.length), stocks })
}

test('Flat days count for gross activity, with a separate prior period and compounded returns', () => {
  const m = history([stock('A', [1, 2, 4, 8], [10000, 10000, 0, -20000])])
  const g = m.snapshot(3, 2, 0).market
  assert.equal(g.v, -8)
  assert.equal(g.old, 3)
  assert.equal(g.delta, -11)
  assert.equal(g.activity, 4)
  assert.ok(Math.abs(g.price + 2) < 1e-7)
  assert.equal(m.snapshot(1, 2, 0).market.old, null)
  assert.deepEqual(m.series([0], 12, 3, 2), [3, 2, -8])
})
test('Incomplete stocks cannot contribute or fabricate a rank change', () => {
  const m = history([stock('A', [null, 0, 2, 0], [null, 1, 1, 0]), stock('B', [4, 2, 1, null], [1, 1, 1, null])])
  const { market, groups } = m.snapshot(3, 2, 0)
  assert.equal(market.v, 2)
  assert.deepEqual(market.members, [0])
  assert.equal(market.activity, null)
  assert.equal(market.old, null)
  assert.equal(groups[0].shift, null)
  assert.equal(m.total(1, 3, 1), null)
  assert.equal(m.total(0, 3, 1), 0)
  assert.equal(cashNet([null, -3, 3], 2, 2), 0)
  assert.equal(cashNet([null, -3, 3], 2, 3), null)
})
test('Overlapping themes count each member once in the overall estimate', () => {
  const m = history([
    stock('A', [3], [1], 'A', ['One', 'Two', 'Two']),
    stock('B', [2], [-1], 'B', ['Two']),
    stock('C', [4], [1]),
  ])
  const { market, groups } = m.snapshot(0, 1, 2)
  assert.deepEqual(
    groups.map((g) => g.v),
    [3, 1],
  )
  assert.deepEqual(market.members, [0, 1])
  assert.equal(market.v, 1)
  assert.equal(m.snapshot(0, 1, 0).market.v, 5)
})
test('Replay never reads future values or crosses a gap', () => {
  const m = history([stock('A', [1, null, 2, 4, 999], [1, null, 1, -1, 1])])
  assert.deepEqual(m.series([0], 5, 3, 1), [2, -4])
  assert.equal(m.total(0, 3, 2), -2)
  assert.equal(m.total(0, 3, 3), null)
})
const all = Array.from({ length: 26 }, (_, j) =>
  stock(
    'S' + j,
    dates.map((_, i) => i + j),
    dates.map((_, i) => ((j + i) % 3 ? 1000 : -900)),
    j ? 'G' + j : '<script>&',
  ),
)
const m = history(all)
function render(model, options = {}, width = 980) {
  const state = {
    view: 0,
    pin: null,
    by: 0,
    page: 0,
    day: model.dates.length - 1,
    period: 0,
    detail: null,
    pair: [0, 1],
    ...options,
  }
  const context = model.snapshot(state.day, lengths[state.period], state.by)
  return draw({
    model,
    context,
    state,
    width,
    stars: new Set([0]),
    touch: width < 400,
    isDark: width < 400,
    hover: null,
    cursor: 0,
    oldCurves: new Map(),
    uid: 'flowTest',
  })
}
test('Charts and touch targets stay finite on phones, on desktops and at the start of 3M replay', () => {
  for (const w of [274, 329, 615, 1114])
    for (const period of [0, 1, 2, 3])
      for (const view of [0, 1, 2, 3, 4, 5]) {
        const r = render(m, { view, period, day: 125 }, w)
        assert.doesNotMatch(r.graph, /NaN|Infinity|undefined|<script>/)
        assert.ok(r.height > 0 && r.hits.length)
        for (const h of r.hits) assert.ok(h.x >= 0 && h.x + h.w <= w + 0.1 && h.y >= 0 && h.y + h.h <= r.height + 0.1)
      }
  const detail = render(m, { detail: 0, period: 3 })
  assert.match(detail.graph, /&lt;script&gt;&amp;/)
  assert.doesNotMatch(detail.graph, /<script>/)
})
test('Highest and lowest group pagination still reaches every group', () => {
  const seen = [0, 1, 2].flatMap((page) =>
    render(m, { page })
      .hits.filter((x) => x.act.startsWith('pick:'))
      .map((x) => x.act),
  )
  assert.equal(seen.length, 26)
  assert.equal(new Set(seen).size, 26)
})
test('One flat stock and an empty watchlist produce valid charts', () => {
  const model = history([stock('X', [0], [0])])
  for (const view of [0, 1, 2, 4]) assert.doesNotMatch(render(model, { view }).graph, /NaN|Infinity/)
  assert.match(render(m, { view: 5, subset: -1, day: 1 }).graph, /No saved stocks/)
})

test('Both prior and current comparisons use exactly the same eligible stocks', () => {
  const model = history([
    stock('A', [2, 1], [1000, -1000], 'Tech'),
    stock('B', [null, 100], [null, 1000], 'Tech'),
    stock('C', [4, 3], [1000, 1000], 'Other'),
  ])
  const { groups, market } = model.snapshot(1, 1, 0)
  assert.equal(market.v, 102)
  assert.equal(market.comparable, 2)
  assert.equal(market.old, 6)
  assert.equal(market.matched, 2)
  assert.equal(market.delta, -4)
  assert.equal(market.activity, 4 / 6)
  assert.equal(groups[0].comparable, -1)
  assert.equal(groups[0].shift, 0)
  assert.deepEqual(model.windowSummary(groups[0].bucket, 1, 2), { v: 1, count: 1 })
  assert.deepEqual(model.windowSummary(groups[0].bucket, 1, 5), { v: null, count: 0 })
})

test('Bosch week ending Dec 24 reflects the split and bonus once', () => {
  const amounts = [59100 * 38551, 56600 * 37742, 54735 * 54263, 3270 * 985477, 2900 * 1313157]
  const ppm = [59100 / 57950, 56600 / 59100, 54735 / 56600, 3270 / 2736.75, 2900 / 3270].map((v) =>
    Math.round((v - 1) * 1e6),
  )
  const model = history([
    stock(
      'BOSCHLTD',
      amounts.map((v) => v / cr),
      ppm,
    ),
  ])
  const { market } = model.snapshot(4, 5, 0)
  assert.equal(market.price.toFixed(2), '0.09')
  assert.equal(market.v.toFixed(2), '-341.36')
  assert.equal(model.total(0, 3, 1).toFixed(2), '322.25')
})
