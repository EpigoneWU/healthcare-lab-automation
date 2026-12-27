import { useState } from 'react'
import { request, setToken } from './api'

export default function Password() {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  return <details className="records accounts">
    <summary>Change my password</summary>
    <p>Use a new 15–128 character passphrase. This signs you out of all sessions and retires recovery codes. Generate a new set after signing in.</p>
    <form onSubmit={async event => {
      event.preventDefault()
      const data = new FormData(event.currentTarget)
      setBusy(true)
      try {
        const result = await request('/api/auth/password', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(Object.fromEntries(data)),
        })
        if (!result.ok) throw new Error()
        setToken('')
        window.dispatchEvent(new Event('lab-sign-out'))
      } catch {
        setError('Password change failed. Check your current password and choose a different new one.')
      } finally {
        setBusy(false)
      }
    }}>
      <input type="password" name="current_password" aria-label="Current password" placeholder="Current password"
        required autoComplete="current-password" />
      <input type="password" name="new_password" aria-label="New passphrase" placeholder="New passphrase"
        minLength={15} maxLength={128} required autoComplete="new-password" />
      <button disabled={busy}>Change password</button>
    </form>
    {error && <p role="alert">{error}</p>}
  </details>
}
