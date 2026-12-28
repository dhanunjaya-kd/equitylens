import { createContext, useContext, useEffect, useRef, useState } from 'react'
import { api } from './util'

// Several screens stay mounted for Back. Refresh only the one in view.
export const ActivePage = createContext(true)

// Reload an open report after sleep, on reconnect and when returning via Back.
// Keep the last good response on errors, but never carry it across URLs.
export function useFeed(path, interval = 300000) {
  const [state, set] = useState({})
  const pending = useRef(null)
  const data = state.path === path ? state.data : null
  const load = async () => {
    if (!path || pending.current?.path === path) return
    const request = { path }
    pending.current = request
    try {
      const result = await api(path)
      if (pending.current === request) set({ path, data: result })
    } catch (e) {
      if (pending.current === request) set({ path, data, error: e.message })
    } finally {
      if (pending.current === request) pending.current = null
    }
  }
  useEffect(() => {
    load()
    return () => { pending.current = null }
  }, [path])
  useRefresh(load, path ? (typeof interval === 'function' ? interval(data) : interval) : 0)
  return [data, state.path === path ? state.error : null, load]
}

export function useRefresh(load, interval = 60000) {
  const active = useContext(ActivePage)
  const latest = useRef(load)
  latest.current = load
  const wasActive = useRef(active)
  useEffect(() => {
    const resumed = active && !wasActive.current
    wasActive.current = active
    if (!active || !interval) return
    let busy = false
    const refresh = async () => {
      if (document.hidden || busy || !navigator.onLine) return
      busy = true
      try { await latest.current() } finally { busy = false }
    }
    if (resumed) refresh()
    const timer = setInterval(refresh, interval)
    document.addEventListener('visibilitychange', refresh)
    window.addEventListener('online', refresh)
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', refresh)
      window.removeEventListener('online', refresh)
    }
  }, [active, interval])
}
