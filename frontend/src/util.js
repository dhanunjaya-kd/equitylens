import { clearSaved, isOffline, load, markOffline, markOnline, reachable, save } from './offline'

const SLOW = Symbol('slow')
const NO_SAVE = /^\/api\/(stream|report)\//            // live streams and PDF downloads are never kept
const OFFLINE_MSG = "Can't reach EquityLens right now, and this wasn't opened on this device before."

// A read the server can't answer: the last saved copy, or an honest error.
async function fallback(path) {
  const hit = await load(path)
  if (hit) { markOffline(hit.t); return hit }
  markOffline(null)
  return null
}

export async function api(path, opts = {}) {
  const read = !opts.method || opts.method === 'GET'
  const keep = read && !opts.body && !NO_SAVE.test(path)
  let r
  if (!keep) {
    r = await fetch(path, opts)
  } else {
    const p = fetch(path, opts)
    p.catch(() => {})
    try {
      // On another network the request just hangs: after a short wait, check whether the server is there at all.
      r = await Promise.race([p, new Promise((res) => setTimeout(() => res(SLOW), isOffline() ? 1500 : 6000))])
      if (r === SLOW) {
        if (!(await reachable())) { const hit = await fallback(path); if (hit) return hit.body; throw new Error(OFFLINE_MSG) }
        r = await p
      }
    } catch (e) {
      if (e.message === OFFLINE_MSG) throw e
      const hit = await fallback(path)                     // network error: no route to the PC
      if (hit) return hit.body
      throw new Error(OFFLINE_MSG)
    }
    if ([502, 503, 504].includes(r.status)) {
      const hit = await fallback(path)
      if (hit) return hit.body
    }
  }
  let body = null, text = null
  try { text = await r.text(); body = JSON.parse(text) } catch { /* not json */ }
  if (r.status === 401 && body && body.login) window.dispatchEvent(new Event('eql-login'))
  if (!r.ok) throw new Error((body && body.detail) || `Request failed (${r.status})`)
  if (keep) { markOnline(); if (body !== null) save(path, text) }
  return body
}

export async function streamSse(path, opts = {}, onEvent = () => {}) {
  const r = await fetch(path, opts)
  if (r.status === 401) { window.dispatchEvent(new Event('eql-login')); throw new Error('Please sign in') }
  if (!r.ok) {
    let body = null
    try { body = await r.json() } catch { /* ignore */ }
    throw new Error((body && body.detail) || `Request failed (${r.status})`)
  }
  const reader = r.body.getReader()
  const dec = new TextDecoder()
  let buf = '', done = null
  while (true) {
    const { value, done: eof } = await reader.read()
    if (eof) break
    buf += dec.decode(value, { stream: true })
    const parts = buf.split('\n\n')
    buf = parts.pop() || ''
    for (const part of parts) {
      const line = part.split('\n').find((l) => l.startsWith('data:'))
      if (!line) continue
      const ev = JSON.parse(line.slice(5).trim())
      if (ev.type === 'error') throw new Error(ev.error || 'Stream failed')
      onEvent(ev)
      if (ev.type === 'done') done = ev.result
    }
  }
  return done
}

// ---- market (🇮🇳 IND / 🇺🇸 US) and currency
const readLS = (k, d) => { try { return localStorage.getItem(k) || d } catch { return d } }
let MARKET = readLS('eql_market', 'IN')
let CUR = { code: 'INR', symbol: '₹', unit: 'Cr' }
export const getMarket = () => MARKET
export const setMarketLS = (m) => { MARKET = m; try { localStorage.setItem('eql_market', m) } catch { /* ignore */ } }
export const setCurrency = (c) => { CUR = c || { code: 'INR', symbol: '₹', unit: 'Cr' } }
export const cur = () => CUR.symbol
export const unitLabel = () => (CUR.code === 'USD' ? '$ M' : '₹ Cr')
export const unitWords = () => (CUR.code === 'USD' ? 'US$ million' : '₹ crore')
export const isUS = (sym) => String(sym || '').toUpperCase().startsWith('US:')
export const ticker = (sym) => String(sym || '').replace(/^US:/i, '')
export const flag = (sym) => (isUS(sym) ? '🇺🇸' : '🇮🇳')
export const marketCurrency = (m) => (m === 'US' ? { code: 'USD', symbol: '$', unit: 'M' } : { code: 'INR', symbol: '₹', unit: 'Cr' })

const nf = () => new Intl.NumberFormat(CUR.code === 'USD' ? 'en-US' : 'en-IN', { maximumFractionDigits: 0 })
const nf2 = () => new Intl.NumberFormat(CUR.code === 'USD' ? 'en-US' : 'en-IN', { maximumFractionDigits: 2 })

export const ok = (v) => v !== null && v !== undefined && !Number.isNaN(v)
export const num = (v, d = 0) => (ok(v) ? (d ? nf2().format(+(+v).toFixed(d)) : nf().format(v)) : '—')
export const pct = (v, d = 1) => (ok(v) ? `${(+v).toFixed(d)}%` : '—')
export const x = (v, d = 2) => (ok(v) ? `${(+v).toFixed(d)}x` : '—')
export const rs = (v, d = 0) => (ok(v) ? `${CUR.symbol}${num(v, d)}` : '—')
export const cr = (v) => {
  if (!ok(v)) return '—'
  if (CUR.code === 'USD') {
    if (Math.abs(v) >= 1e6) return `$${(v / 1e6).toFixed(2)} T`
    if (Math.abs(v) >= 1e3) return `$${(v / 1e3).toFixed(1)} B`
    return `$${nf().format(v)} M`
  }
  if (Math.abs(v) >= 100000) return `₹${(v / 100000).toFixed(2)} L Cr`
  return `₹${nf().format(v)} Cr`
}
export const signed = (v, d = 1, unit = '') => (ok(v) ? `${v > 0 ? '+' : ''}${(+v).toFixed(d)}${unit}` : '—')

export function scoreColor(s) {
  if (!ok(s)) return 'var(--neutral)'
  if (s >= 75) return 'var(--good)'
  if (s >= 60) return 'var(--ok)'
  if (s >= 45) return 'var(--warn)'
  return 'var(--bad)'
}

export function ago(ts) {
  if (!ts) return ''
  const s = Date.now() / 1000 - ts
  if (s < 90) return 'just now'
  if (s < 3600) return `${Math.round(s / 60)} min ago`
  if (s < 86400) return `${Math.round(s / 3600)} h ago`
  return `${Math.round(s / 86400)} d ago`
}

// --- saved lists: kept in this browser, and copied to your account when sign-in is on
// browser key -> account key
export const SYNC = { eql_watch: 'watchlist', eql_recent: 'recent', eql_screens: 'screens', eql_over2: 'chart_over', eql_panes: 'chart_panes', eql_notes: 'notes', eql_term_draw: 'term_draw', eql_term_watch_v2: 'term_watch', eql_term_alerts: 'price_alerts' }
let ME = null
const timers = {}
export const me = () => ME
export const setMe = (u) => { ME = u }
const push = (k) => {
  if (!ME || !SYNC[k]) return
  clearTimeout(timers[k])
  timers[k] = setTimeout(() => {
    const v = localStorage.getItem(k)
    api(`/api/me/data/${SYNC[k]}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: v ?? 'null' }).catch(() => {})
  }, 700)
}
export const saveLocal = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)) } catch { /* private mode */ } ; push(k) }
const read = (k) => { try { return JSON.parse(localStorage.getItem(k) || '[]') } catch { return [] } }
const write = saveLocal

// After sign-in: the account's copy replaces this browser's. Lists that exist only in this browser are kept aside
// (eql_device_backup) so My account can offer to add them; nothing is copied without asking.
export async function loadAccountData(user) {
  setMe(user)
  const data = await api('/api/me/data')
  const backup = {}
  for (const [k, key] of Object.entries(SYNC)) {
    const local = localStorage.getItem(k)
    if (data[key] !== undefined) localStorage.setItem(k, JSON.stringify(data[key]))
    else if (local && local !== '[]' && local !== '{}') { backup[k] = local; localStorage.removeItem(k) }
  }
  const old = JSON.parse(localStorage.getItem('eql_device_backup') || '{}')
  if (Object.keys(backup).length) localStorage.setItem('eql_device_backup', JSON.stringify({ ...old, ...backup }))
  window.dispatchEvent(new Event('eql-data'))
}
export const deviceBackup = () => { try { return JSON.parse(localStorage.getItem('eql_device_backup') || '{}') } catch { return {} } }
export async function importDeviceBackup() {
  const b = deviceBackup()
  for (const [k, raw] of Object.entries(b)) {
    let mine, theirs
    try { mine = JSON.parse(localStorage.getItem(k) || 'null'); theirs = JSON.parse(raw) } catch { continue }
    let merged = theirs
    if (k === 'eql_watch') merged = mergeWatch(mine, theirs)
    else if (Array.isArray(theirs) && Array.isArray(mine)) {          // lists: keep the account's items first, add the new ones
      const key = (x) => (x && (x.symbol || x.name)) || JSON.stringify(x)
      const seen = new Set(mine.map(key))
      merged = [...mine, ...theirs.filter((x) => !seen.has(key(x)))]
    } else if (mine && typeof mine === 'object' && !Array.isArray(mine)) merged = { ...theirs, ...mine }
    localStorage.setItem(k, JSON.stringify(merged))
    push(k)
  }
  localStorage.removeItem('eql_device_backup')
  window.dispatchEvent(new Event('eql-data'))
}
export const dropDeviceBackup = () => { localStorage.removeItem('eql_device_backup') }
export async function signOut() {
  try { await api('/api/auth/logout', { method: 'POST' }) } catch { /* already signed out */ }
  for (const k of Object.keys(SYNC)) localStorage.removeItem(k)         // the next person on this device sees none of it
  await clearSaved()                                                     // nor the saved offline copies
  window.location.hash = '#/'
  window.location.reload()
}
// Watchlists: up to 10 named lists. Stored as { v: 2, active, lists: [{ id, name, items: [{ symbol, name, added, price }] }] }.
// The old single list (an array) becomes the first list, "My watchlist".
export const MAX_LISTS = 10
export const normWatch = (raw) => {
  if (Array.isArray(raw)) return { v: 2, active: 'w1', lists: [{ id: 'w1', name: 'My watchlist', items: raw.filter((x) => x && x.symbol) }] }
  if (raw && raw.v === 2 && Array.isArray(raw.lists) && raw.lists.length) return raw
  return { v: 2, active: 'w1', lists: [{ id: 'w1', name: 'My watchlist', items: [] }] }
}
const wget = () => { try { return normWatch(JSON.parse(localStorage.getItem('eql_watch') || '[]')) } catch { return normWatch([]) } }
const wset = (d) => { write('eql_watch', d); window.dispatchEvent(new Event('eql-watch')) }
const wedit = (fn) => { const d = wget(); fn(d); wset(d); return d }
const today = () => new Date().toISOString().slice(0, 10)
export const watchlist = {
  data: wget,
  lists: () => wget().lists,
  active: () => { const d = wget(); return d.lists.find((l) => l.id === d.active) || d.lists[0] },
  setActive: (id) => wedit((d) => { d.active = id }),
  // every stock in any list, once, in list order (used by Calendar, Smart Money, ...)
  all: () => { const seen = new Set(); const out = []; wget().lists.forEach((l) => l.items.forEach((i) => { if (!seen.has(i.symbol)) { seen.add(i.symbol); out.push(i) } })); return out },
  has: (s) => wget().lists.some((l) => l.items.some((i) => i.symbol === s)),
  listsWith: (s) => wget().lists.filter((l) => l.items.some((i) => i.symbol === s)).map((l) => l.id),
  create: (name) => {
    let id = null
    wedit((d) => {
      if (d.lists.length >= MAX_LISTS) return
      id = `w${Date.now().toString(36)}`
      d.lists.push({ id, name: String(name || 'New list').trim().slice(0, 40) || 'New list', items: [] })
      d.active = id
    })
    return id
  },
  rename: (id, name) => wedit((d) => { const l = d.lists.find((x) => x.id === id); if (l && String(name).trim()) l.name = String(name).trim().slice(0, 40) }),
  remove: (id) => wedit((d) => {
    d.lists = d.lists.filter((l) => l.id !== id)
    if (!d.lists.length) d.lists = normWatch([]).lists
    if (!d.lists.some((l) => l.id === d.active)) d.active = d.lists[0].id
  }),
  add: (id, s, name, price) => wedit((d) => {
    const l = d.lists.find((x) => x.id === id)
    if (l && !l.items.some((i) => i.symbol === s)) l.items.unshift({ symbol: s, name, added: today(), price: price ?? null })
  }),
  drop: (id, s) => wedit((d) => { const l = d.lists.find((x) => x.id === id); if (l) l.items = l.items.filter((i) => i.symbol !== s) }),
  moveTo: (from, to, s, copy = false) => wedit((d) => {
    const a = d.lists.find((x) => x.id === from), b = d.lists.find((x) => x.id === to)
    const it = a?.items.find((i) => i.symbol === s)
    if (!a || !b || !it || a === b) return
    if (!b.items.some((i) => i.symbol === s)) b.items.unshift({ ...it })
    if (!copy) a.items = a.items.filter((i) => i.symbol !== s)
  }),
  reorder: (id, from, to) => wedit((d) => {
    const l = d.lists.find((x) => x.id === id)
    if (!l || from === to || from < 0 || to < 0 || from >= l.items.length || to >= l.items.length) return
    const [x] = l.items.splice(from, 1)
    l.items.splice(to, 0, x)
  }),
  // old one-tap star: add to / remove from the active list
  toggle: (s, name, price) => { const a = watchlist.active(); if (a.items.some((i) => i.symbol === s)) watchlist.drop(a.id, s); else watchlist.add(a.id, s, name, price) },
}
// merge two watchlist stores (device + account): lists with the same name are joined, the rest added (max 10)
export const mergeWatch = (mine, theirs) => {
  const a = normWatch(mine), b = normWatch(theirs)
  b.lists.forEach((l) => {
    const same = a.lists.find((x) => x.name.toLowerCase() === l.name.toLowerCase())
    if (same) { const have = new Set(same.items.map((i) => i.symbol)); same.items.push(...l.items.filter((i) => !have.has(i.symbol))) }
    else if (a.lists.length < MAX_LISTS) a.lists.push({ ...l, id: a.lists.some((x) => x.id === l.id) ? `w${Date.now().toString(36)}${a.lists.length}` : l.id })
  })
  return a
}
export const recent = {
  all: () => read('eql_recent'),
  add: (s, name) => write('eql_recent', [{ symbol: s, name }, ...read('eql_recent').filter((r) => r.symbol !== s)].slice(0, 8)),
}

// hash routing:  #/  #/stock/TCS  #/rankings  #/watch  #/compare?s=A,B
export function parseHash(hash = window.location.hash) {
  const h = decodeURIComponent(hash.replace(/^#\/?/, ''))
  const [path, query] = h.split('?')
  const parts = path.split('/').filter(Boolean)
  const params = new URLSearchParams(query || '')
  if (parts[0] === 'stock' && parts[1]) return { page: 'stock', symbol: parts[1].toUpperCase(), tab: parts[2] || 'overview' }
  if (parts[0] === 'rankings') return { page: 'rankings' }
  if (parts[0] === 'watch') return { page: 'watch' }
  if (parts[0] === 'screener') return { page: 'screener' }
  if (parts[0] === 'movers') return { page: 'movers' }
  if (parts[0] === 'heatmap') return { page: 'heatmap', sector: parts[1] ? decodeURIComponent(parts[1]) : '' }
  if (parts[0] === 'premarket') return { page: 'premarket' }
  if (parts[0] === 'account') return { page: 'account' }
  if (parts[0] === 'guide') return { page: 'guide' }
  if (parts[0] === 'portfolio') return { page: 'portfolio' }
  if (parts[0] === 'funds') return { page: 'funds', code: parts[1] || '' }
  if (parts[0] === 'myfunds') return { page: 'myfunds' }
  if (parts[0] === 'bonds') return { page: 'bonds' }
  if (parts[0] === 'etfs') return { page: 'etfs' }
  if (parts[0] === 'fundsguide') return { page: 'fundsguide' }
  if (parts[0] === 'fundcompare') return { page: 'fundcompare', codes: parts[1] || '' }
  if (parts[0] === 'fundleaders') return { page: 'fundleaders', category: parts.slice(1).join('/') }
  if (parts[0] === 'money') return { page: 'money', tab: parts[1] }
  if (parts[0] === 'fiidii') return { page: 'fiidii', tab: parts[1] }
  if (parts[0] === 'news') return { page: 'news' }
  if (parts[0] === 'ipo') return { page: 'ipo', tab: parts[1] || 'all' }
  if (parts[0] === 'terminal') return { page: 'terminal' }
  if (parts[0] === 'scanners') return { page: 'scanners' }
  if (parts[0] === 'patterns') return { page: 'patterns' }
  if (parts[0] === 'dashboard') return { page: 'dashboard' }
  if (parts[0] === 'calendar') return { page: 'calendar', tab: parts[1] || 'results' }
  if (parts[0] === 'settings') return { page: 'settings', tab: parts[1] || '' }
  if (parts[0] === 'compare') return { page: 'compare', symbols: (params.get('s') || '').split(',').filter(Boolean) }
  return { page: 'home' }
}
// One page = one step in the history. Tabs inside a page (a stock's Chart / Financials, Smart Money's tabs…)
// replace the current step, so Back goes to the page you came from, not through every tab.
export const routeKey = (r) => (r.page === 'stock' ? `stock:${r.symbol}` : r.page === 'funds' && r.code ? `funds:${r.code}` : r.page)
let lastIdx = 0
export const navIdx = () => {
  const st = window.history.state
  return st && typeof st.eqlIdx === 'number' ? st.eqlIdx : null
}
export function syncNavIdx() {          // a link, a typed address or the first load: give this step its number
  const i = navIdx()
  if (i === null) { try { window.history.replaceState({ ...(window.history.state || {}), eqlIdx: lastIdx + (window.location.hash.length > 2 ? 1 : 0) }, '') } catch { /* ignore */ } }
  lastIdx = navIdx() ?? 0
  return lastIdx
}
export const go = (path, opts = {}) => {
  const url = '#/' + path
  if (url === window.location.hash) return
  const replace = opts.replace ?? routeKey(parseHash(url)) === routeKey(parseHash())
  const cur = navIdx() ?? lastIdx
  try {
    if (replace) window.history.replaceState({ eqlIdx: cur }, '', url)
    else window.history.pushState({ eqlIdx: cur + 1 }, '', url)
    lastIdx = replace ? cur : cur + 1
    window.dispatchEvent(new HashChangeEvent('hashchange'))
  } catch {
    window.location.hash = url
  }
}
export const canGoBack = () => (navIdx() ?? 0) > 0
export const goBack = () => { if (canGoBack()) window.history.back(); else go('', { replace: true }) }

export const isDesktop = () => typeof window !== 'undefined' && window.matchMedia('(min-width: 1100px)').matches

// ---- theme (dark / light)
export const cssVar = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim() || '#888'
export const logoUrl = (sym, name = '') => `/api/logo/${encodeURIComponent(sym)}${name ? `?name=${encodeURIComponent(name)}` : ''}`

// 🎯 F&O-only switch (India): one setting shared by every list page
// NSE F&O exists only in the Indian view: in the US view the switch is hidden, so it must not filter anything there
export const getFno = () => getMarket() === 'IN' && readLS('eql_fno', '0') === '1'
export const setFnoLS = (v) => { try { localStorage.setItem('eql_fno', v ? '1' : '0') } catch { /* ignore */ } ; window.dispatchEvent(new Event('eql-fno')) }

// 🏛️ Stock list (India): NIFTY 50 · NIFTY 100 · NIFTY 500 · All NSE — shared by every list page
export const UNIVERSES = [['N50', 'NIFTY 50'], ['N100', 'NIFTY 100'], ['N500', 'NIFTY 500'], ['ALL', 'All NSE']]
export const getUniv = () => readLS('eql_univ', 'N500')
export const setUnivLS = (v) => { try { localStorage.setItem('eql_univ', v) } catch { /* ignore */ } ; window.dispatchEvent(new Event('eql-univ')) }
export const inUniv = (row, u) => u === 'ALL' || !row.idx || row.idx.includes(u)
// 🇺🇸 stock lists: S&P 500 and Nasdaq-100 have daily history; All US adds Nasdaq's daily snapshot (1D only)
export const US_UNIVERSES = [['SP500', 'S&P 500'], ['NDX', 'Nasdaq-100'], ['ALL', 'All US']]
export const getUsUniv = () => { const v = readLS('eql_us_univ', 'SP500'); return US_UNIVERSES.some((x) => x[0] === v) ? v : 'SP500' }
export const setUsUnivLS = (v) => { try { localStorage.setItem('eql_us_univ', v) } catch { /* private mode */ } window.dispatchEvent(new Event('eql-us-univ')) }
export const usUnivLabel = (u) => (US_UNIVERSES.find((x) => x[0] === u) || [u, u])[1]
export const univLabel = (u) => (UNIVERSES.find((x) => x[0] === u) || [u, u])[1]

// ---- data sources: hidden everywhere by default; Settings -> Data sources shows them (at the end of each page / section)
export const sourcesShown = () => readLS('eql_sources', 'off') === 'on'
export const applySources = (on = sourcesShown()) => { if (typeof document !== 'undefined') document.documentElement.dataset.src = on ? 'on' : 'off' }
export const setSourcesShown = (on) => { try { localStorage.setItem('eql_sources', on ? 'on' : 'off') } catch { /* ignore */ } applySources(on) }
applySources()
