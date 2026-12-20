// Last saved answers, kept on this device, for when EquityLens can't be reached
// (phone or tablet moved to another Wi-Fi / mobile data, or the PC went to sleep).
// Every successful read (GET) is saved; when the server stops answering, the saved copy is shown
// with a banner that says how old it is. Nothing is made up: a page never opened before shows an error.
import { useEffect, useState } from 'react'

const DB = 'eql-offline', STORE = 'r'
const MAX_ROWS = 400                // most recently saved answers kept
const MAX_CHARS = 3_000_000         // a single answer larger than this is not kept
const RESAVE_MS = 15_000            // a page that polls every few seconds is saved at most this often

let dbp = null
function db() {
  if (!dbp) {
    dbp = new Promise((resolve, reject) => {
      if (typeof indexedDB === 'undefined') { reject(new Error('no IndexedDB')); return }
      const q = indexedDB.open(DB, 2)
      q.onupgradeneeded = () => {
        // Earlier responses can contain diagnostics. Watchlists and settings live separately.
        if (q.result.objectStoreNames.contains(STORE)) q.result.deleteObjectStore(STORE)
        q.result.createObjectStore(STORE)
      }
      q.onsuccess = () => resolve(q.result)
      q.onerror = () => reject(q.error)
    })
    dbp.catch(() => { dbp = null })
  }
  return dbp
}

const lastSave = new Map()
let saves = 0

export async function save(path, text) {
  if (!text || text.length > MAX_CHARS) return
  const now = Date.now()
  if (now - (lastSave.get(path) || 0) < RESAVE_MS) return
  lastSave.set(path, now)
  try {
    const d = await db()
    d.transaction(STORE, 'readwrite').objectStore(STORE).put({ t: now, text }, path)
    if (++saves % 50 === 0) prune()
  } catch { /* storage full or blocked: the app works as before */ }
}

export async function load(path) {
  try {
    const d = await db()
    const row = await new Promise((resolve) => {
      const q = d.transaction(STORE, 'readonly').objectStore(STORE).get(path)
      q.onsuccess = () => resolve(q.result || null)
      q.onerror = () => resolve(null)
    })
    return row ? { t: row.t, body: JSON.parse(row.text) } : null
  } catch { return null }
}

async function prune() {
  try {
    const d = await db()
    const os = d.transaction(STORE, 'readwrite').objectStore(STORE)
    const rows = []
    os.openCursor().onsuccess = (e) => {
      const c = e.target.result
      if (c) { rows.push([c.key, c.value.t]); c.continue(); return }
      rows.sort((a, b) => b[1] - a[1]).slice(MAX_ROWS).forEach(([k]) => os.delete(k))
    }
  } catch { /* ignore */ }
}

export async function clearSaved() {
  lastSave.clear()
  try { const d = await db(); d.transaction(STORE, 'readwrite').objectStore(STORE).clear() } catch { /* ignore */ }
}

// ---------------------------------------------------------------- reachability
const state = { offline: false, oldest: null, back: false }
const subs = new Set()
const emit = () => subs.forEach((f) => f({ ...state }))
let probe = null

export function reachable(ms = 3000) {
  const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null
  const timer = setTimeout(() => ctrl && ctrl.abort(), ms)
  return fetch('/api/health', { cache: 'no-store', signal: ctrl ? ctrl.signal : undefined })
    .then((r) => r.ok).catch(() => false).finally(() => clearTimeout(timer))
}

export function isOffline() { return state.offline }

export function markOffline(savedAt) {
  const was = state.offline
  state.offline = true; state.back = false
  if (savedAt && (!state.oldest || savedAt < state.oldest)) state.oldest = savedAt
  if (!was || savedAt) emit()
  if (!probe) {
    probe = setInterval(async () => { if (await reachable()) markOnline() }, 10_000)
  }
}

export function markOnline() {
  if (!state.offline) return
  clearInterval(probe); probe = null
  state.offline = false; state.oldest = null; state.back = true
  emit()
  window.dispatchEvent(new Event('eql-online'))
  setTimeout(() => { if (state.back) { state.back = false; emit() } }, 10_000)
}

if (typeof window !== 'undefined') {
  window.addEventListener('online', async () => { if (state.offline && await reachable()) markOnline() })
  window.addEventListener('offline', () => markOffline(null))
}

export function useOffline() {
  const [s, setS] = useState({ ...state })
  useEffect(() => { subs.add(setS); setS({ ...state }); return () => subs.delete(setS) }, [])
  return s
}
