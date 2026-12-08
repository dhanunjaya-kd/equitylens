import { useEffect, useState } from 'react'
import { api, num, ok, signed } from '../util'

function Spark({ data, up, w = 56, h = 22 }) {
  if (!data || data.length < 2) return null
  const min = Math.min(...data), max = Math.max(...data)
  const pts = data.map((v, i) => `${(i / (data.length - 1)) * w},${h - 2 - ((v - min) / (max - min || 1)) * (h - 4)}`).join(' ')
  return <svg width={w} height={h} className="ix-spark"><polyline points={pts} fill="none" stroke={up ? 'var(--chart-up)' : 'var(--chart-down)'} strokeWidth="1.5" /></svg>
}

// 🇮🇳 NIFTY 50 · BANK NIFTY · SENSEX · INDIA VIX   |   🇺🇸 S&P 500 · NASDAQ · DOW · RUSSELL 2000 · VIX
// Gold · Silver · Brent · WTI: world futures prices, and the same price in rupees (× USD/INR, before Indian duty and GST)
function CommodityRow() {
  const [c, setC] = useState(null)
  const [tip, setTip] = useState(null)
  useEffect(() => {
    let alive = true
    const load = () => { if (document.visibilityState === 'visible') api('/api/funds/commodities').then((x) => alive && setC(x)).catch(() => {}) }
    load()
    const t = setInterval(load, 300000)
    return () => { alive = false; clearInterval(t) }
  }, [])
  if (!c?.cards?.length) return null
  return (
    <div className="ix-strip" style={{ marginTop: 8 }}>
      {c.cards.map((k) => {
        const ind = k.india
        const day = ind ? ind.day : k.day
        const up = (day || 0) >= 0
        const spark = ind ? (ind.series || []).map((p) => p[1]) : (k.spark || []).map((p) => p.v)
        return (
          <div key={k.id} className="ix" onClick={() => setTip(tip === k.id ? null : k.id)} title={k.about || ''}>
            <div className="ix-top"><span className="ix-name">{k.name}{ind ? ' · India' : ''}</span>{ind && <span className="small muted" style={{ marginLeft: 'auto' }}>IBJA {ind.session}</span>}</div>
            {k.error && !ind ? <div className="small muted">not available</div> : (
              <div className="ix-row">
                <div>
                  {ind
                    ? <div className="ix-val">₹{num(ind.price)} <span className="small muted" style={{ fontWeight: 400 }}>{ind.unit.replace('₹ ', '')}</span></div>
                    : <div className="ix-val">{ok(k.inr) ? `₹${num(k.inr)}` : `$${num(k.usd)}`} <span className="small muted" style={{ fontWeight: 400 }}>{ok(k.inr) ? k.inr_unit.replace('₹ ', '') : k.usd_unit}</span></div>}
                  <div className={`ix-chg ${up ? 't-good' : 't-bad'}`}>{ok(day) ? <>{up ? '▲' : '▼'} {signed(day, 2, '%')}</> : '—'} <span className="muted">· ${num(k.usd)} {k.usd_unit}</span></div>
                </div>
                <Spark data={spark} up={up} />
              </div>
            )}
            {tip === k.id && (
              <div className="ix-tip small">
                {ind && <>
                  <div><b>India price (IBJA 999, {ind.session} rate, {ind.date})</b>: ₹{num(ind.price)} {ind.unit.replace('₹ ', '')}. Includes import duty; add 3% GST{k.id === 'gold' ? ' and making charges for jewellery' : ''}.</div>
                  {ok(ind.prev) && <div>Previous published rate ₹{num(ind.prev)} ({ind.prev_date}) → {signed(ind.day, 2, '%')}</div>}
                  {ok(k.inr) && <div>World price in rupees ₹{num(k.inr)} {k.inr_unit.replace('₹ ', '')}{ok(ind.gap_pct) ? ` — India is ${signed(ind.gap_pct, 1, '%')} above it (import duty ~15%${k.id === 'silver' ? ', plus any shortage premium' : ''})` : ''}.</div>}
                </>}
                {!k.error && <div>World, 1 month {signed(k.inr_chg?.['1M'] ?? k.chg?.['1M'], 1, '%')} · 1 year {signed(k.inr_chg?.['1Y'] ?? k.chg?.['1Y'], 1, '%')} · 5 years {signed(k.inr_chg?.['5Y'] ?? k.chg?.['5Y'], 1, '%')}{k.inr_chg ? ' (in rupees)' : ''}</div>}
                <div className="muted">{k.about}</div>
                <div className="muted">{ind ? `India: ibjarates.com (read ${ind.read}). ` : ''}World: futures price × USD/INR{c.fx ? ` ${c.fx.rate}` : ''}, before Indian duty and GST · {k.date}</div>
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}

export default function IndexStrip({ market }) {
  const [d, setD] = useState(null)
  const [tip, setTip] = useState(null)
  useEffect(() => {
    let alive = true
    const load = () => { if (document.visibilityState === 'visible') api(`/api/indices?market=${market}`).then((x) => alive && setD(x)).catch(() => {}) }
    load()
    const t = setInterval(load, 60000)
    return () => { alive = false; clearInterval(t) }
  }, [market])
  if (!d) return <div className="ix-strip ix-loading" />
  const live = d.items.some((i) => i.open)
  return (
    <div className="ix-wrap">
      <div className="ix-strip">
        {d.items.map((i) => {
          const vix = i.kind === 'vix'
          const up = (i.change_pct || 0) >= 0
          const good = vix ? !up : up                   // VIX rising = more fear
          return (
            <div key={i.symbol} className={`ix ${vix ? 'ix-vix' : ''}`} onClick={() => setTip(tip === i.symbol ? null : i.symbol)} title={i.mood?.read || ''}>
              <div className="ix-top"><span className="ix-name">{i.name}</span>{vix && i.mood && <span className={`ix-mood t-${i.mood.tone} bg-${i.mood.tone}`}>{i.mood.label}</span>}</div>
              {ok(i.price) ? (
                <div className="ix-row">
                  <div>
                    <div className="ix-val">{num(i.price, vix ? 2 : 0)}</div>
                    <div className={`ix-chg ${good ? 't-good' : 't-bad'}`}>{up ? '▲' : '▼'} {signed(i.change, vix ? 2 : 0)} ({signed(i.change_pct, 2, '%')})</div>
                  </div>
                  <Spark data={i.spark} up={up !== vix} />
                </div>
              ) : <div className="small muted">not available</div>}
              {tip === i.symbol && (
                <div className="ix-tip small">
                  {ok(i.low) && <div>Day range {num(i.low, vix ? 2 : 0)} – {num(i.high, vix ? 2 : 0)}</div>}
                  {ok(i.lo52) && <div>52-week {num(i.lo52, vix ? 2 : 0)} – {num(i.hi52, vix ? 2 : 0)}{ok(i.price) && ok(i.hi52) && !vix ? ` · ${signed((i.price / i.hi52 - 1) * 100, 1, '%')} from high` : ''}</div>}
                  {i.mood && <div className="muted">{i.mood.read}</div>}
                </div>
              )}
            </div>
          )
        })}
      </div>
      <CommodityRow />
      <div className="ix-foot small muted"><span className={`ix-dot ${live ? 'on' : ''}`} />{live ? 'Live · updates every minute' : 'Closed · last close'}<span className="src-note"> · Yahoo</span> · may be delayed · tap a card for ranges</div>
    </div>
  )
}
