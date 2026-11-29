import React, { useEffect, useRef, useState } from 'react'

const local = ['localhost', '127.0.0.1', '[::1]'].includes(window.location.hostname)
const endpoint = '/api/desktop-update'

export default function DesktopUpdate() {
  const [status, setStatus] = useState({})
  const [error, setError] = useState('')
  const [open, setOpen] = useState(false)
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
        if (submitted.current && !['waiting', 'installing', 'restarting'].includes(next.phase)) {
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

  const n = status.behind || status.commits?.length || 0
  if (status.phase === 'ready') {
    const label = status.busy ? 'Update after scan' : 'Update & restart'
    if (status.mode !== 'git') {
      return <span><button className="btn" type="button" title={status.target} onClick={apply}>{label}</button>
        {error && <small role="alert">{error}</small>}</span>
    }
    return <span className="upd">
      <button className="btn primary small" type="button" onClick={() => setOpen(!open)} title="New changes on GitHub">
        ⬆ Update available{n ? ` · ${n} change${n === 1 ? '' : 's'}` : ''}
      </button>
      {open && <div className="upd-list" role="dialog">
        <b>What's new</b>
        <ul className="small">{(status.commits || []).map((c) => <li key={c.sha}>{c.title} <span className="muted">· {String(c.date || '').slice(0, 10)}</span></li>)}</ul>
        {n > (status.commits || []).length && <div className="small muted">…and {n - status.commits.length} more.</div>}
        <div className="small muted" style={{ marginBottom: 8 }}>
          {status.busy ? 'A scan is running: the update waits for it to finish, then restarts. ' : 'EquityLens restarts with the new version in a few seconds. '}
          {status.packages ? 'New Python packages are installed first (1–3 minutes). ' : ''}Your data, settings and watchlists stay as they are.
        </div>
        <button className="btn primary small" type="button" onClick={apply}>{label}</button>
        {error && <div className="small" role="alert" style={{ color: 'var(--bad)', marginTop: 6 }}>{error}</div>}
      </div>}
    </span>
  }
  const label = { downloading: 'Downloading update…', waiting: 'Finishing scans, then updating…', installing: 'Installing update…',
    restarting: 'Restarting…', error: status.mode === 'git' ? '⚠ Update: hover for details' : 'Update check failed' }[status.phase]
  return label ? <span className="small muted" role="status" title={status.message || status.target}
    style={status.phase === 'error' ? { color: 'var(--warn)' } : undefined}>{label}</span> : null
}
