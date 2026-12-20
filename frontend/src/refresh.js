import { createContext, useContext, useEffect, useRef } from 'react'

// Several screens stay mounted for Back. Refresh only the one in view.
export const ActivePage = createContext(true)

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
