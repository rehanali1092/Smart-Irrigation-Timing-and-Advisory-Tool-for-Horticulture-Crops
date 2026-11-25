import { useCallback, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer,
  Tooltip, XAxis, YAxis,
} from 'recharts'
import { NotificationCenter, SimulationControls, useWorkspaceData } from './operations.jsx'
import { Calibration, Comparison, ReportDownload } from './comparison.jsx'
import { AdminWorkspace } from './admin.jsx'
import { Activity, Settings, useSensorStream } from './workspace-tools.jsx'
import { BrandMark, Icon, WorkspaceFrame } from './app-shell.jsx'
import orchardImage from './assets/citrus-orchard.webp'
import { WeatherView } from './weather.jsx'
import { AddOrchardButton, OrchardSetup } from './orchard-setup.jsx'
import { IrrigationRecord } from './irrigation-record.jsx'
import './styles.css'

const number = (value, digits = 1) => value == null ? 'Unavailable'
  : new Intl.NumberFormat('en', { maximumFractionDigits: digits }).format(value)
const percent = (value, digits = 1) => value == null ? 'Unavailable' : `${number(value * 100, digits)}%`
const titleCase = value => value.replaceAll('_', ' ').replace(/^./, char => char.toUpperCase())
const timestamp = new Intl.DateTimeFormat('en', {
  timeZone: 'Asia/Karachi', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
})
const dateOnly = new Intl.DateTimeFormat('en', {
  timeZone: 'Asia/Karachi', day: 'numeric', month: 'short',
})
const syncTime = new Intl.DateTimeFormat('en', {
  timeZone: 'Asia/Karachi', hour: 'numeric', minute: '2-digit', second: '2-digit',
})

async function request(path, { token, signal, body, method = body ? 'POST' : 'GET' } = {}) {
  const response = await fetch(`/api${path}`, {
    method, signal, cache: 'no-store',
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

function Login({ onLogin, expired, passwordChanged }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [recover, setRecover] = useState(false)
  const [requested, setRequested] = useState(false)
  async function submit(event) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    setBusy(true)
    setError('')
    try {
      if (recover) {
        await request('/auth/recovery', { body: { email: form.get('email') } })
        setRequested(true)
        return
      }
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
    <div className="login-side">
      <img src={orchardImage} alt="" width="1120" height="1400" fetchPriority="high" />
      <div className="login-brand"><BrandMark />
        <h1>Smart Irrigation Advisor</h1>
        <p>Know when to water.</p>
      </div>
    </div>
    <section className="login-form" aria-labelledby="sign-in-title">
      <form onSubmit={submit}>
        <h2 id="sign-in-title">{recover ? 'Forgot password' : 'Sign in'}</h2>
        {expired && <p role="status">Your session expired. Sign in to continue.</p>}
        {passwordChanged && !recover && <p role="status">Password updated. Sign in again.</p>}
        {recover && <p>Submit your email and contact the demo administrator to verify your identity.</p>}
        {requested && recover && <p role="status">Request received. Contact the administrator for the next step.</p>}
        <label>Email<input name="email" type="email" autoComplete="username" required /></label>
        {!recover && <label>Password<input name="password" type="password" autoComplete="current-password" required /></label>}
        {error && <p className="error" role="alert">{error}</p>}
        <button className="primary" disabled={busy}>{busy ? 'Please wait…' : recover ? 'Request password reset' : 'Sign in'}</button>
        <button className="login-link" type="button" disabled={busy} onClick={() => {
          setRecover(value => !value); setError(''); setRequested(false)
        }}>{recover ? 'Back to sign in' : 'Forgot password?'}</button>
      </form>
    </section>
  </main>
}

function Metric({ label, value, unit, empty = 'Unavailable' }) {
  return <div className="metric"><dt>{label}</dt>
    <dd className={value == null ? 'metric-empty' : undefined}>
      {value ?? empty}{value != null && unit && <small> {unit}</small>}
    </dd></div>
}

function Advice({ advice }) {
  const due = advice.decision === 'Irrigate now'
  return <div className="advice-board">
    <section className={`panel recommendation ${due ? 'due' : ''}`} aria-labelledby="decision">
      <div className="section-top"><div className="recommendation-label"><Icon name="advisory" />
        <p className="eyebrow">Current recommendation</p></div><span className="tag">{advice.data_label}</span></div>
      <h2 id="decision">{advice.decision}</h2>
      <p>{advice.reason_en}</p>
    </section>
    <section className="panel field-summary">
      <h2>Field conditions</h2>
      <dl>
        <div><dt>{advice.moisture_source === 'model' ? 'Root-zone moisture (model)' : 'Root-zone moisture'}</dt>
          <dd>{percent(advice.root_zone_moisture, 2)}</dd></div>
        <div><dt>Moisture trigger</dt><dd>{percent(advice.threshold)}</dd></div>
        {advice.threshold != null && advice.field_capacity != null &&
          <div><dt>Estimated target band</dt><dd>{percent(advice.threshold)}–{percent(advice.field_capacity)}</dd></div>}
        <div><dt>Last sensor reading</dt>
          <dd>{advice.last_reading_at ? timestamp.format(new Date(advice.last_reading_at)) : 'Unavailable'}</dd></div>
        {advice.water_mm != null && <div><dt>Gross application depth</dt><dd>{number(advice.water_mm)} mm</dd></div>}
      </dl>
    </section>
    <dl className="metrics advice-metrics">
      <Metric label="Next irrigation" value={advice.days_to_next === 0 ? 'Now'
        : advice.days_to_next == null ? null : number(advice.days_to_next)}
        empty={advice.decision === 'Wait: rain expected' ? 'After rain check' : advice.decision === 'Wait' && advice.predicted_moisture.length ? 'Beyond forecast' : 'Unavailable'}
        unit={advice.days_to_next > 0 ? 'days' : undefined} />
      <Metric label="Water per acre" value={advice.litres_per_acre == null ? null : number(advice.litres_per_acre, 0)}
        unit="L" empty={advice.decision.startsWith('Wait') ? 'None advised' : 'Unavailable'} />
      <Metric label="Estimated field runtime" value={advice.pump_minutes == null ? null : number(advice.pump_minutes, 0)}
        unit="min" empty={advice.decision.startsWith('Wait') ? 'None advised' : 'Unavailable'} />
    </dl>
    {advice.alerts.length > 0 && <section className="panel alerts"><h3>Alerts</h3>
      <ul>{advice.alerts.map(alert => <li key={alert}>{alert}</li>)}</ul>
    </section>}
  </div>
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
    sampleTime: timestamp.format(new Date(event.timestamp)),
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
              return [point?.sampleTime ?? point?.label, ...labels].filter(Boolean).join(' · ')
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
          <tbody>{points.map(point => <tr key={point.id}><th scope="row">{point.sampleTime ?? point.label}</th>
            {SERIES.map(series => <td key={series.key}>{point[series.key] == null ? '—' : `${number(point[series.key])}%`}</td>)}
            <td>{[...(eventsByDate.get(point.label) ?? [])].join(', ') || '—'}</td></tr>)}</tbody>
        </table></div>
      </details>
    </>}
  </section>
}

function FieldDetail({ field, token, screen, onExpired, advisory, history, onRecorded }) {
  const { data: advice, error } = advisory
  return <div className="field-content">
    {error && <p role="alert" className="error">{error}</p>}
    {!advice && !error && <p role="status">Loading orchard advice…</p>}
    {advice && (screen === 'moisture'
      ? <><Moisture events={history.data} advice={advice} eventsError={history.error} />
        {advice.calibration && <Calibration result={advice.calibration} />}</>
      : <><Advice advice={advice} /><IrrigationRecord key={field.id} field={field} advice={advice}
        request={request} token={token} onExpired={onExpired} onRecorded={onRecorded} />
        <ReportDownload field={field} token={token} onExpired={onExpired} /></>)}
  </div>
}

function Workspace({ account, fields: initialFields, token, onExpired, onLogout, onPasswordChanged }) {
  const team = account.role !== 'farmer'
  const [screen, setScreen] = useState(team ? 'orchards' : 'advisory')
  const [openAdd, setOpenAdd] = useState(false)
  const [selected, setSelected] = useState(initialFields[0]?.id)
  const [updatedFields, setUpdatedFields] = useState({})
  const fieldMap = new Map(initialFields.map(item => [item.id, item]))
  for (const item of Object.values(updatedFields)) fieldMap.set(item.id, item)
  const fields = [...fieldMap.values()]
  const field = fieldMap.get(selected)
  const [reload, setReload] = useState(0)
  const refresh = useCallback(() => setReload(value => value + 1), [])
  const [cadence, setCadence] = useState(() => {
    const stored = Number(localStorage.getItem('irrigation-refresh-seconds'))
    return [3, 5, 10].includes(stored) ? stored : 5
  })
  function updateCadence(value) {
    localStorage.setItem('irrigation-refresh-seconds', String(value))
    setCadence(value)
  }
  const stream = useSensorStream({ request, token, onExpired, onSample: refresh, cadence })
  const dashboard = useWorkspaceData(team ? '/dashboard' : null, request, token, reload, onExpired,
    screen === 'orchards' ? cadence : 0)
  const notifications = useWorkspaceData('/notifications', request, token, reload, onExpired)
  const unread = notifications.data?.filter(entry => !entry.read).length ?? 0
  const tabs = [...(team ? [['orchards', 'Orchards'], ['setup', 'Orchard setup']] : []),
    ['advisory', 'Advisory'], ['moisture', 'Soil moisture'], ['weather', 'Weather'],
    ['activity', 'Activity log'], ['compare', 'Compare models'],
    ...(team ? [['simulation', 'Simulation controls']] : []),
    ['notifications', 'Notifications', unread], ['settings', 'Settings']]
  const showReadings = ['advisory', 'moisture'].includes(screen)
  const fieldScreen = showReadings || ['weather', 'compare', 'simulation', 'activity'].includes(screen)
  const advisory = useWorkspaceData(showReadings && field ? `/fields/${field.id}/advisory` : null,
    request, token, reload, onExpired, cadence)
  const history = useWorkspaceData(screen === 'moisture' && field ? `/fields/${field.id}/history?limit=100` : null,
    request, token, reload, onExpired, cadence)
  const pending = advisory.pending || history.pending
  const syncedAt = screen === 'moisture'
    ? (advisory.updatedAt && history.updatedAt && (advisory.updatedAt < history.updatedAt ? advisory.updatedAt : history.updatedAt))
    : advisory.updatedAt
  return <WorkspaceFrame account={account} onLogout={onLogout} label="Orchard management"
    tabs={tabs} screen={screen} onSelect={key => { setOpenAdd(false); setScreen(key) }}>
      <div className="workspace-heading">
        <div className="workspace-title">
          <h1>{screen === 'settings' ? 'Settings' : screen === 'activity' ? 'Orchard activity' : screen === 'orchards' ? 'Orchard overview'
            : screen === 'notifications' ? 'Notifications'
              : screen === 'simulation' ? 'Simulation controls' : screen === 'weather' ? 'Weather'
                : screen === 'setup' ? 'Orchard setup'
                : screen === 'compare' ? 'Compare models' : field?.name ?? 'Your orchards'}</h1>
          {showReadings && field && <p className="workspace-subtitle">
            {titleCase(field.crop)} · {titleCase(field.orchard_age)} · {titleCase(field.soil_type)} · {titleCase(field.irrigation_method)}
          </p>}
        </div>
        {screen === 'orchards' && team && <AddOrchardButton onClick={() => { setOpenAdd(true); setScreen('setup') }} />}
        {fieldScreen && fields.length > 0 && <div className="heading-controls"><div className="selector">
          <label htmlFor="orchard-select">Orchard</label>
          <select id="orchard-select" value={selected} onChange={event => setSelected(Number(event.target.value))}>
            {fields.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select></div>
          {showReadings && <button className="icon-button refresh-button" disabled={pending} onClick={refresh}>
            <Icon name="refresh" />{pending ? 'Refreshing…' : 'Refresh'}
          </button>}
        </div>}
      </div>
      {showReadings && field && <div className="sync-status">
        <span>{advisory.error || history.error ? 'Sync interrupted' : `Auto-refresh every ${cadence}s`}</span>
        {syncedAt && <span>Last synced <time dateTime={syncedAt.toISOString()}>{syncTime.format(syncedAt)} PKT</time></span>}
      </div>}
      {stream.active !== null && screen !== 'activity' && <div className="panel stream-actions">
        <span role="status">Sensor simulation running</span><button onClick={stream.stop}>Stop sensor simulation</button>
      </div>}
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
      {showReadings && field &&
        <FieldDetail field={field} token={token} screen={screen} onExpired={onExpired} advisory={advisory} history={history} onRecorded={refresh} />
      }
      {screen === 'weather' && field && <WeatherView key={field.id} field={field} request={request}
        token={token} onExpired={onExpired} revision={reload} cadence={cadence} />}
      {screen === 'setup' && <OrchardSetup fields={fields} request={request} token={token}
        onExpired={onExpired} focusOnOpen={openAdd} onSaved={item => {
          setUpdatedFields(previous => ({ ...previous, [item.id]: item }))
          setSelected(item.id)
          refresh()
        }} />}
      {screen === 'simulation' && field && <SimulationControls key={field.id} field={field} token={token}
        request={request} onExpired={onExpired} onResult={result => {
          setUpdatedFields(previous => ({ ...previous, [field.id]: result.field }))
          refresh()
        }} />}
      {screen === 'compare' && field && <Comparison key={field.id} field={field} token={token}
        revision={reload} request={request} onExpired={onExpired} />}
      {screen === 'activity' && field && <Activity key={field.id} field={field} token={token} request={request}
        revision={reload} onExpired={onExpired} stream={stream} officer={team} cadence={cadence} />}
      {screen === 'settings' && <Settings account={account} request={request} token={token} onExpired={onExpired}
        onPasswordChanged={onPasswordChanged} cadence={cadence} setCadence={updateCadence} />}
      {screen === 'notifications' && <NotificationCenter notifications={notifications} token={token}
        request={request} onExpired={onExpired} onRead={refresh} timestamp={timestamp} />}
      {fieldScreen && fields.length === 0 && <p className="panel empty">No orchards are available for this account.</p>}
    </WorkspaceFrame>
}

function App() {
  const [token, setToken] = useState(() => sessionStorage.getItem('irrigation-token'))
  const [session, setSession] = useState(null)
  const [expired, setExpired] = useState(false)
  const [passwordChanged, setPasswordChanged] = useState(false)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const signOut = useCallback((timedOut = false) => {
    sessionStorage.removeItem('irrigation-token')
    setSession(null)
    setError('')
    setToken(null)
    setExpired(timedOut)
    setPasswordChanged(false)
  }, [])
  const expire = useCallback(() => signOut(true), [signOut])
  const afterPasswordChange = useCallback(() => {
    signOut()
    setPasswordChanged(true)
  }, [signOut])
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
  if (!token) return <Login expired={expired} passwordChanged={passwordChanged} onLogin={next => {
    sessionStorage.setItem('irrigation-token', next)
    setToken(next)
  }} />
  if (error) return <main className="shell workspace"><p role="alert" className="error">{error}</p>
    <button onClick={() => { setError(''); setAttempt(value => value + 1) }}>Retry</button>{' '}
    <button onClick={() => signOut()}>Sign out</button></main>
  if (!session) return <main className="shell workspace"><p role="status">Loading your orchards…</p></main>
  return session.account.role === 'admin'
    ? <AdminWorkspace request={request} token={token} onExpired={expire} onLogout={() => signOut()}
      account={session.account} onPasswordChanged={afterPasswordChange} timestamp={timestamp} />
    : <Workspace {...session} token={token} onExpired={expire} onLogout={() => signOut()} onPasswordChanged={afterPasswordChange} />
}

createRoot(document.getElementById('root')).render(<App />)
