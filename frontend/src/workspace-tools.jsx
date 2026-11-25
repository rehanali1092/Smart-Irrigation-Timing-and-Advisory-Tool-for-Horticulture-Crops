import { useEffect, useState } from 'react'
import { useWorkspaceData } from './operations.jsx'

export function Sidebar({ label, tabs, screen, onSelect }) {
  const [open, setOpen] = useState(false)
  return <aside className="sidebar">
    <button className="mobile-menu" aria-expanded={open} aria-controls="workspace-links"
      onClick={() => setOpen(value => !value)}>Navigation <span>{open ? '−' : '+'}</span></button>
    <nav id="workspace-links" className={`sidebar-links ${open ? 'is-open' : ''}`} aria-label={label}>
      <p className="eyebrow">{label}</p>
      {tabs.map(([key, title]) => <button key={key} aria-current={screen === key ? 'page' : undefined}
        onClick={() => { onSelect(key); setOpen(false) }}>{title}</button>)}
    </nav>
  </aside>
}

export function useSensorStream({ request, token, onExpired, onSample, cadence }) {
  const [active, setActive] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => {
    if (active === null) return
    const controller = new AbortController()
    let timer
    async function sample() {
      try {
        await request('/simulation/event', {
          token, signal: controller.signal, body: { field_id: active, event: 'sensor_tick' },
        })
        if (controller.signal.aborted) return
        onSample()
        timer = setTimeout(sample, cadence * 1000)
      } catch (failure) {
        if (controller.signal.aborted) return
        setActive(null)
        if (failure.status === 401) onExpired()
        else setError(failure.message)
      }
    }
    sample()
    return () => { clearTimeout(timer); controller.abort() }
  }, [active, request, token, onExpired, onSample, cadence])
  return { active, error, start: id => { setError(''); setActive(id) }, stop: () => setActive(null) }
}

const kinds = {
  reading: 'Sensor sample', advisory: 'Advisory', rain: 'Rain', irrigation: 'Irrigation',
}
const moisture = value => Number.isFinite(value) ? `${(value * 100).toFixed(2)}%` : 'Unavailable'

function detail(event) {
  if (event.kind === 'reading') {
    return `15 cm ${moisture(event.moisture_15cm)} · 30 cm ${moisture(event.moisture_30cm)} · Soil ${event.soil_temp_c?.toFixed(1)} °C · Air ${event.air_temp_c?.toFixed(1)} °C · Humidity ${event.humidity_pct?.toFixed(1)}%`
  }
  if (event.kind === 'advisory') return [event.decision, event.reason_en, ...(event.alerts ?? [])].filter(Boolean).join(' · ')
  if (event.kind === 'rain') return `${event.effective_mm} mm effective rain`
  if (event.kind === 'irrigation') return `${event.net_mm} mm net irrigation`
  return event.kind
}

export function Activity({ field, token, request, onExpired, revision, stream, officer, cadence }) {
  const [tick, setTick] = useState(0)
  const [filter, setFilter] = useState('all')
  const { data, error } = useWorkspaceData(`/fields/${field.id}/history?limit=75`, request, token,
    `${revision}-${tick}`, onExpired)
  useEffect(() => {
    const timer = setInterval(() => setTick(value => value + 1), cadence * 1000)
    return () => clearInterval(timer)
  }, [cadence])
  const events = data?.filter(event => filter === 'all' || event.kind === filter) ?? []
  const time = new Intl.DateTimeFormat('en', {
    timeZone: 'Asia/Karachi', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit',
  })
  return <section className="panel activity">
    <div className="section-top"><h2>Activity log</h2><span className="tag">DEMO DATA</span></div>
    <p className="operations-copy muted">Latest 75 records · refreshes every {cadence} seconds · Asia/Karachi</p>
    {officer && <div className="stream-actions">
      {stream.active !== null
        ? <button onClick={stream.stop}>Stop sensor simulation</button>
        : <button className="primary" onClick={() => stream.start(field.id)}>Start sensor simulation</button>}
      <p role="status">{stream.active === field.id ? 'Streaming for this orchard'
        : stream.active !== null ? 'Streaming for another orchard' : 'Sensor simulation paused'}</p>
    </div>}
    {officer && <p className="operations-copy muted">Each sample advances the simulated orchard clock. The stream runs while your workspace is open.</p>}
    {(error || stream.error) && <p className="error" role="alert">{error || stream.error}</p>}
    <label className="activity-filter" htmlFor="log-kind">Event type
      <select id="log-kind" value={filter} onChange={event => setFilter(event.target.value)}>
        <option value="all">All events</option>
        {Object.entries(kinds).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select>
    </label>
    {!data && !error && <p role="status">Loading activity…</p>}
    {data && events.length === 0 && <p>No records match this filter.</p>}
    <ul className="activity-feed">
      {events.map(event => <li key={event.id}>
        <div><strong>{kinds[event.kind] ?? event.kind}</strong>
          <time dateTime={event.timestamp}>{time.format(new Date(event.timestamp))}</time></div>
        <p>{detail(event)}</p>
      </li>)}
    </ul>
  </section>
}

export function Settings({ account, request, token, onExpired, onPasswordChanged, cadence, setCadence }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function changePassword(event) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    if (data.get('password') !== data.get('confirm')) {
      setError('The new passwords do not match.')
      return
    }
    setError('')
    setBusy(true)
    try {
      await request('/auth/password', { token, body: {
        current_password: data.get('current_password'), password: data.get('password'),
      } })
      onPasswordChanged()
    } catch (failure) {
      if (failure.status === 401) onExpired()
      else setError(failure.message)
    } finally { setBusy(false) }
  }
  return <div className="admin-grid">
    <section className="panel"><h2>Account</h2>
      <p className="operations-copy">{account.email}</p>
      {account.role !== 'admin' && <label>Activity refresh interval
        <select value={cadence} onChange={event => setCadence(Number(event.target.value))}>
          {[3, 5, 10].map(seconds => <option key={seconds} value={seconds}>{seconds} seconds</option>)}
        </select></label>}
    </section>
    <section className="panel"><h2>Change password</h2>
      <form className="admin-form" onSubmit={changePassword}>
        <label>Current password<input name="current_password" type="password" autoComplete="current-password" required /></label>
        <label>New password<input name="password" type="password" autoComplete="new-password" required minLength={8} /></label>
        <label>Confirm new password<input name="confirm" type="password" autoComplete="new-password" required minLength={8} /></label>
        {error && <p className="error" role="alert">{error}</p>}
        <button className="primary" disabled={busy}>{busy ? 'Saving…' : 'Change password'}</button>
      </form>
    </section>
  </div>
}
