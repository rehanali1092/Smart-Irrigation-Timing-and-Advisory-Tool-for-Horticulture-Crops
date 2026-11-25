import { useState } from 'react'
import { Icon } from './app-shell.jsx'
import { useWorkspaceData } from './operations.jsx'

const number = new Intl.NumberFormat('en', { maximumFractionDigits: 1 })
const forecastDate = new Intl.DateTimeFormat('en', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' })
const fetchedTime = new Intl.DateTimeFormat('en', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Karachi',
})
const conditionStats = [
  ['temperature_2m', 'Air temperature', '°C'],
  ['relative_humidity_2m', 'Relative humidity', '%'],
  ['wind_speed_10m', 'Wind speed', 'km/h'],
  ['precipitation', 'Precipitation', 'mm'],
]

function format(value, unit = '') {
  return Number.isFinite(value) ? `${number.format(value)}${unit ? ` ${unit}` : ''}` : 'Unavailable'
}

function WeatherReport({ fieldId, source, request, token, onExpired, revision, cadence }) {
  const [refresh, setRefresh] = useState(0)
  const [preview, setPreview] = useState(0)
  const live = source === 'live'
  const { data, error, pending } = useWorkspaceData(
    `/fields/${fieldId}/weather?source=${source}`, request, token, `${revision}-${refresh}`, onExpired,
    live ? 60 : cadence,
  )
  const current = data?.payload?.current
  const forecast = data?.forecast ?? []
  const scenario = data?.forecast_kind === 'scenario'
  const combined = useWorkspaceData(
    live && preview ? `/fields/${fieldId}/advisory?weather_source=live` : null,
    request, token, preview, onExpired,
  )
  return <>
    <section className="panel weather-conditions" aria-labelledby="weather-conditions">
      <div className="section-top">
        <div><h2 id="weather-conditions">{live ? 'Current conditions' : 'Sample conditions'}</h2>
          <p className="muted">{live ? 'Open-Meteo' : 'Offline weather fixture'}</p></div>
        <button type="button" className="icon-button" disabled={pending}
          onClick={() => setRefresh(value => value + 1)}><Icon name="refresh" />{pending ? 'Checking…' : 'Refresh weather'}</button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {data?.warning && <p className="weather-warning" role="status">{data.warning}</p>}
      {!data && !error && <p className="operations-copy" role="status">Loading weather…</p>}
      {!live && <span className="tag weather-tag">DEMO DATA</span>}
      {live && data?.fetched_at && <p className="operations-copy muted">
        Retrieved {fetchedTime.format(new Date(data.fetched_at))} (PKT)
      </p>}
      {current && <>
        {live && current.time && <p className="operations-copy muted">
          Conditions for <time dateTime={current.time}>{current.time.replace('T', ' ')}</time>
          {data.payload.timezone ? ` (${data.payload.timezone})` : ''}
        </p>}
        <dl className="weather-stats">{conditionStats.map(([key, label, unit]) =>
          <div key={key}><dt>{label}</dt><dd>{format(current[key], unit)}</dd></div>)}</dl>
      </>}
      {data && !current && !data.warning && <p className="operations-copy">Current conditions are unavailable.</p>}
    </section>
    {forecast.length > 0 && <section className="panel weather-forecast">
      <div className="section-top">
        <h2>{scenario ? 'Scenario forecast' : 'Daily forecast'}</h2>
        {!live && <span className="tag">DEMO DATA</span>}
      </div>
      <p className="operations-copy muted">{live
        ? 'The main advisory uses simulated weather. Use the preview below to compare the decision with a live forecast.'
        : 'This is the forecast used by the orchard advisory.'}</p>
      <div className="weather-days">
        {forecast.map((day, index) => {
          const date = data.payload.daily?.time?.[index]
          const heading = live && date ? forecastDate.format(new Date(`${date}T00:00:00Z`)) : `Day ${index + 1}`
          const rain = live
            ? (data.payload.daily.rain_sum[index] + data.payload.daily.showers_sum[index])
            : day.effective_rain_mm
          return <div className="weather-day" key={index}>
            <h3>{heading}</h3>
            <dl>
              <div><dt>High</dt><dd>{format(day.tmax_c, '°C')}</dd></div>
              <div><dt>{live ? 'Rain' : 'Effective rain'}</dt><dd>{format(rain, 'mm')}</dd></div>
              <div><dt><abbr title="Reference evapotranspiration">ET₀</abbr></dt><dd>{format(day.et0_mm, 'mm')}</dd></div>
            </dl>
          </div>
        })}
      </div>
    </section>}
    {live && <section className="panel operations">
      <div className="section-top"><h2>Advisory preview</h2><span className="tag">DEMO DATA + LIVE WEATHER</span></div>
      <p>Combine this orchard’s simulated soil readings and irrigation history with the live forecast. The preview leaves the current demo advisory and rain-delay history unchanged.</p>
      <button type="button" className="primary form-submit" disabled={combined.pending || !forecast.length || data?.stale}
        onClick={() => setPreview(value => value + 1)}>{combined.pending ? 'Calculating…' : 'Preview with live weather'}</button>
      {combined.error && <p className="error" role="alert">{combined.error}</p>}
      {combined.data && <div role="status">
        {combined.data.forecast_fresh ? <><h3>{combined.data.decision}</h3><p>{combined.data.reason_en}</p>
          {combined.data.litres_per_acre != null && <p>{format(combined.data.litres_per_acre, 'L per acre')}</p>}</>
          : <p>Live forecast is unavailable or stale. The preview requires a fresh forecast.</p>}
      </div>}
    </section>}
  </>
}

export function WeatherView({ field, request, token, onExpired, revision, cadence }) {
  const [source, setSource] = useState('demo')
  return <div className="operations">
    <div className="weather-source">
      <label htmlFor="weather-source">Weather source</label>
      <select id="weather-source" value={source} onChange={event => setSource(event.target.value)}>
        <option value="demo">Demo forecast</option>
        <option value="live">Live weather (Open-Meteo)</option>
      </select>
    </div>
    <WeatherReport key={source} fieldId={field.id} source={source} request={request} token={token}
      onExpired={onExpired} revision={source === 'demo' ? revision : 0} cadence={cadence} />
  </div>
}
