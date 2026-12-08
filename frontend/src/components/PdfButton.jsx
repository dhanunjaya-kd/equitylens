import { useState } from 'react'

// Downloads an EquityLens PDF report. Building one reads several sources, so it can take up to a minute the first time.
export default function PdfButton({ url, label = 'PDF report', small = true, title = 'Download a detailed PDF report' }) {
  const [busy, setBusy] = useState(false), [err, setErr] = useState('')
  const go = async () => {
    setBusy(true); setErr('')
    try {
      const r = await fetch(url)
      if (!r.ok) {
        let msg = `HTTP ${r.status}`
        try { msg = (await r.json()).detail || msg } catch { /* not JSON */ }
        throw new Error(msg)
      }
      const blob = await r.blob()
      const cd = r.headers.get('Content-Disposition') || ''
      const name = (cd.match(/filename="([^"]+)"/) || [])[1] || 'EquityLens_report.pdf'
      const a = document.createElement('a')
      a.href = URL.createObjectURL(blob); a.download = name
      document.body.appendChild(a); a.click(); a.remove()
      setTimeout(() => URL.revokeObjectURL(a.href), 30000)
    } catch (e) { setErr(e.message) } finally { setBusy(false) }
  }
  return (
    <span style={{ display: 'inline-flex', flexDirection: 'column', alignItems: 'flex-end' }}>
      <button className={`btn ${small ? 'small' : ''} pdf-btn`} onClick={go} disabled={busy} title={title}>
        <svg viewBox="0 0 24 24" width="15" height="15" style={{ verticalAlign: '-3px', marginRight: 5 }} aria-hidden="true"><g fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" /><path d="M14 3v5h5M12 11v6M9.5 14.5 12 17l2.5-2.5" /></g></svg>
        {busy ? 'Preparing PDF…' : label}
      </button>
      {err && <span className="small t-bad" style={{ maxWidth: 260, textAlign: 'right', marginTop: 3 }}>{err}</span>}
    </span>
  )
}
