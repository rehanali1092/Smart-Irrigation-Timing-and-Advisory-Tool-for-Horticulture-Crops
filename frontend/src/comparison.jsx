import { useState } from 'react'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useWorkspaceData } from './operations.jsx'
import { Icon } from './app-shell.jsx'

const models = [
  ['actual', 'Simulated reference', '#213b31'],
  ['baseline', 'FAO-56 baseline', '#9b5829'],
  ['calibrated', 'Calibrated balance', '#16705a'],
  ['ml', 'Lightweight ML', '#315e9b'],
]
const percentage = value => `${(value * 100).toFixed(1)}%`
const errorPoints = value => (value * 100).toFixed(2)

export function Comparison({ field, token, request, revision, onExpired }) {
  const { data, error } = useWorkspaceData(`/fields/${field.id}/compare`, request, token, revision, onExpired)
  if (error) return <p className="error" role="alert">{error}</p>
  if (!data) return <p role="status">Loading model comparison…</p>
  const available = models.filter(([key]) => key === 'actual' || key in data.rmse)
  return <section className="panel moisture">
    <div className="section-top"><h2>Next-day moisture predictions</h2><span className="tag">{data.data_label}</span></div>
    <p>Trained on the first {data.train_days} simulated days. Evaluated on the following {data.test_days} days.</p>
    <dl className="metrics">
      {models.slice(1).map(([key, label]) => <div className="metric" key={key}>
        <dt>{label}</dt><dd>{key in data.rmse ? <>{errorPoints(data.rmse[key])} <small>pp</small></> : 'Unavailable'}</dd>
      </div>)}
    </dl>
    <p>Root mean square error in percentage points. Lower values indicate closer predictions.</p>
    {!('ml' in data.rmse) && <p>Run <code>PYTHONPATH=backend python ml/train.py</code> to include the locally trained Ridge model.</p>}
    <ul className="legend">{available.map(([key, label, color]) => <li key={key}>
      <span style={{ borderColor: color }} />{label}</li>)}</ul>
    <div className="chart"><ResponsiveContainer width="100%" height="100%">
      <LineChart data={data.points} margin={{ top: 12, right: 22, bottom: 4, left: 0 }}>
        <CartesianGrid stroke="#d7e1db" vertical={false} />
        <XAxis dataKey="day" minTickGap={28} tickFormatter={day => `Day ${day}`} />
        <YAxis width={55} domain={['auto', 'auto']} tickFormatter={percentage} />
        <Tooltip formatter={percentage} labelFormatter={day => `Day ${day}`} />
        {available.map(([key, label, color]) => <Line key={key} dataKey={key} name={label} stroke={color}
          strokeWidth={key === 'actual' ? 3 : 2} strokeDasharray={key === 'baseline' ? '6 3' : undefined}
          dot={false} isAnimationActive={false} />)}
      </LineChart>
    </ResponsiveContainer></div>
  </section>
}

export function Calibration({ result }) {
  const rows = [
    ['Moisture trigger', result.old_threshold, result.new_threshold, percentage],
    ['Prediction error', result.before_rmse, result.after_rmse, value => `${errorPoints(value)} pp`],
  ]
  return <section className="panel">
    <div className="section-top"><h2>Soil behaviour changed</h2><span className="tag">DEMO DATA</span></div>
    <p className="operations-copy">The new soil preset’s baseline and calibrated model are compared on the same held-out simulated readings.</p>
    <div className="calibration-grid">{rows.map(([label, before, after, format]) => {
      const maximum = Math.max(before, after, Number.EPSILON)
      return <div className="metric calibration-chart" key={label}><h3>{label}</h3>
        {[[before, 'Before'], [after, 'After']].map(([value, period]) => <div className="calibration-row" key={period}>
          <span>{period}</span><div className="calibration-track" aria-hidden="true"><span data-period={period}
            style={{ width: `${value / maximum * 100}%` }} /></div><strong>{format(value)}</strong>
        </div>)}</div>
    })}</div>
  </section>
}

export function ReportDownload({ field, token, onExpired }) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function download(event) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const params = new URLSearchParams()
    for (const key of ['from', 'to']) if (form.get(key)) params.set(key, form.get(key))
    if (params.has('from') && params.has('to') && params.get('from') > params.get('to')) {
      setError('Start date must be on or before end date.')
      return
    }
    setError('')
    setBusy(true)
    try {
      const response = await fetch(`/api/fields/${field.id}/report.csv?${params}`, {
        headers: { Authorization: `Bearer ${token}` },
      })
      if (response.status === 401) return onExpired()
      if (!response.ok) throw new Error('The report could not be downloaded. Please try again.')
      const url = URL.createObjectURL(await response.blob())
      const link = document.createElement('a')
      link.href = url
      link.download = `orchard-${field.id}.csv`
      document.body.appendChild(link)
      link.click()
      link.remove()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }
  return <details className="panel report-panel">
    <summary><Icon name="report" /><strong>Orchard report</strong>
      <span>CSV download</span><Icon name="chevron" /></summary>
    <p className="operations-copy">Download demo readings, logged events, advisories and your notifications. Leave dates blank for all records.</p>
    <form className="report-form" onSubmit={download}>
      <label>Start date<input type="date" name="from" /></label>
      <label>End date<input type="date" name="to" /></label>
      <button disabled={busy}>{busy ? 'Preparing report…' : 'Download CSV report'}</button>
    </form>
    {error && <p className="error" role="alert">{error}</p>}
  </details>
}
