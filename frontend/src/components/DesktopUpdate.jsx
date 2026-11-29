import React, { useEffect, useRef, useState } from 'react'

const local = ['localhost', '127.0.0.1', '[::1]'].includes(window.location.hostname)
const endpoint = '/api/desktop-update'

export default function DesktopUpdate() {
  const [status, setStatus] = useState({})
  const [error, setError] = useState('')
  const submitted = useRef(false)

  useEffect(() => {
    if (!local) return
    let active = true
    let timer
    async function poll() {
      let delay = 30000
      try {
        const reply = await fetch(endpoint, { cache: 'no-store' })
        if (!active || [401, 403, 404].includes(reply.status)) return
        if (!reply.ok) throw new Error('Waiting for EquityLens')
        const next = await reply.json()
        if (!active || next.phase === 'disabled') return
        if (submitted.current && !['waiting', 'restarting'].includes(next.phase)) {
          window.location.reload()
          return
        }
        setStatus(next)
        if (next.phase !== 'idle') delay = 3000
      } catch {
        if (submitted.current) delay = 1500
      }
      if (active) timer = setTimeout(poll, delay)
    }
    poll()
    return () => { active = false; clearTimeout(timer) }
  }, [])

  async function apply() {
    if (submitted.current) return
    submitted.current = true
    setError('')
    try {
      const reply = await fetch(endpoint + '/apply', { method: 'POST', headers: { 'X-EquityLens-Update': '1' } })
      if (!reply.ok) throw new Error((await reply.json()).detail || 'Update could not start')
      setStatus(await reply.json())
    } catch (err) {
      submitted.current = false
      setError(err.message)
    }
  }

  if (status.phase === 'ready') {
    return <span><button className="btn" type="button" title={status.target} onClick={apply}>
      {status.busy ? 'Update after scan' : 'Update & restart'}
    </button>{error && <small role="alert">{error}</small>}</span>
  }
  const label = { downloading: 'Downloading update…', waiting: 'Finishing scans…',
    restarting: 'Restarting…', error: 'Update check failed' }[status.phase]
  return label ? <span className="small muted" role="status" title={status.message || status.target}>{label}</span> : null
}
