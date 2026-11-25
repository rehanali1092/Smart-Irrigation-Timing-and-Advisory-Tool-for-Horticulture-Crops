import { useCallback, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer,
  Tooltip, XAxis, YAxis,
} from 'recharts'
import { NotificationCenter, SimulationControls, useWorkspaceData } from './operations.jsx'
import { Calibration, Comparison, ReportDownload } from './comparison.jsx'
import { AdminWorkspace } from './admin.jsx'
import './styles.css'

const number = (value, digits = 1) => value == null ? 'Unavailable'
  : new Intl.NumberFormat('en', { maximumFractionDigits: digits }).format(value)
const percent = value => value == null ? 'Unavailable' : `${number(value * 100)}%`
const titleCase = value => value.replaceAll('_', ' ').replace(/^./, char => char.toUpperCase())
const timestamp = new Intl.DateTimeFormat('en', {
  timeZone: 'Asia/Karachi', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
})
const dateOnly = new Intl.DateTimeFormat('en', {
  timeZone: 'Asia/Karachi', day: 'numeric', month: 'short',
})

async function request(path, { token, signal, body } = {}) {
  const response = await fetch(`/api${path}`, {
    method: body ? 'POST' : 'GET', signal,
    headers: {
      ...(token && { Authorization: `Bearer ${token}` }),
      ...(body && { 'Content-Type': 'application/json' }),
    },
    body: body && JSON.stringify(body),
  })
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}))
    const error = new Error(typeof payload.detail === 'string' ? payload.detail
      : response.status >= 500 ? 'The service is unavailable. Please try again.'
      : 'The request could not be completed.')
    error.status = response.status
    throw error
  }
  return response.json()
}

function Brand() {
  return <span className="brand"><span className="brand-mark" aria-hidden="true"><i /><i /><i /></span>
    Smart Irrigation Advisor</span>
}

function Login({ onLogin, expired }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function submit(event) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    setBusy(true)
    setError('')
    try {
      const { access_token: token } = await request('/auth/login', {
        body: { email: form.get('email'), password: form.get('password') },
      })
      onLogin(token)
    } catch (failure) {
      setError(failure.status === 401 ? 'Check your email and password and try again.' : failure.message)
    } finally {
      setBusy(false)
    }
  }
  return <main className="login-layout">
    <aside className="login-side">
      <Brand />
      <div><p className="eyebrow">Citrus orchard management</p>
        <h1>Irrigation guidance for your orchard.</h1>
        <p>Review when to irrigate, how much water to apply, and how soil moisture is changing.</p>
      </div>
      <p className="login-note">Prototype · Simulated data</p>
    </aside>
    <section className="login-form">
      <form onSubmit={submit}>
        <h2>Sign in</h2>
        {expired && <p role="status">Your session expired. Sign in to continue.</p>}
        <label>Email<input name="email" type="email" autoComplete="username" required /></label>
        <label>Password<input name="password" type="password" autoComplete="current-password" required /></label>
        {error && <p className="error" role="alert">{error}</p>}
        <button className="primary" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
      </form>
    </section>
  </main>
}

function Metric({ label, value, unit }) {
  return <div className="metric"><dt>{label}</dt><dd>{value}{unit && value !== 'Unavailable' && <small> {unit}</small>}</dd></div>
}

function Advice({ advice }) {
  const due = advice.decision === 'Irrigate now'
  return <>
    <section className={`panel recommendation ${due ? 'due' : ''}`} aria-labelledby="decision">
      <div className="section-top"><p className="eyebrow">Current recommendation</p><span className="tag">{advice.data_label}</span></div>
      <h2 id="decision">{advice.decision}</h2>
      <p>{advice.reason_en}</p>
    </section>
    <dl className="metrics">
      <Metric label="Next irrigation" value={advice.days_to_next === 0 ? 'Now' : number(advice.days_to_next)}
        unit={advice.days_to_next > 0 ? 'days' : undefined} />
      <Metric label="Water per acre" value={number(advice.litres_per_acre, 0)} unit="L" />
      <Metric label="Estimated field runtime" value={number(advice.pump_minutes, 0)} unit="min" />
    </dl>
    <section className="panel observations">
      <div><h3>Moisture trigger</h3><p>{percent(advice.threshold)}</p></div>
      <div><h3>Last sensor reading</h3>
        <p>{advice.last_reading_at ? timestamp.format(new Date(advice.last_reading_at)) : 'Unavailable'}</p></div>
      {advice.water_mm != null && <div><h3>Gross application depth</h3><p>{number(advice.water_mm)} mm</p></div>}
    </section>
    {advice.alerts.length > 0 && <section className="panel alerts"><h3>Alerts</h3>
      <ul>{advice.alerts.map(alert => <li key={alert}>{alert}</li>)}</ul>
    </section>}
  </>
}

const SERIES = [
  { key: 'shallow', label: '15 cm', color: '#17674d' },
  { key: 'deep', label: '30 cm', color: '#275b99' },
  { key: 'forecast', label: 'Root-zone forecast', color: '#8a531b', dash: '7 4' },
]

function Moisture({ events, advice, eventsError }) {
  const observed = events?.filter(event => event.kind === 'reading').slice(0, 30).reverse() ?? []
  const points = observed.map(event => ({
    id: event.id, label: dateOnly.format(new Date(event.timestamp)),
    shallow: event.moisture_15cm * 100, deep: event.moisture_30cm * 100,
  }))
  for (const [index, value] of advice.predicted_moisture.entries()) {
    points.push({ id: `forecast-${index}`, label: `Day +${index + 1}`, forecast: value * 100 })
  }
  const eventsByDate = new Map()
  for (const event of events ?? []) {
    if (event.kind !== 'irrigation' && event.kind !== 'rain') continue
    const day = dateOnly.format(new Date(event.timestamp))
    const labels = eventsByDate.get(day) ?? new Set()
    labels.add(titleCase(event.kind))
    eventsByDate.set(day, labels)
  }
  const chartEvents = points.filter(point => eventsByDate.has(point.label))
  const levels = [
    ['Field capacity', advice.field_capacity, '#52665b', '2 4'],
    ['Trigger', advice.threshold, '#62564e', '5 3'],
    ['Wilting point', advice.wilting_point, '#8d4d42', '2 4'],
  ].filter(([, value]) => value != null)
  return <section className="panel moisture">
    <div className="section-top"><h2>Soil moisture</h2><span className="tag">DEMO DATA</span></div>
    <p>Volumetric water content by sensor depth.</p>
    {eventsError && <p className="error" role="alert">{eventsError}</p>}
    {!events && !eventsError && <p role="status">Loading sensor readings…</p>}
    {points.length === 0 && events && <p>No moisture readings or forecasts are available.</p>}
    {points.length > 0 && <>
      <ul className="legend" aria-label="Chart series">{SERIES.map(series =>
        <li key={series.key}><span style={{ borderColor: series.color,
          borderTopStyle: series.dash ? 'dashed' : 'solid' }} />{series.label}</li>)}
        {levels.map(([label, value, color]) => <li key={label}><span style={{
          borderColor: color, borderTopStyle: 'dashed',
        }} />{label}: {percent(value)}</li>)}
        {chartEvents.length > 0 && <li>Vertical markers: rain or irrigation</li>}</ul>
      <div className="chart">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={points} margin={{ top: 12, right: 20, bottom: 4, left: 0 }}>
            <CartesianGrid stroke="#d7e1db" vertical={false} />
            <XAxis dataKey="id" tickFormatter={id => points.find(point => point.id === id)?.label ?? ''}
              minTickGap={30} tick={{ fill: '#3d554b', fontSize: 14 }} />
            <YAxis width={49} tickFormatter={value => `${value}%`}
              tick={{ fill: '#3d554b', fontSize: 14 }} />
            <Tooltip formatter={value => `${number(value)}%`} labelFormatter={id => {
              const point = points.find(item => item.id === id)
              const labels = [...(eventsByDate.get(point?.label) ?? [])]
              return [point?.label, ...labels].filter(Boolean).join(' · ')
            }} />
            {levels.map(([label, value, color, dash]) => <ReferenceLine key={label} y={value * 100}
              stroke={color} strokeDasharray={dash} ifOverflow="extendDomain" />)}
            {chartEvents.map(point => <ReferenceLine key={point.id} x={point.id}
              stroke="#727a70" strokeDasharray="3 4" />)}
            {SERIES.map(series => <Line key={series.key} type="linear" dataKey={series.key}
              name={series.label} stroke={series.color} strokeDasharray={series.dash}
              strokeWidth={2.5} dot={false} isAnimationActive={false} />)}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <details><summary>View chart data</summary>
        <div className="table-scroll"><table>
          <thead><tr><th scope="col">Date</th>{SERIES.map(series => <th key={series.key} scope="col">{series.label}</th>)}<th scope="col">Events</th></tr></thead>
          <tbody>{points.map(point => <tr key={point.id}><th scope="row">{point.label}</th>
            {SERIES.map(series => <td key={series.key}>{point[series.key] == null ? '—' : `${number(point[series.key])}%`}</td>)}
            <td>{[...(eventsByDate.get(point.label) ?? [])].join(', ') || '—'}</td></tr>)}</tbody>
        </table></div>
      </details>
    </>}
  </section>
}

function FieldDetail({ field, token, screen, onExpired }) {
  const [advice, setAdvice] = useState(null)
  const [events, setEvents] = useState(null)
  const [error, setError] = useState('')
  const [eventsError, setEventsError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    const options = { token, signal: controller.signal }
    request(`/fields/${field.id}/advisory`, options).then(setAdvice).catch(failure => {
      if (controller.signal.aborted) return
      if (failure.status === 401) onExpired()
      else setError(failure.message)
    })
    request(`/fields/${field.id}/history`, options).then(setEvents).catch(failure => {
      if (controller.signal.aborted) return
      if (failure.status === 401) onExpired()
      else setEventsError(failure.message)
    })
    return () => controller.abort()
  }, [field.id, token, onExpired])
  return <div className="field-content">
    {error && <p role="alert" className="error">{error}</p>}
    {!advice && !error && <p role="status">Loading orchard advice…</p>}
    {advice && (screen === 'moisture'
      ? <><Moisture events={events} advice={advice} eventsError={eventsError} />
        {advice.calibration && <Calibration result={advice.calibration} />}</>
      : <><Advice advice={advice} /><ReportDownload field={field} token={token} onExpired={onExpired} /></>)}
  </div>
}

function WorkspaceFrame({ account, onLogout, children }) {
  return <>
    <a className="skip" href="#main-content">Skip to content</a>
    <header className="topbar"><div className="shell topbar-inner"><Brand />
      <div className="account"><span>{titleCase(account.role)}</span><button onClick={onLogout}>Sign out</button></div>
    </div></header>
    <div className="prototype"><div className="shell">PROTOTYPE - SIMULATED DATA</div></div>
    {children}
  </>
}

function Workspace({ account, fields, token, onExpired }) {
  const team = account.role !== 'farmer'
  const [screen, setScreen] = useState(team ? 'orchards' : 'advisory')
  const [selected, setSelected] = useState(fields[0]?.id)
  const [updatedFields, setUpdatedFields] = useState({})
  const field = updatedFields[selected] ?? fields.find(item => item.id === selected)
  const [reload, setReload] = useState(0)
  const refresh = () => setReload(value => value + 1)
  const dashboard = useWorkspaceData(team ? '/dashboard' : null, request, token, reload, onExpired)
  const notifications = useWorkspaceData('/notifications', request, token, reload, onExpired)
  const unread = notifications.data?.filter(entry => !entry.read).length ?? 0
  const tabs = [...(team ? [['orchards', 'Orchards']] : []),
    ['advisory', 'Advisory'], ['moisture', 'Soil moisture'], ['compare', 'Compare models'],
    ...(team ? [['simulation', 'Simulation controls']] : []),
    ['notifications', unread ? `Notifications (${unread})` : 'Notifications']]
  const fieldScreen = ['advisory', 'moisture', 'compare', 'simulation'].includes(screen)
  return <main className="shell workspace" id="main-content">
      <div className="workspace-heading">
        <div><p className="eyebrow">{team ? `${titleCase(account.role)} workspace` : 'Farmer workspace'}</p>
          <h1>{screen === 'orchards' ? 'Orchard overview'
            : screen === 'notifications' ? 'Notifications'
              : screen === 'simulation' ? 'Simulation controls' : field?.name ?? 'Your orchards'}</h1></div>
        {fieldScreen && fields.length > 0 && <div className="selector">
          <label htmlFor="orchard-select">Orchard</label>
          <select id="orchard-select" value={selected} onChange={event => setSelected(Number(event.target.value))}>
            {fields.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select></div>}
      </div>
      <nav aria-label="Workspace" className="workspace-nav">
        {tabs.map(([key, label]) => <button key={key} onClick={() => setScreen(key)}
          aria-current={screen === key ? 'page' : undefined}>{label}</button>)}
      </nav>
      {screen === 'orchards' && <>
        <p className="operations-copy muted">Orchard statuses use simulated sensor readings and demo weather.</p>
        {dashboard.error && <p className="error" role="alert">{dashboard.error}</p>}
        {!dashboard.data && !dashboard.error && <p role="status">Loading orchard status…</p>}
        <div className="orchard-list">
        {(dashboard.data ?? []).map(item => <button className="panel orchard" key={item.id} onClick={() => {
          setSelected(item.id); setScreen('advisory')
        }}><span className="section-top"><span className="tag">{item.data_label}</span>
          <span className="field-status" data-status={item.status}>{item.status}</span></span><strong>{item.name}</strong>
          <span>{titleCase(item.soil_type)} · {titleCase(item.irrigation_method)}</span>
          <span className="muted">Last reading: {item.last_reading_at
            ? timestamp.format(new Date(item.last_reading_at)) : 'Unavailable'}</span>
          {item.alerts.length > 0 && <span className="muted">{item.alerts.join(' · ')}</span>}
          <span className="orchard-link">View advisory</span></button>)}
        </div></>}
      {['advisory', 'moisture'].includes(screen) && field && <>
        <div className="field-meta"><p>{titleCase(field.crop)} · {titleCase(field.orchard_age)} · {titleCase(field.soil_type)} · {titleCase(field.irrigation_method)}</p>
          <button onClick={refresh}>Refresh</button></div>
        <FieldDetail key={`${field.id}-${reload}`} field={field} token={token} screen={screen} onExpired={onExpired} />
      </>}
      {screen === 'simulation' && field && <SimulationControls key={field.id} field={field} token={token}
        request={request} onExpired={onExpired} onResult={result => {
          setUpdatedFields(previous => ({ ...previous, [field.id]: result.field }))
          refresh()
        }} />}
      {screen === 'compare' && field && <Comparison key={field.id} field={field} token={token}
        revision={reload} request={request} onExpired={onExpired} />}
      {screen === 'notifications' && <NotificationCenter notifications={notifications} token={token}
        request={request} onExpired={onExpired} onRead={refresh} timestamp={timestamp} />}
      {screen !== 'notifications' && fields.length === 0 && <p className="panel empty">No orchards are available for this account.</p>}
    </main>
}

function App() {
  const [token, setToken] = useState(() => sessionStorage.getItem('irrigation-token'))
  const [session, setSession] = useState(null)
  const [expired, setExpired] = useState(false)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const signOut = useCallback((timedOut = false) => {
    sessionStorage.removeItem('irrigation-token')
    setSession(null)
    setError('')
    setToken(null)
    setExpired(timedOut)
  }, [])
  const expire = useCallback(() => signOut(true), [signOut])
  useEffect(() => {
    if (!token) return
    const controller = new AbortController()
    const options = { token, signal: controller.signal }
    request('/auth/me', options)
      .then(async account => {
        const fields = account.role === 'admin' ? [] : await request('/fields', options)
        if (!controller.signal.aborted) setSession({ account, fields })
      })
      .catch(failure => {
        if (controller.signal.aborted) return
        if (failure.status === 401) signOut(true)
        else setError(failure.message)
      })
    return () => controller.abort()
  }, [token, attempt, signOut])
  if (!token) return <Login expired={expired} onLogin={next => {
    sessionStorage.setItem('irrigation-token', next)
    setToken(next)
  }} />
  if (error) return <main className="shell workspace"><p role="alert" className="error">{error}</p>
    <button onClick={() => { setError(''); setAttempt(value => value + 1) }}>Retry</button>{' '}
    <button onClick={() => signOut()}>Sign out</button></main>
  if (!session) return <main className="shell workspace"><p role="status">Loading your orchards…</p></main>
  return <WorkspaceFrame account={session.account} onLogout={() => signOut()}>
    {session.account.role === 'admin'
      ? <AdminWorkspace request={request} token={token} onExpired={expire}
        email={session.account.email} timestamp={timestamp} />
      : <Workspace {...session} token={token} onExpired={expire} />}
  </WorkspaceFrame>
}

createRoot(document.getElementById('root')).render(<App />)
