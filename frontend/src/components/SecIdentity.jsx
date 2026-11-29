import { useEffect, useState } from 'react'
import { api } from '../util'

const post = (path, body) => api(path, { method: 'POST', body: JSON.stringify(body || {}), headers: { 'Content-Type': 'application/json' } })

// SEC (the US filings database) asks every app to name who is asking: a name and a contact email in each request.
// Without them SEC may refuse, and then US company numbers can't load. Saved on this computer only.
export default function SecIdentity({ compact = false, onSaved }) {
  const [s, setS] = useState(null)
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    api('/api/settings/sec').then((r) => { setS(r); setName(r.name || ''); setEmail(r.email || '') }).catch((e) => setMsg(['bad', e.message]))
  }, [])
  const save = async () => {
    setBusy(true); setMsg(null)
    try {
      const r = await post('/api/settings/sec', { name, email })
      setS(r); setMsg(['good', 'Saved. SEC requests now carry your name and email.'])
      onSaved && onSaved(r)
    } catch (e) { setMsg(['bad', e.message]) } finally { setBusy(false) }
  }
  const body = (
    <>
      <div className="small muted" style={{ margin: '4px 0 10px' }}>
        SEC asks every app that reads its filings to say who is asking: a name and a contact email, sent with each request.
        Without them SEC can refuse, and US company numbers (Top Picks, Screener, stock reports) can't load. Kept on this computer only.
      </div>
      <div className="row wrapflex" style={{ gap: 6 }}>
        <input className="input" style={{ flex: 1, minWidth: 160 }} placeholder="Your name" value={name} onChange={(e) => setName(e.target.value)} />
        <input className="input" style={{ flex: 1, minWidth: 200 }} placeholder="you@example.com" value={email} onChange={(e) => setEmail(e.target.value)} />
        <button className="btn primary small" disabled={busy || !name.trim() || !email.trim()} onClick={save}>{busy ? 'Saving…' : 'Save'}</button>
      </div>
      {s && s.set && !msg && <div className="small muted" style={{ marginTop: 6 }}>In use: {s.name} · {s.email}{s.from === '.env' ? ' (from backend/.env)' : ''}</div>}
      {msg && <div className="small" style={{ marginTop: 6, color: msg[0] === 'bad' ? 'var(--bad)' : 'var(--good)' }}>{msg[1]}</div>}
    </>
  )
  if (compact) return <div className="sec-id">{body}</div>
  return <div className="card"><h3 style={{ margin: 0 }}>🇺🇸 US data (SEC)</h3>{body}</div>
}
