import { useState } from 'react'
import { Icon } from './app-shell.jsx'

const number = value => new Intl.NumberFormat('en', { maximumFractionDigits: 1 }).format(value)
const time = new Intl.DateTimeFormat('en', {
  timeZone: 'Asia/Karachi', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit',
})

export function IrrigationRecord({ field, advice, request, token, onExpired, onRecorded }) {
  const [mode, setMode] = useState('litres')
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(null)
  const [busy, setBusy] = useState(false)
  const last = advice.last_irrigation
  async function record(event) {
    event.preventDefault()
    const form = event.currentTarget
    const fields = new FormData(form)
    const body = { [mode]: Number(fields.get('amount')) }
    if (fields.get('applied_at')) body.applied_at = new Date(fields.get('applied_at')).toISOString()
    setError('')
    setSaved(null)
    setBusy(true)
    try {
      const result = await request(`/fields/${field.id}/irrigation`, { token, body })
      setSaved(result)
      form.reset()
      onRecorded()
    } catch (failure) {
      if (failure.status === 401) onExpired()
      else setError(failure.message)
    } finally { setBusy(false) }
  }
  return <details className="panel report-panel">
    <summary><Icon name="advisory" /><strong>Record irrigation</strong><Icon name="chevron" /></summary>
    <p className="operations-copy muted">Log water already applied to this orchard. The entry appears in the activity log and on the moisture chart when readings are available.</p>
    <form className="admin-form" onSubmit={record}>
      <div className="orchard-form-grid">
        <label>Measurement<select value={mode} onChange={event => setMode(event.target.value)}>
          <option value="litres">Water applied (litres)</option>
          <option value="runtime_minutes">Pump runtime (minutes)</option>
        </select></label>
        <label>{mode === 'litres' ? 'Litres applied' : 'Minutes run'}<input key={mode} name="amount" type="number" min="0.001" step="any" required /></label>
        <label>Applied at (optional, device time)<input name="applied_at" type="datetime-local" /></label>
      </div>
      <p className="muted">Leave the time blank to use the current orchard clock.</p>
      <button className="primary form-submit" disabled={busy}>{busy ? 'Recording…' : 'Save irrigation record'}</button>
      {error && <p className="error" role="alert">{error}</p>}
      {saved && <p role="status">Recorded {number(saved.applied_litres)} L.
        {!saved.affects_balance && ' This historical entry was saved without changing the current water balance.'}</p>}
    </form>
    {last && <div className="record-summary">
      <h3>Last recorded irrigation</h3>
      <p className="muted">{time.format(new Date(last.timestamp))} PKT · DEMO DATA</p>
      <dl>
        <div><dt>Recommended for the orchard</dt><dd>{last.recommended_litres == null ? 'No amount advised' : `${number(last.recommended_litres)} L`}</dd></div>
        <div><dt>Recorded for the orchard</dt><dd>{number(last.applied_litres)} L</dd></div>
      </dl>
      <p>{last.response === 'awaiting' ? 'Awaiting the next sensor reading.'
        : last.moisture_change != null ? `Moisture change since irrigation: ${last.moisture_change >= 0 ? '+' : ''}${number(last.moisture_change * 100)} percentage points.`
          : 'A before-and-after moisture comparison is unavailable.'}</p>
    </div>}
  </details>
}
