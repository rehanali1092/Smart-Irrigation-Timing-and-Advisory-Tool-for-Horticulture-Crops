import { useState } from 'react'
import { useWorkspaceData } from './operations.jsx'
import { Settings, Sidebar } from './workspace-tools.jsx'

export function AdminWorkspace({ request, token, onExpired, account, onPasswordChanged, timestamp }) {
  const [section, setSection] = useState('accounts')
  const [revision, setRevision] = useState(0)
  const { data, error: loadError } = useWorkspaceData('/admin/overview', request, token, revision, onExpired)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [confirmReset, setConfirmReset] = useState(false)

  async function save(path, body, success) {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await request(path, { token, body })
      setNotice(success)
      setRevision(value => value + 1)
      return true
    } catch (failure) {
      if (failure.status === 401) onExpired()
      else setError(failure.message)
      return false
    } finally {
      setBusy(false)
    }
  }

  async function createAccount(event) {
    event.preventDefault()
    const form = event.currentTarget
    const body = Object.fromEntries(new FormData(form))
    if (await save('/admin/users', body, `Account created for ${body.email}.`)) form.reset()
  }

  return <div className="shell workspace workspace-layout">
    <Sidebar label="Administration" screen={section} tabs={[
      ['accounts', 'User accounts'], ['demo', 'Demo data'], ['recovery', 'Password recovery'], ['settings', 'Settings'],
    ]} onSelect={key => { setSection(key); setNotice(''); setError(''); setConfirmReset(false) }} />
    <main className="workspace-body" id="main-content">
    <div className="workspace-heading"><div>
      <p className="eyebrow">Administration</p><h1>System administration</h1><p className="muted">{account.email}</p>
    </div></div>
    {(error || loadError) && <p className="error" role="alert">{error || loadError}</p>}
    {notice && <p className="panel admin-feedback" role="status">{notice}</p>}
    {!data && !loadError && <p role="status">Loading administration data…</p>}
    {data && section === 'accounts' && <div className="admin-grid">
      <section className="panel"><h2>User directory</h2>
        <p className="operations-copy muted">{data.users.length} accounts</p>
        <ul className="user-directory">
          {data.users.map(user => <li key={user.id}>
            <span>{user.email}</span><span className="field-status">{user.role}</span>
          </li>)}
        </ul>
      </section>
      <section className="panel"><h2>Create account</h2>
        <form onSubmit={createAccount} className="admin-form">
          <label>Email<input name="email" type="email" required autoComplete="off" /></label>
          <label>Password<input name="password" type="password" required minLength={8} maxLength={72}
            autoComplete="new-password" /></label>
          <label>Role<select name="role"><option value="farmer">Farmer</option>
            <option value="officer">Officer</option><option value="admin">Admin</option></select></label>
          <button className="primary" disabled={busy}>{busy ? 'Creating…' : 'Create account'}</button>
        </form>
      </section>
    </div>}
    {data && section === 'demo' && <div className="operations">
      <section className="panel">
        <div className="section-top"><h2>Data inventory</h2><span className="tag">{data.data_label}</span></div>
        <p className="operations-copy">No real orchard or sensor data is connected. Advisory history uses simulated observations.</p>
        <dl className="metrics">
          <div className="metric"><dt>Demo orchards</dt><dd>{data.orchard_count}</dd></div>
          <div className="metric"><dt>Simulated readings</dt><dd>{data.reading_count}</dd></div>
          <div className="metric"><dt>Latest demo reading</dt><dd>{data.last_reading_at
            ? timestamp.format(new Date(data.last_reading_at)) : 'No readings'}</dd></div>
        </dl>
      </section>
      <section className="panel"><h2>Restore demo data</h2>
        <p className="operations-copy">This replaces history, scenario changes, and notifications for the four seeded orchards. User accounts and other orchards are kept.</p>
        {confirmReset ? <div className="admin-actions">
          <button className="danger" disabled={busy} onClick={async () => {
            if (await save('/admin/reset-demo', {}, 'Demo data restored.')) setConfirmReset(false)
          }}>{busy ? 'Restoring…' : 'Confirm demo reset'}</button>
          <button disabled={busy} onClick={() => setConfirmReset(false)}>Cancel</button>
        </div> : <button onClick={() => setConfirmReset(true)} disabled={busy}>Reset demo data</button>}
      </section>
    </div>}
    {data && section === 'recovery' && <section className="panel">
      <h2>Password recovery requests</h2>
      <p className="operations-copy">Verify the requester’s identity in person before setting a temporary password. Share it directly and ask them to change it after signing in.</p>
      {data.recovery_requests.length === 0 && <p>No pending requests.</p>}
      {data.recovery_requests.map(entry => <form className="admin-form recovery-form" key={entry.id}
        onSubmit={event => {
          event.preventDefault()
          const password = new FormData(event.currentTarget).get('password')
          save(`/admin/recovery/${entry.id}`, { password }, `Password reset for ${entry.email}.`)
        }}>
        <p><strong>{entry.email}</strong> · {timestamp.format(new Date(entry.requested_at))}</p>
        <label>Temporary password<input type="password" name="password" minLength={8} required autoComplete="new-password" /></label>
        <button disabled={busy}>Set temporary password</button>
      </form>)}
    </section>}
    {section === 'settings' && <Settings account={account} request={request} token={token}
      onExpired={onExpired} onPasswordChanged={onPasswordChanged} />}
  </main></div>
}
