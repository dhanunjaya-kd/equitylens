import { useEffect, useState } from 'react'
import { api } from '../util'

// Funds & Bonds → Learn. What a mutual fund, an ETF, a bond and a bank FD are, how money moves in each, and how they
// differ. Rules are Indian rules as they stand for FY 2026-27 (Budget 2024 capital-gains rates, unchanged by Budgets 2025
// and 2026; DICGC cover ₹5 lakh). No return figure is invented: live yields and prices come from the app's own pages.

function Flow({ steps }) {
  return (
    <div className="row" style={{ gap: 6, flexWrap: 'wrap', alignItems: 'stretch', margin: '10px 0' }}>
      {steps.map(([t, s], i) => (
        <div key={t} className="row" style={{ gap: 6, alignItems: 'center' }}>
          <div style={{ background: 'var(--card2)', border: '1px solid var(--line)', borderRadius: 10, padding: '8px 10px', maxWidth: 190 }}>
            <b style={{ fontSize: 13 }}>{t}</b><div className="small muted">{s}</div>
          </div>
          {i < steps.length - 1 && <span style={{ color: 'var(--accent)', fontSize: 18 }}>→</span>}
        </div>
      ))}
    </div>
  )
}

function Ladder() {
  const rungs = [
    ['Bank FD', 'Fixed rate; ₹5 lakh per bank insured by DICGC', 8],
    ['T-Bills / G-Secs', 'Government of India pays; price moves if sold before maturity', 16],
    ['Debt funds / bond ETFs', 'A basket of loans; NAV moves with interest rates and defaults', 32],
    ['Company bonds', 'Higher coupon because the company might not repay', 44],
    ['Gold & silver', 'No income; moves with world price and the rupee', 62],
    ['Index funds / ETFs', 'Whole market; can fall 30–50% or more in a crash and take years to recover', 78],
    ['Active / small-cap funds', 'Fewer, smaller companies; bigger swings both ways', 94],
  ]
  return (
    <div style={{ margin: '8px 0' }}>
      {rungs.map(([n, s, w]) => (
        <div key={n} className="row" style={{ gap: 8, alignItems: 'center', marginBottom: 4 }}>
          <div style={{ width: 170, flex: 'none', fontSize: 13 }}><b>{n}</b></div>
          <div style={{ flex: 1, background: 'var(--card2)', borderRadius: 6, height: 22, position: 'relative' }}>
            <div style={{ width: `${w}%`, height: '100%', borderRadius: 6, background: `color-mix(in srgb, var(--good) ${100 - w}%, var(--bad))`, opacity: 0.75 }} />
            <span className="small" style={{ position: 'absolute', left: 8, top: 3, color: 'var(--text)', textShadow: '0 0 3px var(--card)' }}>{s}</span>
          </div>
        </div>
      ))}
      <div className="small muted">Order is by how much the value can swing, not a measured score. Higher swing has historically come with higher long-run return, never guaranteed.</div>
    </div>
  )
}

const ROWS = [
  ['What you own', 'Units of a pool run by a fund house', 'Units of a pool, traded on NSE/BSE', 'A loan to the government or a company', 'A deposit with one bank'],
  ['Price', 'One NAV a day, set after market close', 'Live price all day; stays near NAV', 'Market price on NSE; ₹100 face value back at maturity', 'No price; your amount plus interest'],
  ['Return', 'Whatever the holdings earn, minus costs', 'Whatever the index earns, minus costs', 'Coupon fixed at issue; known yield if held to maturity', 'Rate fixed by the bank when you book'],
  ['Yearly cost', 'Expense ratio, taken from NAV daily', 'Expense ratio (usually lower) + brokerage + buy/sell gap', 'None; brokerage when buying/selling', 'None'],
  ['How to buy', 'Fund house, MF app or broker; SIP possible', 'Any stock broker, needs a demat account', 'Broker on NSE, or RBI Retail Direct', 'Your bank'],
  ['Getting money out', 'Sell any working day; paid in 1–3 days (exit load in the first months for many funds)', 'Sell on the exchange if someone buys; thin ETFs can be hard', 'Sell on the exchange if someone buys, or wait to maturity', 'Break early with a penalty set by the bank'],
  ['Lock-in', 'None, except ELSS (3 years)', 'None', 'None (held to the date you choose)', 'The term you chose'],
  ['Safety net', 'SEBI rules; money held by a custodian, not the fund house', 'Same as funds', 'Government bonds: sovereign. Company bonds: only the issuer', 'DICGC insures ₹5 lakh per depositor per bank'],
  ['Tax on gains', 'Equity funds: 20% if sold within 12 months; 12.5% after, on gains above ₹1.25 lakh a year. Debt funds bought from April 2023: your slab rate', 'Equity ETFs: same as equity funds. Gold/silver ETFs: slab within 12 months, 12.5% after. Debt ETFs: slab rate', 'Coupons: slab rate. Listed bonds sold after 12 months: 12.5%', 'Interest: slab rate every year, TDS by the bank'],
]

export default function FundsGuide() {
  const [tb, setTb] = useState(null)
  useEffect(() => {
    api('/api/bonds').then((d) => {
      const t = (d.rows || []).filter((x) => x.kind === 'tbill' && x.qty > 0 && !x.near && x.yield > 0 && x.yield < 20).sort((a, b) => b.days_left - a.days_left)[0]
      if (t) setTb({ y: t.yield, days: t.days_left, sym: t.symbol, at: d.built })
    }).catch(() => {})
  }, [])
  return (
    <div>
      <div className="card">
        <h2 style={{ margin: '0 0 4px' }}>Funds, bonds & ETFs: how they work</h2>
        <p className="small muted" style={{ margin: 0 }}>Four ways to put money to work besides buying shares yourself. Same question for each: who gets your money, how it grows, what it costs, and how you get it back.</p>
      </div>

      <div className="card">
        <h3>📊 Mutual fund: you hire a manager</h3>
        <p className="small">Lakhs of investors put money into one pool. A fund manager buys shares, bonds or gold with it according to the fund's stated rules. You own <b>units</b>; each unit's value, the <b>NAV</b>, is the pool's worth divided by the units, worked out once a day.</p>
        <Flow steps={[['You invest ₹', 'lump sum or monthly SIP'], ['Pool', 'your money + everyone else\'s'], ['Manager buys', '40–100 stocks or bonds'], ['NAV each evening', 'holdings value ÷ units']]} />
        <p className="small"><b>Why:</b> one ₹500 SIP gives you a slice of many companies you could not buy one by one; someone else does the research and rebalancing. <b>Watch:</b> the expense ratio comes out every day whether the fund does well or not, and many active large-cap funds have trailed their index over long periods (S&P's SPIVA India reports track this). Fund Lens shows each fund's cost and its record against its index.</p>
        <a className="btn small" href="#/funds">Open Fund Lens</a>
      </div>

      <div className="card">
        <h3>📈 ETF: a fund that trades like a share</h3>
        <p className="small">An Exchange Traded Fund is a fund, almost always an index fund, whose units are listed on NSE and BSE. You buy them from another investor through your broker at the live price, not from the fund house at NAV.</p>
        <Flow steps={[['You buy on NSE', 'from another investor, live price'], ['Market makers', 'create or redeem units with the fund house when price drifts'], ['Price ≈ NAV', 'gap stays small if trading is active']]} />
        <p className="small"><b>Why:</b> usually the cheapest way to own an index or gold; you see the price before you buy. <b>Watch:</b> needs a demat account and brokerage; an ETF that hardly trades can sit well above NAV when you buy or below it when you sell. ETF Desk shows that gap and the trading for every NSE ETF.</p>
        <a className="btn small" href="#/etfs">Open ETF Desk</a>
      </div>

      <div className="card">
        <h3>🏛️ Bond: you are the lender</h3>
        <p className="small">You lend money to the Government of India, a state or a company. They pay you interest (the <b>coupon</b>) on a schedule, usually twice a year for G-Secs, and repay the face value (₹100 per bond) on the maturity date.</p>
        <Flow steps={[['You lend ₹100', 'buy the bond'], ['Coupon', 'e.g. 7% → ₹3.50 every 6 months'], ['Maturity', '₹100 back']]} />
        <p className="small"><b>Why:</b> you know the income in advance; government bonds carry no default risk. <b>Watch:</b> if rates rise, an old bond's price falls (a new one pays more), which matters only if you sell before maturity. Company bonds pay more because the company might not repay.{tb && <> Right now the longest traded T-Bill on NSE ({tb.sym}, {tb.days} days left) yields <b>{tb.y.toFixed(2)}%</b> a year (read {tb.at}).</>}</p>
        <a className="btn small" href="#/bonds">Open Bond Desk</a>
      </div>

      <div className="card">
        <h3>🏦 Bank FD: the baseline</h3>
        <p className="small">You deposit money for a fixed term at a rate the bank fixes on the day you book. Simple and predictable; the interest is taxed every year at your slab rate even if you do not withdraw it. Useful as the yardstick: anything riskier should give a reason to beat it after tax.</p>
      </div>

      <div className="card">
        <h3>How much can the value swing?</h3>
        <Ladder />
      </div>

      <div className="card">
        <h3>Side by side</h3>
        <div className="tbl-wrap"><table className="tbl" style={{ tableLayout: 'fixed', width: '100%', minWidth: 760 }}>
          <colgroup><col style={{ width: '12%' }} /><col style={{ width: '22%' }} /><col style={{ width: '22%' }} /><col style={{ width: '22%' }} /><col style={{ width: '22%' }} /></colgroup>
          <thead><tr><th style={{ textAlign: 'left' }}></th><th style={{ textAlign: 'left' }}>Mutual fund</th><th style={{ textAlign: 'left' }}>ETF</th><th style={{ textAlign: 'left' }}>Bond</th><th style={{ textAlign: 'left' }}>Bank FD</th></tr></thead>
          <tbody>{ROWS.map(([k, ...v]) => <tr key={k}><td style={{ textAlign: 'left', verticalAlign: 'top', whiteSpace: 'normal' }}><b>{k}</b></td>{v.map((x, i) => <td key={i} className="small" style={{ textAlign: 'left', verticalAlign: 'top', whiteSpace: 'normal', lineHeight: 1.45 }}>{x}</td>)}</tr>)}</tbody>
        </table></div>
        <div className="small muted" style={{ marginTop: 6 }}>Tax as it stands for FY 2026-27 (rates set in July 2024, unchanged by Budgets 2025 and 2026), plus surcharge and 4% cess. Gold fund-of-funds (not ETFs) need 24 months for the 12.5% rate. DICGC cover as of late 2026. Check current rules before acting.</div>
      </div>

      <div className="card">
        <h3>Which one when?</h3>
        <ul className="small" style={{ margin: 0, paddingLeft: 18, lineHeight: 1.7 }}>
          <li><b>Money needed within 1–3 years</b>: FD, T-Bills, liquid or short debt funds. Shares can be down just when you need the money.</li>
          <li><b>Goals 5+ years away</b>: equity index funds/ETFs or equity funds, through a SIP so you buy at many prices.</li>
          <li><b>Steady, known income</b>: G-Secs or high-rated bonds held to maturity.</li>
          <li><b>A hedge against the rupee and crises</b>: a small share in gold or silver ETFs.</li>
          <li><b>Mutual fund or ETF for the same index?</b> ETF if you have a demat account and pick a heavily traded one; index fund if you want a SIP without a broker or the ETF trades thinly.</li>
        </ul>
      </div>
      <p className="disclaimer">Education, not investment advice.</p>
    </div>
  )
}
