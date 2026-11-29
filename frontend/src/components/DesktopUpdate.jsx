import React, { useEffect, useRef, useState } from 'react'

const local = ['localhost', '127.0.0.1', '[::1]'].includes(window.location.hostname)
const endpoint = '/api/desktop-update'

// Top-bar update icon. Installed app: a newer GitHub release was downloaded and checked. Git folder: new commits on
// GitHub. Click it to see what's new, then "Update & restart": running scans pause and carry on after the restart.
// percent of the update downloaded (bytes done of the release's size from GitHub); null before the size is known
export const s0 = (st) => (st && st.size ? Math.min(100, Math.floor((st.done || 0) / st.size * 100)) : null)

// a small ring with the EquityLens arrow in the middle
export function Ring({ pct, size = 22 }) {
  const r = (size - 4) / 2, c = 2 * Math.PI * r
  return <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="upd-ring" aria-hidden="true">
    <circle cx={size / 2} cy={size / 2} r={r} className="bg" />
    <circle cx={size / 2} cy={size / 2} r={r} className="fg" strokeDasharray={c} strokeDashoffset={c * (1 - (pct ?? 8) / 100)}
      transform={`rotate(-90 ${size / 2} ${size / 2})`} />
    <path d={`M${size / 2} ${size * .3} v${size * .36} m-${size * .14} -${size * .14} l${size * .14} ${size * .14} l${size * .14} -${size * .14}`} className="ar" />
  </svg>
}

export default function DesktopUpdate() {
  const [status, setStatus] = useState({})
  const [error, setError] = useState('')
  const [open, setOpen] = useState(false)
  const submitted = useRef(false)
  const box = useRef(null)

  useEffect(() => {
    if (!local) return
    let active = true
    let timer
    async function poll() {
      let delay = 60000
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
        if (!['idle', 'ready', 'error'].includes(next.phase)) delay = 3000
      } catch {
        if (submitted.current) delay = 1500
      }
      if (active) timer = setTimeout(poll, delay)
    }
    poll()
    return () => { active = false; clearTimeout(timer) }
  }, [])

  useEffect(() => {
    if (!open) return
    const close = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false) }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [open])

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

  const phase = status.phase
  const commits = status.commits || []
  const n = status.behind || commits.length
  if (phase === 'ready') {
    const what = status.mode === 'git' ? `${n || 'New'} change${n === 1 ? '' : 's'}` : `Version ${status.target}${status.installed ? ` (you have ${status.installed})` : ''}`
    return <span className="upd" ref={box}>
      <button className="upd-icon" type="button" onClick={() => setOpen(!open)} title={`Update available · ${what}`} aria-label="Update available">
        <span aria-hidden="true">⬆</span><span className="upd-dot" /><span className="upd-text">Update</span>
      </button>
      {open && <div className="upd-list" role="dialog">
        <b>Update available</b> <span className="small muted">· {what}</span>
        {commits.length > 0 && <>
          <div className="small muted" style={{ marginTop: 8 }}>What's new</div>
          <ul className="small">{commits.map((c) => <li key={c.sha}>{c.title} <span className="muted">· {String(c.date || '').slice(0, 10)}</span></li>)}</ul>
          {n > commits.length && <div className="small muted">…and {n - commits.length} more.</div>}
        </>}
        <div className="small muted" style={{ margin: '8px 0' }}>
          EquityLens restarts with the new version in a few seconds{status.packages ? ' (new Python packages install first, 1–3 minutes)' : ''}.
          {status.busy ? ' The scan that is running pauses and carries on by itself after the restart.' : ''} Your data, settings and watchlists stay as they are.
        </div>
        <button className="btn primary small" type="button" onClick={apply}>Update &amp; restart</button>
        {error && <div className="small" role="alert" style={{ color: 'var(--bad)', marginTop: 6 }}>{error}</div>}
      </div>}
    </span>
  }
  if (phase === 'downloading') {
    const pct = s0(status)
    return <span className="upd-dl" role="status" title={`Downloading EquityLens ${status.target || ''}${status.size ? ` · ${(status.size / 1048576).toFixed(1)} MB` : ''}`}>
      <Ring pct={pct} /><span>{status.step === 'checking' ? 'Checking update…' : `Downloading update${pct != null ? ` · ${pct}%` : '…'}`}</span>
    </span>
  }
  const label = { waiting: 'Updating…', installing: 'Installing update…',
    restarting: 'Restarting…', error: '⚠ Update' }[phase]
  return label ? <span className="small muted upd-status" role="status" title={status.message || status.target}
    style={phase === 'error' ? { color: 'var(--warn)' } : undefined}>{label}</span> : null
}
