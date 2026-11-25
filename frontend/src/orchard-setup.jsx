import { useState } from 'react'
import { useWorkspaceData } from './operations.jsx'

const label = value => value.replaceAll('_', ' ').replace(/^./, char => char.toUpperCase())

export function OrchardSetup({ fields, onSaved, request, token, onExpired }) {
  const [selected, select] = useState('')
  const { data, error } = useWorkspaceData('/orchard-setup/options', request, token, 0, onExpired)
  const [notice, setNotice] = useState('')
  const field = fields.find(item => String(item.id) === selected)
  return <div className="operations">
    <label className="weather-source">Orchard profile
      <select value={selected} onChange={event => { select(event.target.value); setNotice('') }}>
        <option value="">Add a new orchard</option>
        {fields.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select>
    </label>
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="panel" role="status">{notice}</p>}
    {!data && !error && <p role="status">Loading orchard options…</p>}
    {data && <OrchardForm key={selected} field={field} options={data} request={request}
      token={token} onExpired={onExpired} saved={item => {
        onSaved(item)
        setNotice(`${item.name} saved.`)
        select(String(item.id))
      }} />}
  </div>
}

function OrchardForm({ field, options, request, token, onExpired, saved }) {
  const [crop, setCrop] = useState(field?.crop ?? Object.keys(options.crops)[0])
  const [age, setAge] = useState(field?.orchard_age ?? '')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(event) {
    event.preventDefault()
    const body = Object.fromEntries(new FormData(event.currentTarget))
    for (const key of ['owner_id', 'area_acres', 'pump_discharge_lps', 'lat', 'lon']) body[key] = Number(body[key])
    setError('')
    setBusy(true)
    try {
      const result = await request(field ? `/fields/${field.id}` : '/fields', {
        token, body, method: field ? 'PUT' : 'POST',
      })
      saved(result)
    } catch (failure) {
      if (failure.status === 401) onExpired()
      else setError(failure.message)
    } finally { setBusy(false) }
  }
  return <section className="panel">
    <div className="section-top"><h2>{field ? 'Edit orchard' : 'New orchard'}</h2><span className="tag">DEMO DATA</span></div>
    <form className="admin-form" onSubmit={submit}>
      <div className="orchard-form-grid">
        <label>Orchard name<input name="name" required maxLength={120} defaultValue={field?.name} /></label>
        <label>Assigned farmer<select name="owner_id" required defaultValue={options.farmers.some(user => user.id === field?.owner_id) ? field.owner_id : ''}>
          <option value="" disabled>Select farmer</option>
          {options.farmers.map(user => <option key={user.id} value={user.id}>{user.email}</option>)}
        </select></label>
        <label>Crop<select name="crop" value={crop} onChange={event => { setCrop(event.target.value); setAge('') }}>
          {Object.keys(options.crops).map(value => <option key={value} value={value}>{label(value)}</option>)}
        </select></label>
        <label>Tree age<select name="orchard_age" required value={age} onChange={event => setAge(event.target.value)}>
          <option value="" disabled>Select age</option>
          {options.crops[crop].map(value => <option key={value} value={value}>{label(value)}</option>)}
        </select></label>
        {[['soil_type', 'Soil type', options.soils], ['irrigation_method', 'Irrigation method', options.methods]]
          .map(([key, title, values]) => <label key={key}>{title}<select name={key} required defaultValue={field?.[key] ?? ''}>
            <option value="" disabled>Select {title.toLowerCase()}</option>
            {values.map(value => <option key={value} value={value}>{label(value)}</option>)}
          </select></label>)}
        <label>Area (acres)<input name="area_acres" type="number" min="0.001" step="any" required defaultValue={field?.area_acres} /></label>
        <label>Pump discharge (L/s)<input name="pump_discharge_lps" type="number" min="0.001" step="any" required defaultValue={field?.pump_discharge_lps} /></label>
        <label>Latitude<input name="lat" type="number" min="-90" max="90" step="any" required defaultValue={field?.lat ?? options.location.lat} /></label>
        <label>Longitude<input name="lon" type="number" min="-180" max="180" step="any" required defaultValue={field?.lon ?? options.location.lon} /></label>
      </div>
      {!options.farmers.length && <p>An administrator needs to create a farmer account before you can assign an orchard.</p>}
      {error && <p className="error" role="alert">{error}</p>}
      <button className="primary form-submit" disabled={busy || !options.farmers.length}>{busy ? 'Saving…' : 'Save orchard'}</button>
    </form>
  </section>
}
