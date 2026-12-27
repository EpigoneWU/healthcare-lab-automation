import { useEffect, useState } from 'react'
import type { Identity } from './Access'
import { request } from './api'

type User = Identity & { id: number; active: boolean; locked: boolean; mfa: boolean }

function roles() {
  return <><option value="viewer">Viewer</option><option value="analyst">Analyst</option><option value="admin">Admin</option></>
}

export default function Accounts({ username }: { username: string }) {
  const [users, setUsers] = useState<User[]>([])
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    request('/api/users', { signal: controller.signal }).then(async response => {
      if (!response.ok) throw new Error()
      const rows = await response.json()
      if (!controller.signal.aborted) setUsers(rows)
    }).catch(() => {
      if (!controller.signal.aborted) setMessage('Unable to load accounts.')
    })
    return () => controller.abort()
  }, [revision])

  async function save(form: HTMLFormElement, user?: User) {
    const values = new FormData(form)
    if (!values.get('password')) values.delete('password')
    const payload = {
      ...Object.fromEntries(values),
      ...(user ? { active: values.has('active'), imports: values.has('imports'), unlock: values.has('unlock') } : {}),
    }
    setBusy(true)
    try {
      const response = await request(user ? '/api/users/' + user.id : '/api/users', {
        method: user ? 'PATCH' : 'POST',
        body: JSON.stringify(payload), headers: { 'Content-Type': 'application/json' },
      })
      if (response.status === 409) return setMessage('Username unavailable or account protected.')
      if (!response.ok) throw new Error()
      form.reset()
      setRevision(n => n + 1)
      setMessage(user ? 'Changes saved. Previous sessions revoked.' : 'Account created.')
    } catch {
      setMessage('Unable to save. Check your entries and connection.')
    } finally {
      setBusy(false)
    }
  }

  return <section className="records accounts" id="accounts">
    <h2>Manage accounts</h2>
    <p>Use 3–48 characters for usernames and 15–128 for passwords. Saving changes signs the user out everywhere.</p>
    <form onSubmit={event => { event.preventDefault(); void save(event.currentTarget) }}>
      <input aria-label="New username" placeholder="Username" name="username" required
        pattern="[A-Za-z0-9][A-Za-z0-9_.\-]{2,47}" autoComplete="off" />
      <input aria-label="New password" name="password" placeholder="Password" type="password"
        minLength={15} maxLength={128} autoComplete="new-password" required />
      <select aria-label="New role" name="role">{roles()}</select>
      <button disabled={busy}>Create account</button>
    </form>
    <p role="status">{message}</p>
    {users.map(user => <div className="account-row" key={user.id + '-' + revision}>
      <strong>{user.username} · MFA {user.mfa ? 'on' : 'off'}{user.locked ? ' · Locked' : ''}</strong>
      {user.username === username ? <span>Admin · You</span> : (
        <form onSubmit={event => { event.preventDefault(); void save(event.currentTarget, user) }}>
          <select aria-label={'Role for ' + user.username} name="role" defaultValue={user.role}>{roles()}</select>
          <label><input type="checkbox" name="active" defaultChecked={user.active} /> Active</label>
          <label><input type="checkbox" name="imports" defaultChecked={user.imports} /> Allow analyst imports</label>
          {user.locked && <label><input type="checkbox" name="unlock" /> Unlock</label>}
          <input type="password" name="password" autoComplete="new-password" minLength={15} maxLength={128}
            aria-label={'Reset password for ' + user.username} placeholder="Optional new password" />
          <button disabled={busy}>Save changes</button>
        </form>
      )}
    </div>)}
  </section>
}
