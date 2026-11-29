import { useState } from 'react'
import { getMarket, go } from '../util'

const prices = 'Refreshes stock prices so you can compare gainers, losers and sector moves.'
const picks = 'Updates company scores so you can compare the stocks that rank highest in Top Picks.'
const history = 'Updates past listings so you can compare IPO prices with later performance.'
const benefits = {
  prices_in: prices, prices_us: prices, scan_in: picks, scan_us: picks,
  classify_in: 'Updates NSE sectors and share counts so the Heatmap can group companies by sector and size their tiles by market cap.',
  ipo: 'Refreshes IPO lists so you can see which offers are open or coming up.',
  ipo_hist_in: history, ipo_hist_us: history,
  us_list: 'Refreshes the US stock list and market caps used in the All US view.',
  levels: 'Checks past support and resistance tests so you can see how often a price zone held.',
  entry: 'Checks past entry decisions so you can review the rule’s track record on a stock report.',
}

export const scanBenefit = (task) => benefits[task.id] || task.fills

const fields = ['open', 'close', 'high', 'low']
function shuffled(items) {
  const result = [...items]
  for (let i = result.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1))
    ;[result[i], result[j]] = [result[j], result[i]]
  }
  return result
}

function newRound() {
  return shuffled(fields).slice(0, 3).map((field) => {
    const low = 50 + Math.floor(Math.random() * 200)
    const step = 1 + Math.floor(Math.random() * 5)
    const rising = Math.random() < 0.5
    const levels = [3, 2, 1, 0].map((n) => low + n * step)
    const [high, top, bottom] = levels
    const values = { high, low, open: rising ? bottom : top, close: rising ? top : bottom }
    const hint = field === 'high' ? 'The upper wick marks the high.' : field === 'low' ? 'The lower wick marks the low.'
      : `On a ${rising ? 'rising' : 'falling'} candle, the ${field} is at the ${values[field] === top ? 'top' : 'bottom'} of the body.`
    return { field, levels, rising, correct: values[field], choices: shuffled(levels), hint }
  })
}

function CandleChallenge({ onClose }) {
  const [questions, setQuestions] = useState(newRound)
  const [answers, setAnswers] = useState([])
  const [index, setIndex] = useState(0)
  const q = questions[index]
  const answered = answers.length > index
  const score = answers.filter((v, i) => v === questions[i].correct).length
  const restart = () => { setQuestions(newRound()); setIndex(0); setAnswers([]) }
  return <section aria-label="Candle Challenge" style={{ marginTop: 10 }}>
    <div className="row between wrapflex"><b>Candle Challenge</b><button className="btn small" onClick={onClose}>Close game</button></div>
    {q ? <>
      <p className="small">Practice candle · {index + 1} of {questions.length} · {q.rising ? 'Rising' : 'Falling'}</p>
      <div className="row wrapflex" style={{ gap: 18 }}>
        <svg width="102" height="100" viewBox="0 0 102 100" role="img"
          aria-label={`From top wick to bottom wick: ${q.levels.join(', ')}. The middle prices mark the candle body.`}>
          {q.levels.map((v, i) => <g key={v}>
            <line x1="8" y1={14 + i * 24} x2="56" y2={14 + i * 24} stroke="var(--line)" strokeDasharray="3 3" />
            <text x="62" y={18 + i * 24} fill="var(--text)" fontSize="12">{v}</text>
          </g>)}
          <g fill={q.rising ? 'var(--good)' : 'var(--bad)'} stroke={q.rising ? 'var(--good)' : 'var(--bad)'}>
            <line x1="30" y1="14" x2="30" y2="86" strokeWidth="2" /><rect x="20" y="38" width="20" height="24" />
          </g>
        </svg>
        <div><p style={{ margin: '0 0 8px' }}>Which price is the <b>{q.field}</b>?</p>
          <div className="row wrapflex" style={{ gap: 6 }}>{q.choices.map((v) =>
            <button key={v} className="btn small" disabled={answered} onClick={() => setAnswers([...answers, v])}>{v}</button>)}</div>
        </div>
      </div>
      {answered && <div><p className="small" role="status">{answers[index] === q.correct ? 'Correct.' : `The ${q.field} is ${q.correct}.`} {q.hint}</p>
        <button className="btn small" onClick={() => setIndex(index + 1)}>{index + 1 === questions.length ? 'See score' : 'Next candle'}</button></div>}
    </> : <div><p role="status">You identified {score} of {questions.length} prices correctly.</p><button className="btn small" onClick={restart}>Play again</button></div>}
  </section>
}

export default function ScanBreak({ active, tasks, playing, setPlaying, unavailable = false }) {
  const heatmap = getMarket() === 'IN' && tasks.some((t) => t.id === 'classify_in')
  if (!active && !playing) return null
  return <div style={{ margin: '10px 0' }}>
    <div className="row wrapflex" style={{ gap: 8 }}>
      <span className="small muted" role="status">{unavailable ? 'Scan status unavailable.' : active ? 'Scans continue while you explore or play.' : 'No scans running or queued.'}</span>
      <button className="btn small" onClick={() => go(heatmap ? 'heatmap' : 'guide')}>{heatmap ? 'Explore Heatmap' : 'Explore beginner guide'}</button>
      {!playing && <button className="btn small" onClick={() => setPlaying(true)}>Play Candle Challenge</button>}
    </div>
    {playing && <CandleChallenge onClose={() => setPlaying(false)} />}
  </div>
}
