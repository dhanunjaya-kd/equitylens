import React from 'react'
import { useOffline } from '../offline'

const when = (t) => {
  if (!t) return ''
  const d = new Date(t), today = new Date()
  const hm = d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  return d.toDateString() === today.toDateString() ? `today ${hm}` : `${d.toLocaleDateString([], { day: 'numeric', month: 'short' })} ${hm}`
}

// Shown while EquityLens can't be reached: the page keeps the last saved values instead of going blank.
export default function OfflineBar() {
  const s = useOffline()
  if (s.back) {
    return (
      <div className="offline-bar ok" role="status">
        <span>Connected to EquityLens again.</span>
        <button className="btn small" type="button" onClick={() => window.location.reload()}>Refresh now</button>
      </div>
    )
  }
  if (!s.offline) return null
  return (
    <div className="offline-bar" role="status">
      <span className="dot" />
      <span>
        <b>Offline</b> — can't reach EquityLens on this network.{' '}
        {s.oldest ? <>Showing values saved on this device{` (oldest ${when(s.oldest)})`}. They are not live.</> : 'Pages opened earlier still show their last values.'}
        {' '}It reconnects by itself when the PC is reachable again.
      </span>
    </div>
  )
}

// A page whose code can't be downloaded (offline, never opened before) says so instead of blanking the app.
export class PageGuard extends React.Component {
  constructor(p) { super(p); this.state = { err: null }; this.retry = () => { if (this.state.err) window.location.reload() } }
  componentDidMount() { window.addEventListener('eql-online', this.retry) }
  componentWillUnmount() { window.removeEventListener('eql-online', this.retry) }
  static getDerivedStateFromError(err) { return { err } }
  render() {
    if (!this.state.err) return this.props.children
    return (
      <div className="empty">
        <div style={{ marginBottom: 10 }}>This page couldn't load — EquityLens may be out of reach on this network.</div>
        <button className="btn small" type="button" onClick={() => window.location.reload()}>Try again</button>
      </div>
    )
  }
}
