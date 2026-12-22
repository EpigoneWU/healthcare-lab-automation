import { useEffect, useState } from 'react'
import App from './App'
import { request, setToken } from './api'

export default function Access() {
  const [state, setState] = useState<'checking' | 'login' | 'demo' | 'active'>('checking')
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    const signOut = () => setState('login')
    window.addEventListener('lab-sign-out', signOut)
    request('/api/session', { signal: controller.signal }).then(response => {
      if (controller.signal.aborted) return
      if (response.status === 401) setState('login')
      else if (response.ok) setState('demo')
      else throw new Error()
    }).catch(() => {
      if (!controller.signal.aborted) setError('API unavailable. Refresh to retry.')
    })
    return () => {
      controller.abort()
      window.removeEventListener('lab-sign-out', signOut)
    }
  }, [])

  if (state === 'active' || state === 'demo') {
    return <App onLogout={state === 'active' ? () => {
      setToken('')
      setState('login')
    } : undefined} />
  }

  return (
    <main className="dashboard access">
      <section className="records">
        <h1>Healthcare Lab</h1>
        {state === 'checking' && !error && <p>Checking access…</p>}
        {state === 'login' && (
          <form onSubmit={async event => {
            event.preventDefault()
            const form = event.currentTarget
            const token = String(new FormData(form).get('token')).trim()
            setError('')
            try {
              const response = await request('/api/session', {
                headers: { Authorization: 'Bearer ' + token },
              })
              if (!response.ok) throw new Error()
              setToken(token)
              setState('active')
            } catch {
              setError('Sign-in failed. Check your access token and connection.')
            }
          }}>
            <label>Access token
              <input name="token" type="password" required autoComplete="off" />
            </label>
            <button>Sign in</button>
          </form>
        )}
        {error && <p role="alert">{error}</p>}
      </section>
    </main>
  )
}
