import { demoResponse, isDemo } from './demo'

let token = ''

export function setToken(value: string) {
  token = value
}

export async function request(path: string, options: RequestInit = {}) {
  if (isDemo) return demoResponse(new URL(path, 'https://demo.invalid'), options.method)
  const url = new URL(path, window.location.origin)
  if (url.origin !== window.location.origin) throw new Error('Unexpected API origin')
  const headers = new Headers(options.headers)
  if (token) headers.set('Authorization', 'Bearer ' + token)
  const response = await fetch(url.href, { ...options, headers, cache: 'no-store', redirect: 'error' })
  if (response.status === 401 && token) {
    setToken('')
    window.dispatchEvent(new Event('lab-sign-out'))
  }
  return response
}
