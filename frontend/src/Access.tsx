import { FlaskConical, ArrowRight } from 'lucide-react'
import { useEffect, useState } from 'react'
import App from './App'
import { request, setToken } from './api'

export type Identity = { username: string; role: 'admin' | 'analyst' | 'viewer' }

export default function Access() {
  const [state, setState] = useState<'checking' | 'login' | 'local' | 'active'>('checking')
  const [named, setNamed] = useState(false)
  const [person, setPerson] = useState<Identity>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    const signOut = () => {
      setPerson(undefined)
      setState('login')
      setError('Your session ended. Sign in again.')
    }
    window.addEventListener('lab-sign-out', signOut)
    async function check() {
      const options = { signal: controller.signal }
      const config = await request('/api/auth/mode', options)
      if (!config.ok) throw new Error()
      const { accounts } = await config.json()
      const response = accounts ? null : await request('/api/session', options)
      if (controller.signal.aborted) return
      setNamed(accounts)
      if (accounts || response?.status === 401) setState('login')
      else if (response?.ok) setState('local')
      else throw new Error()
    }
    check().catch(() => {
      if (!controller.signal.aborted) setError('API unavailable. Refresh to retry.')
    })
    return () => {
      controller.abort()
      window.removeEventListener('lab-sign-out', signOut)
    }
  }, [])

  async function logout() {
    setError('')
    try {
      if (named && !(await request('/api/auth/logout', { method: 'POST' })).ok) throw new Error()
    } catch {
      setError('Signed out locally. Server sign-out could not be confirmed.')
    } finally {
      setToken('')
      setPerson(undefined)
      setState('login')
    }
  }

  if (state === 'active' || state === 'local') {
    return <App identity={person} onLogout={state === 'active' ? logout : undefined} />
  }

  return (
    <main className="dashboard access">
      <section className="records">
        <div className="wordmark"><FlaskConical /> Healthcare Lab</div>
        <h1>Explore the lab dashboard</h1>
        <p>Review synthetic results and trace validation issues without signing in.</p>
        <a className="demo-link" href="?demo=1">Open read-only demo <ArrowRight size={18} /></a>
        {state === 'checking' && !error && <p>Checking access…</p>}
        {state === 'login' && (
          <form onSubmit={async event => {
            event.preventDefault()
            const fields = new FormData(event.currentTarget)
            setBusy(true)
            setError('')
            try {
              const token = String(fields.get('token') ?? '').trim()
              const response = named
                ? await request('/api/auth/login', {
                    method: 'POST', headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(Object.fromEntries(fields)),
                  })
                : await request('/api/session', { headers: { Authorization: 'Bearer ' + token } })
              if (response.status === 429) {
                setError('Too many attempts. Wait a minute before trying again.')
                return
              }
              if (!response.ok) throw new Error()
              if (named) {
                const data = await response.json()
                setToken(data.access_token)
                setPerson({ username: data.username, role: data.role })
              } else setToken(token)
              setState('active')
            } catch {
              setError('Sign-in failed. Check your credentials and connection.')
            } finally {
              setBusy(false)
            }
          }}>
            {named ? <>
              <label>Username<input name="username" required autoComplete="username" /></label>
              <label>Password<input name="password" type="password" required autoComplete="current-password" /></label>
            </> : <label>Workspace access token
              <input name="token" type="password" required autoComplete="off" />
            </label>}
            <button disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
          </form>
        )}
        {error && <p role="alert">{error}</p>}
      </section>
    </main>
  )
}
