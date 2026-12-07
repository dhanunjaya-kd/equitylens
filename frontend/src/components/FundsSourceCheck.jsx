import { useEffect, useState } from 'react'
import { api, ago } from '../util'
import { post } from './EntryCard'

const W = { whiteSpace: 'normal', textAlign: 'left' }
const LOOK = {
  pass: { cls: 't-good', word: 'Works' },
  partial: { cls: 't-warn', word: 'Partly' },
  fail: { cls: 't-bad', word: 'Failed' },
}

// Owner-only, in Settings: Funds & Bonds Phase 0. Tests every data source the fund pages will use, on five real
// funds, and shows exactly what each one answered. Nothing is built on a source until it passes here.
export default function FundsSourceCheck() {
  const [st, setSt] = useState(null), [busy, setBusy] = useState(false), [open, setOpen] = useState({})
  const load = () => api('/api/funds/sourcecheck').then((x) => {
    setSt(x)
    // results from an older version of the check: run it again by itself, once
    if (x.result && x.result.version !== x.version && !x.running && !window.__eqlFundsAuto) {
      window.__eqlFundsAuto = true
      post('/api/funds/sourcecheck/start').then(setSt).catch(() => {})
    }
  }).catch(() => {})
  useEffect(() => { load() }, [])
  useEffect(() => {
    if (!st?.running) return undefined
    const t = setInterval(load, 3000)
    return () => clearInterval(t)
  }, [st?.running])
  const start = async () => { setBusy(true); try { setSt(await post('/api/funds/sourcecheck/start')) } finally { setBusy(false) } }
  const r = st?.result
  const n = (s) => (r?.checks || []).filter((c) => c.status === s).length
  return (
    <div className="card">
      <h3 style={{ marginTop: 0 }}>Funds &amp; Bonds — data source check</h3>
      <p className="small muted" style={{ marginTop: 0 }}>
        Tests every source the mutual fund and bond pages will use, on five real funds (HDFC Flexi Cap, UTI Nifty 50 Index,
        Invesco India Midcap, Parag Parikh Flexi Cap, SBI Gold). Each row shows what the source actually answered.
        A source that fails is not used, and its feature will show "data not available" instead of a guess.
        The "Holdings" rows look for each fund house's own monthly portfolio file, download the newest one and read one
        well-known scheme from it as proof.
      </p>
      <div className="row" style={{ gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
        <button className="btn primary small" disabled={busy || st?.running} onClick={start}>
          {st?.running ? 'Checking…' : r ? '↻ Check again' : '▶ Run the data check'}
        </button>
        <span className="small muted">
          {st?.running ? `running · started ${ago(st.started)}` : r ? `last run ${r.built} · took ${r.took_s}s · ${n('pass')} work, ${n('partial')} partly, ${n('fail')} failed` : 'a few minutes · runs in the background'}
        </span>
      </div>

      {r && (
        <div style={{ overflowX: 'auto', marginTop: 12 }}>
          <table className="tbl" style={{ width: '100%', fontSize: 13 }}>
            <thead><tr><th style={{ textAlign: 'left' }}>Source</th><th style={{ textAlign: 'left' }}>Used for</th><th>Result</th><th style={{ textAlign: 'left' }}>What it answered</th></tr></thead>
            <tbody>
              {r.checks.map((c) => (
                <tr key={c.id} style={{ verticalAlign: 'top' }}>
                  <td style={W}><b>{c.name}</b><div className="small muted">{(c.ms / 1000).toFixed(1)}s</div></td>
                  <td className="small" style={W}>{c.used_for}</td>
                  <td style={{ textAlign: 'center' }}><b className={LOOK[c.status]?.cls}>{LOOK[c.status]?.word || c.status}</b></td>
                  <td className="small" style={{ ...W, minWidth: 320 }}>
                    {c.detail}
                    {(c.sample?.length > 0 || c.url) && (
                      <div>
                        <button className="btn small" style={{ marginTop: 4 }} onClick={() => setOpen({ ...open, [c.id]: !open[c.id] })}>
                          {open[c.id] ? 'Hide proof' : 'Show proof'}
                        </button>
                        {open[c.id] && (
                          <div style={{ fontFamily: 'monospace', fontSize: 11, marginTop: 4, whiteSpace: 'pre-wrap' }}>
                            {c.url && <div className="muted">{c.url}</div>}
                            {(c.sample || []).map((s, i) => <div key={i}>{s}</div>)}
                          </div>
                        )}
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="small muted" style={{ marginTop: 8 }}>
            Test funds found in AMFI's file: {r.funds.filter((f) => f.code).map((f) => `${f.label} (${f.code}, NAV ${f.nav} on ${f.date})`).join(' · ') || 'none'}
          </div>
        </div>
      )}
    </div>
  )
}
