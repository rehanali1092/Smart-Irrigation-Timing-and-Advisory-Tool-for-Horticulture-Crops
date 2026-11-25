import { useEffect, useState } from 'react'

export function useWorkspaceData(path, request, token, revision, onExpired, pollSeconds = 0) {
  const [state, setState] = useState(null)
  useEffect(() => {
    if (!path) return
    const controller = new AbortController()
    let timer
    async function load() {
      try {
        const result = await request(path, { token, signal: controller.signal })
        if (controller.signal.aborted) return
        setState({ path, data: result, error: '', updatedAt: new Date(), pending: false })
      } catch (failure) {
        if (controller.signal.aborted) return
        if (failure.status === 401) onExpired()
        else setState(current => ({ ...current, path, error: failure.message, status: failure.status, pending: false }))
      } finally {
        if (!controller.signal.aborted) {
          if (pollSeconds > 0) timer = setTimeout(load, pollSeconds * 1000)
        }
      }
    }
    setState(current => ({ ...(current?.path === path ? current : null), path, pending: true, error: '' }))
    load()
    return () => { clearTimeout(timer); controller.abort() }
  }, [path, request, token, revision, onExpired, pollSeconds])
  return state?.path === path ? state : { data: null, error: '', pending: Boolean(path), updatedAt: null }
}

export function SimulationControls({ field, request, token, onExpired, onResult }) {
  const options = useWorkspaceData('/simulation/options', request, token, 0, onExpired)
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  async function run(event, parameters = {}) {
    setError('')
    setBusy(event)
    try {
      const next = await request('/simulation/event', {
        token, body: { field_id: field.id, event, ...parameters },
      })
      setResult(next)
      onResult(next)
    } catch (failure) {
      if (failure.status === 401) onExpired()
      else setError(failure.message)
    } finally {
      setBusy('')
    }
  }
  function submit(event, action, key, numeric = false) {
    event.preventDefault()
    const value = new FormData(event.currentTarget).get(key)
    run(action, { [key]: numeric ? Number(value) : value })
  }
  const drip = field.irrigation_method === 'drip'
  return <div className="operations">
    <section className="panel">
      <div className="section-top"><h2>One-click scenarios</h2><span className="tag">DEMO DATA</span></div>
      <p className="operations-copy">Run a scenario for {field.name} to see how the advisory responds.</p>
      {options.error && <p className="error" role="alert">{options.error}</p>}
      {!options.data && !options.error && <p role="status">Loading scenarios…</p>}
      <div className="scenario-grid">
        {options.data?.scenarios.map(([key, label]) => <button key={key}
          disabled={Boolean(busy) || (key === 'clogged' && !drip)} onClick={() => run(key)}>
          {busy === key ? 'Running…' : label}
        </button>)}
      </div>
      {!drip && <p className="operations-copy muted">Choose a drip-irrigated orchard to run Clogged emitter.</p>}
      <button disabled={Boolean(busy)} onClick={() => run('reset')}>Reset scenario</button>
    </section>
    {error && <p className="error" role="alert">{error}</p>}
    {result && <section className="panel story" aria-live="polite">
      <div className="section-top"><h2>{result.title}</h2><span className="tag">{result.data_label}</span></div>
      <div><h3>What happened</h3><p>{result.happened}</p></div>
      <div><h3>How the system reacted</h3><p>{result.reaction}</p></div>
    </section>}
    {options.data && <section className="panel">
      <h2>Manual controls</h2>
      <div className="manual-grid">
        {['rain', 'irrigation'].map(action => <form key={action}
          onSubmit={event => submit(event, action, 'amount_mm', true)}>
          <label>{action === 'rain' ? 'Effective rain (mm)' : 'Net irrigation (mm)'}
            <input name="amount_mm" type="number" min="0.01" step="any" required defaultValue={options.data.amount_mm} />
          </label>
          <button disabled={Boolean(busy)}>{action === 'rain' ? 'Add rain' : 'Log irrigation'}</button>
        </form>)}
        <form onSubmit={event => submit(event, 'sensor_fault', 'fault')}>
          <label>Sensor fault<select name="fault">
            <option value="spike">Spike</option><option value="stuck">Stuck</option><option value="dropout">Dropout</option>
          </select></label>
          <button disabled={Boolean(busy)}>Inject fault</button>
        </form>
        <form onSubmit={event => submit(event, 'soil_preset', 'preset')}>
          <label>Soil preset<select name="preset" key={field.soil_type}
            defaultValue={field.soil_type === 'sand' ? 'sandy' : field.soil_type}>
            <option value="sandy">Sandy</option><option value="loam">Loam</option><option value="clay">Clay</option>
          </select></label>
          <button disabled={Boolean(busy)}>Change soil</button>
        </form>
        <form onSubmit={event => submit(event, 'orchard_age', 'age')}>
          <label>Orchard age<select name="age" key={field.orchard_age} defaultValue={field.orchard_age}>
            <option value="young">Young</option><option value="medium">Medium</option><option value="mature">Mature</option>
          </select></label>
          <button disabled={Boolean(busy)}>Change age</button>
        </form>
        <div className="advance"><button disabled={Boolean(busy)} onClick={() => run('advance_day')}>
          Advance one day</button></div>
      </div>
    </section>}
  </div>
}

export function NotificationCenter({ notifications, token, request, onExpired, onRead, timestamp }) {
  const [working, setWorking] = useState(null)
  const [error, setError] = useState('')
  async function markRead(id) {
    setWorking(id)
    setError('')
    try {
      await request(`/notifications/${id}/read`, { token, body: {} })
      onRead()
    } catch (failure) {
      if (failure.status === 401) onExpired()
      else setError(failure.message)
    } finally {
      setWorking(null)
    }
  }
  return <section className="operations" aria-label="Notification list">
    {(error || notifications.error) && <p className="error" role="alert">{error || notifications.error}</p>}
    {!notifications.data && !notifications.error && <p role="status">Loading notifications…</p>}
    {notifications.data?.length === 0 && <p className="panel">No notifications yet.</p>}
    {notifications.data?.map(entry => <article className="panel notification" key={entry.id}>
      <div>
        <div className="notification-meta"><span className="tag">{entry.data_label}</span>
          <span>{timestamp.format(new Date(entry.timestamp))}</span>
          {!entry.read && <span className="unread">Unread</span>}</div>
        <h2>{entry.title}</h2>
        <p>{entry.message}</p>
      </div>
      {!entry.read && <button disabled={working !== null} onClick={() => markRead(entry.id)}>
        {working === entry.id ? 'Saving…' : 'Mark as read'}
      </button>}
    </article>)}
  </section>
}
