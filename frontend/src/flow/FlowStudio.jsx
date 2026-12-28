import { useCallback, useContext, useEffect, useId, useMemo, useRef, useState } from 'react'
import { ActivePage, useRefresh } from '../refresh'
import { UniverseChips, useUniv } from '../components/ui'
import { api, go, me, univLabel, watchlist } from '../util'
import { useAppearance, workspaces, palettes } from '../appearance'
import { buildHistory, lengths, periods, typeNames, cashNet, money, val, multi, paint } from './model'
import { draw } from './charts'
import './studio.css'

const views = ['Streams', 'Drill-down', 'Rotation', 'Compare']
const initial = { view: 0, by: 0, pin: null, detail: null, subset: 0, page: 0, pair: [], compareStocks: false }
const isReduced = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches
function HistoryLoader({ univ }) {
  const owner = me()?.role === 'owner'
  const [snapshot, setSnapshot] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const active = useContext(ActivePage)
  const generation = useRef(0)
  const load = useCallback(
    async (manual = false) => {
      const id = ++generation.current
      setBusy(true)
      try {
        const payload = await api(
          '/api/moneyflow/history' + (manual ? '/refresh' : '') + '?basis=2&universe=' + encodeURIComponent(univ),
          manual ? { method: 'POST' } : {},
        )
        if (id !== generation.current) return
        if (!payload?.dates) throw new Error('History is unavailable. Try again shortly.')
        setSnapshot(payload)
        setError('')
      } catch (e) {
        if (id === generation.current) setError(e.message)
      } finally {
        if (id === generation.current) setBusy(false)
      }
    },
    [univ],
  )
  useEffect(() => {
    load()
    return () => {
      generation.current++
    }
  }, [load])
  useRefresh(
    () => {
      if (!busy) return load()
    },
    snapshot?.loading ? (snapshot.dates.length < 10 ? 3000 : 7000) : 180000,
  )
  const n = snapshot?.dates.length || 0
  const model = useMemo(() => (n && snapshot.stocks.length ? buildHistory(snapshot) : null), [snapshot])
  // Only reset navigation when array positions or group identifiers change.
  const membership = useMemo(() => model && JSON.stringify([model.ids, model.names]), [model])
  const status =
    error || snapshot?.message || (!n && !snapshot?.loading && !busy ? 'No saved delivery history yet.' : '')
  return (
    <div className="flow-studio">
      <div className="eq-top">
        <strong className="eq-page">Money flow</strong>
        <span>{snapshot && !snapshot.demo ? snapshot.scope || univLabel(univ) : univLabel(univ)}</span>
        <span className="eq-sample">
          {snapshot?.demo ? 'Demo data · ' : ''}
          {n ? 'End of day · ' + snapshot.dates.at(-1) : 'End-of-day estimates'}
        </span>
      </div>
      <div className="eq-heads">
        <UniverseChips />
        <button className="eq-action" disabled={busy || snapshot?.loading} onClick={() => load(owner)}>
          Refresh
        </button>
      </div>
      {snapshot?.loading && (
        <progress className="eq-loading" aria-label="Delivery sessions loaded" max={snapshot.target} value={n} />
      )}
      {(status || snapshot?.loading || !model || snapshot?.actions_incomplete || (!!n && n < 63)) && (
        <div className="eq-status" role="status">
          {snapshot?.loading
            ? 'Loading delivery history · ' + n + ' / ' + snapshot.target + ' sessions. '
            : busy
              ? 'Checking saved sessions… '
              : ''}
          {status} {!!n && n < 63 && '3M needs 63 sessions. '}
          {snapshot?.actions_incomplete && 'Corporate action coverage is incomplete. Check returns before using them. '}
          {snapshot && !snapshot.automatic && !snapshot.loading
            ? owner
              ? 'Manual updates. Use Refresh to load more history.'
              : 'Delivery updates are set to manual.'
            : ''}
          {!!n && !model && 'No delivery data for this universe.'}
        </div>
      )}
      {model && <FlowBoard key={membership} model={model} data={snapshot} active={active} />}
    </div>
  )
}
export default function FlowStudio() {
  const [univ] = useUniv()
  return <HistoryLoader key={univ} univ={univ} />
}

function Segments({ values, selected, onPick, disabled = () => false, label, className = 'eq-seg' }) {
  return (
    <div className={className} role="group" aria-label={label}>
      {values.map((name, i) => (
        <button key={name} aria-pressed={i === selected} disabled={disabled(i)} onClick={() => onPick(i)}>
          {name}
        </button>
      ))}
    </div>
  )
}

function Metric({ title, value, number, note }) {
  return (
    <div>
      <div className="eq-micro">{title}</div>
      <div className={'eq-mid ' + paint(number)}>{value}</div>
      {note && <span className="eq-note">{note}</span>}
    </div>
  )
}

function Quote({ market, period, day, data, by }) {
  const k = lengths[period]
  const paired = market.matched
  const count = market.members.length
  const cashCount = (kind) => data.cash[kind].slice(day - k + 1, day + 1).filter(Number.isFinite).length
  const cashNote = (kind) =>
    cashCount(kind) === k ? 'All ' + k + ' sessions' : cashCount(kind) + '/' + k + ' sessions · incomplete'
  const pool = by === 2 ? data.stocks.filter((s) => s.themes.length).length : data.listed
  const range = data.dates.slice(day - k + 1, day + 1)
  const flags = data.stocks
    .filter((s) => by !== 2 || s.themes.length)
    .flatMap((s) =>
      Object.entries(s.events || {})
        .filter(([date]) => range.includes(date))
        .map(([date, e]) => ({ ...e, date, symbol: s.symbol })),
    )
  const pending = flags.filter((e) => e.pending).length
  const cash = (kind) => cashNet(data.cash[kind], day, lengths[period])
  return (
    <>
      <div className="eq-quote">
        <div className="eq-quote-main">
          <div>
            <div className="eq-micro">Net estimate · {periods[period]}</div>
            <div className={'eq-big ' + paint(market.v)}>
              {money(market.v)} <small>cr</small>
            </div>
            <span className="eq-note">
              {count}/{pool} stocks{by === 2 ? ' in themes' : ''}
            </span>
          </div>
        </div>
        <Metric
          title="Positive stocks"
          value={count ? market.up + ' / ' + count : '—'}
          note={count ? market.down + ' negative · ' + (count - market.up - market.down) + ' flat' : 'No complete data'}
        />
        <Metric
          title={'Prior ' + periods[period]}
          value={money(market.old)}
          number={market.old}
          note={paired ? paired + ' matched' : 'No matched history'}
        />
        {paired > 0 && paired < count && (
          <Metric
            title="Matched now"
            value={money(market.comparable)}
            number={market.comparable}
            note={paired + ' matched'}
          />
        )}
        <div className="eq-macro">
          <Metric
            title="Activity"
            value={multi(market.activity)}
            note={market.activity == null ? 'No baseline' : 'Matched stocks'}
          />
        </div>
        {['fii', 'dii'].map((kind) => (
          <div key={kind} className="eq-macro">
            <Metric
              title={kind.toUpperCase() + ' · market'}
              value={money(cash(kind))}
              number={cash(kind)}
              note={cashNote(kind)}
            />
          </div>
        ))}
      </div>
      <div className="eq-evidence">
        <span>
          {range[0]}
          {k > 1 && ' – ' + range.at(-1)} · ₹ cr ·{' '}
          {by === 2 ? 'Curated themes · each stock counted once' : 'Delivery-based estimate'}
        </span>
        <span>
          {data.listed - count} outside this total{pending > 0 && ' · ' + pending + ' records held for review'}
        </span>
        {flags.length > 0 && (
          <details>
            <summary>
              {flags.length} {flags.length === 1 ? 'price check' : 'price checks'}
            </summary>
            <div className="eq-checks">
              {flags.map((e) => (
                <div key={e.date + e.symbol}>
                  <b>{e.symbol}</b> · {e.date} ·{' '}
                  {e.pending ? 'Excluded · price basis unresolved' : e.factor + '× share adjustment'}
                </div>
              ))}
            </div>
          </details>
        )}
      </div>
    </>
  )
}

function StockRecord({ row, dates, day, k, netTotal, demo }) {
  const dataSource = demo ? 'Demo data.' : 'From the daily delivery file.'
  const decimal = (x) => x.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 4 })
  return (
    <details className="eq-record">
      <summary>
        Daily calculation · {k} {k === 1 ? 'session' : 'sessions'}
      </summary>
      <div className="eq-table">
        <table>
          <thead>
            <tr>
              <th>Session</th>
              <th>Price change</th>
              <th>Delivery value (₹ cr)</th>
              <th>Signed estimate (₹ cr)</th>
            </tr>
          </thead>
          <tbody>
            {dates.slice(day - k + 1, day + 1).map((d, j) => {
              const i = day - k + 1 + j
              const e = row.events?.[d]
              const v = row.value[i],
                ppm = row.ppm[i]
              const complete = Number.isFinite(v) && Number.isFinite(ppm)
              const net = complete ? (v * Math.sign(ppm)) / 1e7 : null
              return (
                <tr key={d}>
                  <td>
                    {d}
                    {e && (
                      <small>
                        {e.pending
                          ? 'Price under review'
                          : e.factor +
                            '× adjustment · reference ₹' +
                            decimal(e.basis) +
                            ' · ' +
                            e.delivered.toLocaleString('en-IN') +
                            ' shares × ₹' +
                            decimal(e.close)}
                      </small>
                    )}
                  </td>
                  <td>{complete ? (ppm / 10000).toFixed(2) + '%' : '—'}</td>
                  <td>{complete ? decimal(v / 1e7) : '—'}</td>
                  <td className={paint(net)}>{complete ? decimal(net) : '—'}</td>
                </tr>
              )
            })}
          </tbody>
          <tfoot>
            <tr>
              <th colSpan={3}>{netTotal == null ? 'Incomplete period' : 'Period estimate (₹ cr)'}</th>
              <th className={paint(netTotal)}>{netTotal == null ? '—' : decimal(netTotal)}</th>
            </tr>
          </tfoot>
        </table>
      </div>
      <div className="eq-description">
        {dataSource} Delivered shares × closing price gives the delivery value. Direction uses the price change for each
        session. The period total uses unrounded values.
      </div>
    </details>
  )
}

function Playback({ model, day, period, by, move, playing, setPlaying }) {
  const k = lengths[period],
    end = model.dates.length - 1,
    start = Math.max(k - 1, end - 19)
  const tape = useMemo(
    () =>
      Array.from({ length: end - start + 1 }, (_, i) => {
        const amounts = model.db
          .filter((x) => x.groups[by].length)
          .map((x) => model.total(x.id, start + i, k))
          .filter((n) => n != null)
        return amounts.length ? amounts.reduce((a, b) => a + b, 0) : null
      }),
    [model, by, k, start, end],
  )
  const max = Math.max(0.001, ...tape.map((v) => Math.abs(v)))
  return (
    <div className="eq-history">
      <div className="eq-replay-title">
        <button
          className="eq-play"
          disabled={start === end}
          aria-label={playing ? 'Pause replay' : 'Play session replay'}
          onClick={() => {
            if (!playing && day === end) move(start)
            setPlaying(!playing)
          }}
        >
          {playing ? 'Ⅱ' : '▶'}
        </button>
        <div>
          <b className="eq-asof">Replay · {model.dates[day]}</b>
          <span className="eq-range">
            Session {day - start + 1} of {tape.length} · {periods[period]} net
          </span>
        </div>
      </div>
      <div className="eq-scrub">
        <svg
          className="eq-strip"
          viewBox={'0 0 ' + tape.length * 20 + ' 44'}
          preserveAspectRatio="none"
          aria-hidden="true"
        >
          <line x1="0" x2="100%" y1="22" y2="22" stroke="var(--line)" />
          {tape.map((v, i) => {
            const h = v == null ? 0 : Math.max(1.5, (Math.abs(v) / max) * 17)
            const selected = day === start + i
            return (
              <g key={i} transform={'translate(' + 20 * i + ' 0)'}>
                {selected && <rect x={1} width="18" height="44" rx="3" fill="var(--q-on)" />}
                <rect
                  x={4}
                  y={v >= 0 ? 22 - h : 22}
                  width={12}
                  height={h}
                  rx="1.5"
                  opacity={selected ? 1 : day < start + i ? 0.25 : 0.7}
                  fill={v < 0 ? 'var(--chart-down)' : 'var(--chart-up)'}
                />
                {selected && <line x1="10" x2="10" y1="0" y2="44" stroke="var(--q-mark)" strokeWidth="1.5" />}
              </g>
            )
          })}
        </svg>
        <input
          className="eq-t"
          type="range"
          aria-label="Replay session"
          min={start}
          max={end}
          disabled={start === end}
          value={day}
          aria-valuetext={model.dates[day] + ', ' + money(tape[day - start])}
          onChange={(e) => move(Number(e.target.value))}
        />
      </div>
      <div className="eq-step">
        <button aria-label="Previous session" disabled={day <= start} onClick={() => move(day - 1)}>
          ‹
        </button>
        <button aria-label="Next session" disabled={day >= end} onClick={() => move(day + 1)}>
          ›
        </button>
      </div>
    </div>
  )
}

function Chart({ model, context, state, stars, action, active, valid }) {
  const [width, setWidth] = useState(800)
  const [hover, setHover] = useState(null)
  const [cursor, setCursor] = useState(null)
  const [reduced, setReduced] = useState(isReduced)
  const curves = useRef(new Map()),
    frame = useRef(null)
  const id = useId().replace(/[^a-zA-Z0-9]/g, '')
  const appearance = useAppearance()
  const isDark = workspaces[appearance.workspace].mode === 'dark'
  const [green, red] = palettes[appearance.palette][isDark ? 'dark' : 'light']
  const colors = appearance.palette === 'measure' ? {} : { green, red, pos: green, neg: red }
  const probe = state.detail !== null || state.view === 3
  const k = lengths[state.period]
  const at = cursor == null ? null : Math.min(cursor, k)
  useEffect(() => {
    const query = matchMedia('(prefers-reduced-motion: reduce)')
    const change = () => setReduced(query.matches)
    query.addEventListener('change', change)
    const observer = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width > 0) setWidth(Math.floor(entry.contentRect.width))
    })
    observer.observe(frame.current)
    return () => {
      observer.disconnect()
      query.removeEventListener('change', change)
    }
  }, [])
  const drawing = valid
    ? draw({
        model,
        state,
        context,
        stars,
        width,
        hover: state.pin === null ? hover : null,
        cursor: at,
        oldCurves: curves.current,
        isDark,
        colors,
        touch: matchMedia('(pointer: coarse)').matches,
        reduced,
        uid: 'flow' + id,
      })
    : null
  useEffect(() => {
    if (drawing) curves.current = drawing.curves
  }, [drawing])
  function point(e) {
    const box = e.currentTarget.getBoundingClientRect()
    setCursor(Math.min(k, Math.max(0, Math.round(((e.clientX - box.left) * k) / box.width))))
  }
  function keyProbe(e) {
    if (['ArrowLeft', 'ArrowRight'].includes(e.key)) {
      e.preventDefault()
      setCursor(Math.max(0, Math.min(k, (at ?? k) + (e.key === 'ArrowLeft' ? -1 : 1))))
    } else if (e.key === 'Escape') setCursor(null)
  }
  const pages = drawing ? Math.ceil(drawing.count / drawing.limit) : 0
  return (
    <>
      <div
        ref={frame}
        className="eq-graph"
        onPointerLeave={() => {
          setHover(null)
          setCursor(null)
        }}
      >
        {!drawing ? (
          <div className="eq-status">
            No complete data for this selection. Try a shorter period, another group or a different stock.
          </div>
        ) : (
          <>
            <div className={'eq-drawing ' + (!active || state.frozen || reduced ? 'eq-hold' : '')}>
              <svg
                aria-hidden="true"
                className="eq-graphic"
                viewBox={'0 0 ' + width + ' ' + drawing.height}
                width={width}
                height={drawing.height}
                dangerouslySetInnerHTML={{ __html: drawing.graph }}
              />
            </div>
            <div className="eq-targets">
              {drawing.hits.map((h) => {
                const selector = h.act.startsWith('pick:') || h.act.startsWith('drill:')
                return (
                  <button
                    key={h.act + '-' + h.y}
                    className="eq-hit"
                    data-act={h.act}
                    aria-label={h.label}
                    aria-pressed={selector ? h.selected : undefined}
                    style={{
                      left: (100 * h.x) / width + '%',
                      top: (100 * h.y) / drawing.height + '%',
                      width: (100 * h.w) / width + '%',
                      height: (100 * h.h) / drawing.height + '%',
                    }}
                    onPointerEnter={(e) => {
                      if (selector && e.pointerType === 'mouse' && !state.playing) setHover(+h.act.split(':')[1])
                    }}
                    onPointerLeave={() => {
                      if (selector) setHover(null)
                    }}
                    onPointerMove={
                      h.act === 'probe'
                        ? (e) => {
                            if (e.pointerType === 'mouse') point(e)
                          }
                        : undefined
                    }
                    onKeyDown={h.act === 'probe' ? keyProbe : undefined}
                    onClick={(e) => {
                      if (h.act === 'probe') {
                        if (e.detail) point(e)
                        else setCursor(at == null ? k : null)
                        return
                      }
                      setHover(null)
                      setCursor(null)
                      action(h.act)
                    }}
                  />
                )
              })}
            </div>
            {probe && at != null && (
              <span className="eq-a11y" aria-live="polite">
                {model.dates[state.day - k + at] || 'Start'}
              </span>
            )}
          </>
        )}
      </div>
      {pages > 1 && (
        <div className="eq-pagebar">
          <button className="eq-action" disabled={!drawing.page} onClick={() => action('page:' + (drawing.page - 1))}>
            ‹ Previous
          </button>
          <span>
            {drawing.page + 1} / {pages}
            {state.view < 2 && !drawing.page ? ' · Highest & lowest' : ''}
          </span>
          <button
            className="eq-action"
            disabled={drawing.page + 1 >= pages}
            onClick={() => action('page:' + (drawing.page + 1))}
          >
            Next ›
          </button>
        </div>
      )}
      {drawing && (
        <div className="eq-legend">
          {drawing.legend.map(([color, label], i) => (
            <span key={i}>
              {color && <i className="eq-dot" style={{ background: color }} />}
              {label}
            </span>
          ))}
        </div>
      )}
    </>
  )
}

function FindStock({ model, onSelect }) {
  const [query, setQuery] = useState('')
  const [index, setIndex] = useState(0)
  const filter = query.trim().toUpperCase()
  const list = filter
    ? model.db
        .filter((x) => x.name.includes(filter) || x.company.toUpperCase().includes(filter))
        .sort((a, b) => Number(b.name.startsWith(filter)) - Number(a.name.startsWith(filter)))
        .slice(0, 6)
    : []
  const id = useId()
  const active = Math.min(index, list.length - 1)
  function pick(i) {
    setQuery('')
    setIndex(0)
    if (list[i]) onSelect(list[i].id)
  }
  function key(e) {
    if (e.key === 'Escape') pick(-1)
    if (e.key === 'Enter') pick(active)
    if (list.length && ['ArrowDown', 'ArrowUp'].includes(e.key)) {
      e.preventDefault()
      setIndex((active + (e.key === 'ArrowDown' ? 1 : -1) + list.length) % list.length)
    }
  }
  return (
    <div className="eq-find">
      <input
        type="search"
        placeholder="Find stock"
        aria-label="Find stock in this universe"
        role="combobox"
        aria-autocomplete="list"
        aria-controls={id}
        aria-expanded={!!filter}
        aria-activedescendant={active >= 0 ? id + active : undefined}
        value={query}
        onKeyDown={key}
        onChange={(e) => {
          setQuery(e.target.value)
          setIndex(0)
        }}
        onBlur={() => pick(-1)}
      />
      {filter && (
        <div id={id} role="listbox">
          {!list.length && <div role="status">No match in this universe</div>}
          {list.map((r, i) => (
            <button
              key={r.id}
              id={id + i}
              tabIndex={-1}
              role="option"
              aria-selected={i === active}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => pick(i)}
            >
              <b>{r.name}</b>
              <span>{r.company}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

function FlowBoard({ data, model, active }) {
  const [route, setRoute] = useState(initial)
  const [offset, setOffset] = useState(0)
  const [selectedPeriod, choosePeriod] = useState(null)
  const [playing, setPlaying] = useState(false)
  const [frozen, setFrozen] = useState(isReduced)
  const [notes, setNotes] = useState(false)
  const [edition, bump] = useState(0)
  const history = useRef([])
  const period =
    selectedPeriod != null && lengths[selectedPeriod] <= data.dates.length
      ? selectedPeriod
      : data.dates.length >= 5
        ? 1
        : 0
  const end = data.dates.length - 1,
    k = lengths[period]
  const day = Math.max(k - 1, end - offset)
  const { view, by, pin, detail, subset, compareStocks, pair } = route
  const state = { ...route, period, day, playing, frozen }
  const context = useMemo(() => model.snapshot(day, k, by), [model, day, k, by])
  const { market, stocks, groups, byId } = context
  const selected = byId.get(pin)
  const stock = detail == null ? null : stocks[detail]
  const basis = selected || market
  const available = stocks.filter((x) => x.v != null)
  const choices = compareStocks ? available : groups
  const pairValid = pair.length === 2 && pair.every((id) => choices.some((x) => x.id === id)) && pair[0] !== pair[1]
  const valid = stock
    ? stock.v != null
    : view === 3
      ? pairValid
      : view === 5 || (!!groups.length && (pin === null || !!selected))
  const currentList = useMemo(() => watchlist.active(), [edition])
  const stars = useMemo(
    () => new Set(currentList.items.map((x) => model.lookup.get(x.symbol)).filter((id) => id != null)),
    [model, currentList],
  )
  useEffect(() => {
    const refresh = () => bump((v) => v + 1)
    window.addEventListener('eql-watch', refresh)
    window.addEventListener('eql-data', refresh)
    return () => {
      window.removeEventListener('eql-watch', refresh)
      window.removeEventListener('eql-data', refresh)
    }
  }, [])
  useEffect(() => {
    if (!playing) return
    if (!active || day >= end) {
      setPlaying(false)
      return
    }
    const timer = setTimeout(() => setOffset((v) => Math.max(0, v - 1)), 1200)
    return () => clearTimeout(timer)
  }, [active, day, end, playing])
  useEffect(() => {
    const hide = () => {
      if (document.hidden) setPlaying(false)
    }
    document.addEventListener('visibilitychange', hide)
    return () => document.removeEventListener('visibilitychange', hide)
  }, [])
  function update(changes, remember = false) {
    setPlaying(false)
    if (remember) {
      history.current.push(route)
      if (history.current.length > 50) history.current.shift()
    }
    setRoute({ ...route, page: 0, ...changes })
  }
  function back() {
    setPlaying(false)
    setRoute(history.current.pop() || { ...initial, by })
  }
  function compare(isStock, preferred, second, remember = true) {
    const options = isStock ? available.slice().sort((a, b) => Math.abs(b.v) - Math.abs(a.v)) : groups
    const a = preferred ?? options[0]?.id
    const b = second ?? options.find((x) => x.id !== a)?.id
    update({ view: 3, detail: null, pin: null, subset: 0, compareStocks: isStock, pair: [a, b] }, remember)
  }
  function mode(next) {
    if (next === 1 && view === 0 && pin != null && !stock) {
      action('members')
      return
    }
    history.current = []
    if (next === 3) {
      compare(!!stock, stock?.id ?? pin, null, !!stock)
      return
    }
    update({ ...initial, by, view: next, pin: view === 4 && next === 0 ? pin : null })
  }
  function setPeriod(i) {
    if (lengths[i] > end + 1) return
    setPlaying(false)
    choosePeriod(i)
    setOffset((v) => Math.min(v, end + 1 - lengths[i]))
    setRoute((r) => ({ ...r, page: 0 }))
  }
  function action(act) {
    const [name, a, b] = act.split(':'),
      id = Number(a)
    switch (name) {
      case 'pick':
        update({ pin: pin === id ? null : id, page: route.page })
        break
      case 'members':
      case 'hub':
      case 'drill':
        update({ view: 4, subset: name === 'hub' ? id : 0, pin: name === 'drill' ? id : pin, detail: null }, true)
        break
      case 'cell':
        setPeriod(Number(b))
        update({ view: 0, pin: id }, true)
        break
      case 'stock':
        update({ detail: id }, true)
        break
      case 'period':
      case 'sort':
        setPeriod(id)
        break
      case 'page':
        update({ page: id, pin: view === 0 ? null : pin })
        break
    }
  }
  const changes = [1, -1]
    .map(
      (sign) =>
        groups
          .filter((g) => g.old != null && g.old * sign < 0 && g.comparable * sign > 0)
          .sort((a, b) => sign * (b.delta - a.delta))[0],
    )
    .filter(Boolean)
  const goBack = (
    <button className="eq-action" onClick={back}>
      ‹ Back
    </button>
  )
  const side = !!subset ? (subset > 0 ? ' · Inflows' : ' · Outflows') : ''
  const displayed = (view === 5 ? [...stars] : basis.members)
    .map((i) => stocks[i])
    .filter((x) => x.v != null && (!subset || x.v * subset > 0))
  const dataDate = data.dates[day]
  const details = () => {
    if (stock)
      return (
        <div className="eq-caption">
          <div>
            <b>
              {stock.name} · {money(stock.v)} cr
            </b>
            <div className="eq-description">{model.db[detail].company}</div>
          </div>
          <div className="eq-flex">
            {goBack}
            <button
              className="eq-action"
              aria-pressed={stars.has(detail)}
              title={currentList.name}
              onClick={() => watchlist.toggle(stock.name, model.db[detail].company, null)}
            >
              {stars.has(detail) ? '★ Saved' : '☆ Save'}
            </button>
            {(!data.demo || stock.name === 'TESTCO' || stock.name === 'TESTBANK') && (
              <button className="eq-action" onClick={() => go('stock/' + stock.name)}>
                Open report
              </button>
            )}
            <button className="eq-action" onClick={() => compare(true, detail)}>
              Compare
            </button>
          </div>
        </div>
      )
    if (view === 0 && pin != null)
      return (
        <div className="eq-caption">
          <div>
            <b>
              {model.names[by][pin]} · {money(selected?.v)} cr
            </b>
            <div className="eq-description">
              {selected?.members.length || 0} stocks · {selected?.matched || 0} matched · {multi(selected?.activity)}{' '}
              activity
            </div>
          </div>
          <div className="eq-flex">
            {history.current.length > 0 && goBack}
            <button className="eq-action" disabled={!selected} onClick={() => action('members')}>
              Drill down
            </button>
            <button
              className="eq-action"
              onClick={() => {
                history.current = []
                update({ pin: null })
              }}
            >
              All
            </button>
          </div>
        </div>
      )
    if (view === 2 && changes.length)
      return (
        <div className="eq-flips">
          {changes.map((g) => (
            <button className="eq-flip" key={g.id} onClick={() => action('drill:' + g.id)}>
              <span>
                <small>{g.v > 0 ? 'Turned positive' : 'Turned negative'}</small>
                <b>{g.name}</b>
              </span>
              <span>
                <span className={paint(g.old)}>{val(g.old)}</span> →{' '}
                <strong className={paint(g.comparable)}>{val(g.comparable)}</strong>
                <small>{g.matched} matched</small>
              </span>
            </button>
          ))}
          {changes.length === 2 && (
            <button className="eq-action" onClick={() => compare(false, changes[0].id, changes[1].id)}>
              Compare reversals
            </button>
          )}
        </div>
      )
    if (view === 3)
      return (
        <>
          <div className="eq-caption">
            <b>Head to head</b>
            <div className="eq-flex">
              {history.current.length > 0 && goBack}
              <Segments
                values={[typeNames[by], 'Stocks']}
                label="Comparison type"
                selected={Number(compareStocks)}
                onPick={(i) => compare(!!i, null, null, false)}
              />
            </div>
          </div>
          <div className="eq-selects">
            {[0, 1].map((i) => (
              <label key={i}>
                <i className="eq-dot" style={{ background: i ? '#159cca' : '#8e76ed' }} />
                <select
                  aria-label={(i ? 'Second' : 'First') + ' selection'}
                  value={choices.some((x) => x.id === pair[i]) ? pair[i] : ''}
                  onChange={(e) => {
                    const other = 1 - i,
                      next = [...pair],
                      value = Number(e.target.value)
                    if (value === next[other]) next[other] = pair[i]
                    next[i] = value
                    update({ pair: next })
                  }}
                >
                  <option disabled value="">
                    Choose…
                  </option>
                  {choices
                    .slice()
                    .sort((a, b) => a.name.localeCompare(b.name))
                    .map((x) => (
                      <option key={x.id} value={x.id}>
                        {x.name}
                      </option>
                    ))}
                </select>
              </label>
            ))}
          </div>
        </>
      )
    if (view >= 4)
      return (
        <div className="eq-caption">
          <div>
            <b>{view === 5 ? currentList.name : (model.names[by][pin] || 'All stocks') + side}</b>
            <div className="eq-description">
              {displayed.length} stocks · {money(displayed.length ? displayed.reduce((s, x) => s + x.v, 0) : null)} cr
            </div>
          </div>
          <div className="eq-flex">
            {goBack}
            {view === 4 && selected && (
              <button className="eq-action" onClick={() => compare(false, pin)}>
                Compare
              </button>
            )}
          </div>
        </div>
      )
  }
  const range = period === 0 ? dataDate : data.dates[day - k + 1] + ' – ' + dataDate
  const move = (d) => {
    setPlaying(false)
    setOffset(end - d)
  }
  return (
    <div className="eq-board">
      <div className="eq-nav">
        <Segments
          className="eq-modes"
          label="Money flow view"
          values={views}
          selected={view === 4 ? 1 : view}
          onPick={mode}
        />
        <FindStock model={model} onSelect={(id) => update({ detail: id, pin: null }, true)} />
        <button
          className="eq-saved"
          title={currentList.name}
          aria-label="Saved stocks in active watchlist"
          aria-pressed={view === 5}
          onClick={() => (view === 5 ? back() : update({ view: 5, detail: null, pin: null, subset: 0 }, true))}
        >
          ★ <span className="eq-long">Saved</span> {stars.size}
        </button>
      </div>
      <div className="eq-filter">
        <Segments
          values={typeNames}
          selected={by}
          label="Group stocks"
          onPick={(i) => {
            history.current = []
            update({ ...initial, by: i, view: view === 1 || view === 2 ? view : 0 })
          }}
        />
        <Segments
          values={periods}
          selected={period}
          label="Period"
          onPick={setPeriod}
          disabled={(i) => lengths[i] > end + 1}
        />
        {view <= 1 && !stock && (
          <button
            className="eq-pause"
            aria-label={frozen ? 'Play flow particles' : 'Pause flow particles'}
            onClick={() => setFrozen((v) => !v)}
          >
            {frozen ? '▶' : 'Ⅱ'}
          </button>
        )}
      </div>
      <Quote market={market} period={period} day={day} data={data} by={by} />
      <div className="eq-extra">
        {details()}
        {stock && (
          <StockRecord
            demo={data.demo}
            netTotal={stock.v}
            row={data.stocks[detail]}
            dates={data.dates}
            day={day}
            k={k}
          />
        )}
      </div>
      <Chart
        model={model}
        state={state}
        context={context}
        stars={stars}
        action={action}
        active={active && !playing}
        valid={valid}
      />
      <Playback model={model} by={by} day={day} period={period} move={move} setPlaying={setPlaying} playing={playing} />
      <div className="eq-foot">
        <span aria-live={playing ? 'off' : 'polite'}>
          {range} · {market.members.length}/{data.listed} stocks · ₹ cr{by === 2 ? ' · Overlapping themes' : ''}
        </span>
        <button aria-expanded={notes} onClick={() => setNotes(!notes)}>
          Data notes
        </button>
      </div>
      {notes && (
        <div className="eq-notes">
          <b>Estimated direction.</b> Delivered shares × close on up days, negative on down days and zero on unchanged
          days. Each stock’s net determines its side. The 1W, 1M and 3M windows use 5, 21 and 63 sessions. Activity
          compares gross delivery value with the preceding equal period. Prior, matched now, changes, rank shifts and
          reversals use the same stocks in both windows. Incomplete cash periods are withheld. A dash means incomplete
          coverage or no baseline.{' '}
          {by === 2
            ? 'Themes are curated and non-exhaustive. A stock can appear in several themes and counts once in the total. '
            : ''}
          Only complete windows enter the estimates. Splits and bonuses change the price reference, never the reported
          quantity or close. Daily price changes above 30% in absolute terms are withheld for review. Replay uses
          current membership. Group price changes are medians. Provisional market-wide cash figures for these dates are
          FII {money(cashNet(data.cash.fii, day, k))} and DII {money(cashNet(data.cash.dii, day, k))} cr. The estimate
          does not identify buyers or sellers. Stars update {currentList.name}.
        </div>
      )}
    </div>
  )
}
