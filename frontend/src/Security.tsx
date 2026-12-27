import { useState } from 'react'
import { request, setToken } from './api'
import { useData } from './useData'

type Device = { id: number; current: boolean; device: string; started: number; expires: number }
type Protection = { enabled: boolean; remaining: number; sessions: Device[] }
type Setup = { secret: string; codes: string[]; ticket: string }
type Audit = {
  total: number; failed: number; denied: number; locked: number; enrolled: number
  rows: { id: number; time: string; actor: string; action: string; target: string; outcome: string }[]
}

function signOut(message: string, codes: string[] = []) {
  setToken('')
  window.dispatchEvent(new CustomEvent('lab-sign-out', { detail: { message, codes } }))
}

function Events({ revision }: { revision: number }) {
  const [actor, setActor] = useState('')
  const [action, setAction] = useState('')
  const [offset, move] = useState(0)
  const [error, setError] = useState(false)
  const url = '/api/auth/events?' + new URLSearchParams({ actor, action, offset: String(offset) })
  const response = useData<Audit>(url, revision)
  const audit = response?.data
  async function download() {
    setError(false)
    try {
      const res = await request(url + '&download=true')
      if (!res.ok) throw Error()
      const a = document.createElement('a')
      a.href = URL.createObjectURL(await res.blob())
      a.download = 'audit.csv'
      a.click()
      setTimeout(() => URL.revokeObjectURL(a.href), 5000)
    } catch { setError(true) }
  }
  return <>
    <h3>Security events</h3>
    <p>Workspace totals · Filters apply to the audit table and CSV.</p>
    {audit && <div className="quality-grid">
      <div>Failed logins · all time<strong>{audit.failed}</strong></div>
      <div>Denied actions · all time<strong>{audit.denied}</strong></div>
      <div>Locked now<strong>{audit.locked}</strong></div>
      <div>MFA enabled<strong>{audit.enrolled}</strong></div>
    </div>}
    <div className="profile">
      <input placeholder="Actor contains" aria-label="Audit actor" value={actor} onChange={e => { setActor(e.target.value); move(0) }} />
      <input placeholder="Exact action, e.g. login" aria-label="Audit action" value={action} onChange={e => { setAction(e.target.value); move(0) }} />
      <button disabled={!audit} onClick={download}>Export audit CSV</button>
    </div>
    {error && <p role="alert">Export failed.</p>}
    {audit ? <>
      <div className="table-container"><table><thead><tr>
        <th>Time</th><th>Actor</th><th>Action</th><th>Target</th><th>Outcome</th>
      </tr></thead><tbody>{audit.rows.map(r => <tr key={r.id}>
        <td>{new Date(r.time).toLocaleString()}</td><td>{r.actor}</td><td>{r.action}</td><td>{r.target}</td><td>{r.outcome}</td>
      </tr>)}</tbody></table></div>
      <div className="pager"><button disabled={!offset} onClick={() => move(offset - 20)}>Previous</button>
        {audit.total} events<button disabled={offset + 20 >= audit.total} onClick={() => move(offset + 20)}>Next</button></div>
    </> : <p>{response ? 'Unable to load events.' : 'Loading events…'}</p>}
  </>
}

export default function Security({ admin }: { admin: boolean }) {
  const [revision, update] = useState(0)
  const refresh = () => update(n => n + 1)
  const [pending, setup] = useState<Setup>()
  const [operation, choose] = useState('')
  const [busy, wait] = useState(false)
  const [error, message] = useState('')
  const response = useData<Protection>('/api/auth/security', revision)
  const info = response?.data
  function clear() { setup(undefined); choose(''); message('') }
  async function revoke(id: number) {
    wait(true)
    try {
      const res = await request('/api/auth/sessions/' + id, { method: 'DELETE' })
      if (!res.ok) throw Error()
      if ((await res.json()).signed_out) signOut('Session ended.')
      else refresh()
    } catch { message('Unable to revoke session. Refresh security.') }
    finally { wait(false) }
  }
  async function submit(form: HTMLFormElement) {
    wait(true)
    message('')
    const fields = Object.fromEntries(new FormData(form))
    try {
      const res = await request('/api/auth/mfa/' + operation, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...fields, ticket: pending?.ticket }),
      })
      const result = await res.json()
      if (!res.ok) return message(typeof result.detail === 'string' ? result.detail : 'Check your password and code.')
      form.reset()
      if (operation === 'setup') { setup(result); choose('confirm') }
      else signOut(operation === 'confirm' ? 'MFA enabled. Use the next authenticator code to sign in.' :
        'Security updated. Sign in again.', result.codes)
    } catch { message('Unable to confirm changes. Refresh security.') }
    finally { wait(false) }
  }
  return <section id="security" className="records accounts">
    <div className="trend-header"><h2>Account security</h2>
      <button disabled={busy} onClick={() => { clear(); refresh() }}>Refresh security</button></div>
    {info ? <>
      <h3>Optional MFA · {info.enabled ? 'Enabled' : 'Off'}</h3>
      <p>{info.remaining} recovery codes remaining. Enabling or disabling MFA and replacing codes signs you out everywhere.</p>
      {!operation ? <div className="profile">
        <button onClick={() => choose(info.enabled ? 'disable' : 'setup')}>{info.enabled ? 'Disable MFA' : 'Set up MFA'}</button>
        <button onClick={() => choose('codes')}>Replace recovery codes</button>
      </div> : <>
        {pending && <div className="secrets">
          <b>Enter this setup key in your authenticator app</b>
          <p>Time-based · 6 digits · 30 seconds · Confirm within 10 minutes.</p>
          <code>{pending.secret}</code>
          <p>Save these single-use recovery codes privately before confirming. They will only appear here.</p>
          <pre>{pending.codes.join('\n')}</pre>
        </div>}
        <p>{operation === 'disable' ? 'Disabling MFA also retires all recovery codes.' :
          operation === 'codes' ? 'This replaces any previous codes.' : 'MFA stays off until you confirm a valid code.'}</p>
        <form key={operation} onSubmit={e => { e.preventDefault(); void submit(e.currentTarget) }}>
          <input type="password" name="password" required minLength={15} maxLength={128} autoComplete="current-password"
            aria-label="Security password" placeholder="Current password" />
          {(pending || info.enabled) && <input name="code" type="password" autoComplete="one-time-code" required
            aria-label="Verification code" placeholder={pending ? 'Authenticator code' : 'Fresh MFA or recovery code'} />}
          {pending && <label><input required type="checkbox" /> I saved the recovery codes</label>}
          <button disabled={busy}>{({ setup: 'Get setup key', confirm: 'Confirm MFA', disable: 'Confirm disable', codes: 'Generate new codes' } as Record<string, string>)[operation]}</button>
          <button type="button" disabled={busy} onClick={clear}>Cancel</button>
        </form>
      </>}
      {error && <p role="alert">{error}</p>}
      <h3>My active sessions</h3>
      {info.sessions.map(d => <div className="account-row" key={d.id}>
        <strong>{d.device} {d.current && '· This session'}</strong>
        <small>{new Date(d.started * 1000).toLocaleString()} – {new Date(d.expires * 1000).toLocaleTimeString()}</small>
        <button disabled={busy} onClick={() => void revoke(d.id)}>Revoke session</button>
      </div>)}
    </> : <p>{response ? 'Unable to load account security.' : 'Loading security…'}</p>}
    {admin && <Events revision={revision} />}
  </section>
}
