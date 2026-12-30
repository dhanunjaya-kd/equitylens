import { useEffect, useRef, useState } from 'react'
import { ago } from '../util'
import { Ring, s0 } from './DesktopUpdate'

const local = ['localhost', '127.0.0.1', '[::1]'].includes(window.location.hostname)
const endpoint = '/api/desktop-update'

const mb = bytes => (bytes / 1048576).toFixed(1)

function DownloadDetails({ status: s }) {
  const details = []
  if (s.full_size > s.size) details.push(`Smaller update · saves ${mb(s.full_size - s.size)} MB`)
  if (s.resumed > 0) details.push(`Resumed from ${mb(s.resumed)} MB`)
  if (s.step === 'checking') {
    details.push('Download complete. Verifying files and preparing the update…')
  } else if (s.speed > 0 && s.done < s.size) {
    const seconds = Math.ceil((s.size - s.done) / s.speed)
    details.push(s.speed >= 1048576 ? `${mb(s.speed)} MB/s` : `${Math.max(1, Math.round(s.speed / 1024))} KB/s`)
    details.push(`About ${seconds >= 60 ? Math.ceil(seconds / 60) + ' min' : seconds + ' sec'} left to download`)
  }
  return details.length ? <div className="small muted" style={{ marginTop: 6 }}>{details.join(' · ')}</div> : null
}

// Settings -> App version & updates: the version you have, a "Check for updates" button and, when GitHub has a
// newer one, what's new + "Update & restart". The same update also shows as the ⬆ icon in the top bar.
export default function AppUpdates() {
  const [s, setS] = useState(null)
  const [msg, setMsg] = useState('')
  const sent = useRef(false)

  const load = async () => {
    try {
      const r = await fetch(endpoint, { cache: 'no-store' })
      if (!r.ok) { setS(r.status === 403 || r.status === 401 ? { phase: 'remote' } : null); return }
      const next = await r.json()
      if (sent.current && next.phase === 'error') { sent.current = false; setS(next); return }       // stopped: show why below
      if (sent.current && !['waiting', 'installing', 'restarting'].includes(next.phase)) { window.location.reload(); return }
      setS(next)
    } catch { /* restarting */ }
  }
  useEffect(() => {
    if (!local) { setS({ phase: 'remote' }); return }
    load()
    const t = setInterval(load, 3000)
    return () => clearInterval(t)
  }, [])

  const post = async (path) => {
    setMsg('')
    try {
      const r = await fetch(endpoint + path, { method: 'POST', headers: { 'X-EquityLens-Update': '1' } })
      if (!r.ok) throw new Error((await r.json()).detail || 'Could not start')
      setS(await r.json())
      return true
    } catch (e) { setMsg(e.message); return false }
  }
  const check = () => post('/check')
  const apply = async () => { sent.current = true; if (!(await post('/apply'))) sent.current = false }

  if (!s) return null
  const phase = s.phase
  const commits = s.commits || []
  const n = s.behind || commits.length
  return (
    <div className="card">
      <h3 style={{ margin: 0 }}>⬆ App version &amp; updates</h3>
      {phase === 'remote' && <div className="small muted" style={{ marginTop: 6 }}>Updates are installed on the laptop that runs EquityLens: open it there to check for updates.</div>}
      {phase === 'disabled' && <div className="small muted" style={{ marginTop: 6 }}>This copy wasn't installed with EquityLens-Setup or from a Git folder, so it can't update itself.</div>}
      {phase !== 'remote' && phase !== 'disabled' && <>
        <div className="small" style={{ marginTop: 6 }}>
          You have <b>{s.installed ? (s.mode === 'git' ? `the Git folder version (${s.installed})` : `EquityLens ${s.installed}`) : 'EquityLens'}</b>.
          {' '}{phase === 'idle' && <span style={{ color: 'var(--good)' }}>✓ Up to date{s.checked ? ` · checked ${ago(s.checked)}` : ''}</span>}
          {phase === 'checking' && <span className="muted">Checking GitHub for a newer version…</span>}
          {phase === 'downloading' && <span className="muted">{s.step === 'checking' ? `Checking ${s.target}…` : `Downloading ${s.target}${s0(s) != null ? ` · ${s0(s)}%` : '…'}`}</span>}
          {phase === 'ready' && <span style={{ color: 'var(--accent)' }}>{s.mode === 'git' ? `${n} new change${n === 1 ? '' : 's'} on GitHub` : `${s.target} is ready to install`}</span>}
          {['waiting', 'installing'].includes(phase) && <span className="muted">Updating…</span>}
          {phase === 'restarting' && <span className="muted">Restarting with the new version…</span>}
          {phase === 'error' && <span style={{ color: 'var(--warn)' }}>{s.message || 'The last check failed.'}</span>}
        </div>
        {phase === 'downloading' && <div className="upd-bar" style={{ marginTop: 8 }}><Ring pct={s0(s)} size={26} />
          <div className="bar"><i style={{ width: `${s0(s) ?? 3}%` }} /></div>
          <span className="small muted">{s.size ? `${mb(s.done || 0)} of ${mb(s.size)} MB` : ''}</span></div>}
        {phase === 'downloading' && <DownloadDetails status={s} />}
        {phase === 'ready' && commits.length > 0 && <>
          <div className="small muted" style={{ marginTop: 8 }}>What's new</div>
          <ul className="small" style={{ margin: '4px 0 0', paddingLeft: 18 }}>{commits.map((c) => <li key={c.sha}>{c.title} <span className="muted">· {String(c.date || '').slice(0, 10)}</span></li>)}</ul>
        </>}
        <div className="row wrapflex" style={{ gap: 8, marginTop: 10 }}>
          {phase === 'ready'
            ? <button className="btn primary small" type="button" onClick={apply}>Update &amp; restart</button>
            : <button className="btn small" type="button" disabled={!['idle', 'error'].includes(phase)} onClick={check}>Check for updates</button>}
        </div>
        <div className="small muted" style={{ marginTop: 8 }}>
          EquityLens also checks by itself when it starts and every hour. When a new version is out, a ⬆ Update icon appears in the top bar.
          Download time depends on your connection and the update size. Your data, settings and watchlists stay.
        </div>
        {msg && <div className="small" style={{ color: 'var(--bad)', marginTop: 6 }}>{msg}</div>}
      </>}
    </div>
  )
}
