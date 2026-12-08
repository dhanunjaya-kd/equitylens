import { useEffect, useState } from 'react'
import { Line, LineChart, ResponsiveContainer, YAxis } from 'recharts'
import { api, num, ok, pct } from '../util'

// Gold, silver and crude: world futures prices, and the same price in rupees (× USD/INR, before Indian duty and GST).
const day = (d) => (d ? new Date(`${d}T00:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '—')
const tone = (v) => (!ok(v) ? '' : v >= 0 ? 't-good' : 't-bad')
const COLOR = { gold: '#d4a017', silver: '#94a3b8', brent: '#334155', wti: '#64748b' }

export default function CommodityCards() {
  const [d, setD] = useState(null), [err, setErr] = useState('')
  useEffect(() => { api('/api/funds/commodities').then(setD).catch((e) => setErr(e.message)) }, [])
  if (err) return <div className="card small muted">Gold, silver and crude prices did not load: {err}</div>
  if (!d) return <div className="card small muted">Loading gold, silver and crude…</div>
  return (
    <div className="card">
      <h3 style={{ marginBottom: 2 }}>Gold, silver and crude</h3>
      <div className="small muted" style={{ marginBottom: 8 }}>{d.note}{d.fx ? ` USD/INR ${d.fx.rate} (${day(d.fx.date)}).` : ''}</div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))', gap: 10 }}>
        {d.cards.map((c) => (
          <div key={c.id} className="card" style={{ margin: 0, padding: '10px 12px', borderTop: `3px solid ${COLOR[c.id]}` }}>
            <div className="row" style={{ justifyContent: 'space-between' }}><b>{c.name}</b>{ok(c.day) && <span className={`small ${tone(c.day)}`}>{pct(c.day)} today</span>}</div>
            {c.error ? <div className="small muted">{c.error}</div> : (
              <>
                {ok(c.inr) && <div style={{ fontSize: 20, fontWeight: 700 }}>₹{num(c.inr)} <span className="small muted" style={{ fontWeight: 400 }}>{c.inr_unit}</span></div>}
                <div className="small muted">${num(c.usd)} {c.usd_unit} · {day(c.date)}</div>
                {c.spark?.length > 2 && <div style={{ height: 46, margin: '4px 0' }}><ResponsiveContainer><LineChart data={c.spark}>
                  <YAxis hide domain={['dataMin', 'dataMax']} /><Line dataKey="v" stroke={COLOR[c.id]} dot={false} strokeWidth={1.6} isAnimationActive={false} />
                </LineChart></ResponsiveContainer></div>}
                <div className="small" style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                  {['1M', '1Y', '5Y'].map((k) => { const v = c.inr_chg?.[k] ?? c.chg?.[k]; return <span key={k}>{k} <b className={tone(v)}>{ok(v) ? pct(v) : '—'}</b></span> })}
                </div>
                <div className="small muted">{c.inr_chg ? 'in rupees' : 'in dollars'} · 1-year range ${num(c.low52)}–${num(c.high52)}</div>
                <div className="small" style={{ marginTop: 6 }}>{c.about}</div>
                {c.funds && <div className="small" style={{ marginTop: 6 }}>{c.funds.count} {c.name.toLowerCase()} funds (Direct, Growth) priced by AMFI today:{' '}
                  {c.funds.categories.slice(0, 2).map((cat, i) => <span key={cat}>{i ? ' · ' : ''}<a href={`#/fundleaders/${encodeURIComponent(cat)}`}>{cat.replace(/^.*?-\s*/, '')}</a></span>)}
                  <div className="muted">e.g. {c.funds.sample.slice(0, 2).map((f) => <a key={f.code} href={`#/funds/${f.code}`} style={{ marginRight: 6 }}>{f.name.split(' - ')[0]}</a>)}</div></div>}
              </>)}
          </div>
        ))}
      </div>
    </div>
  )
}
