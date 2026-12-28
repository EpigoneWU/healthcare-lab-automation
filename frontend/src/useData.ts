import { useEffect, useState } from 'react'
import { request } from './api'

export function useData<T>(path: string, refresh: number, enabled = true) {
  const key = JSON.stringify([path, refresh])
  const [response, setResponse] = useState<{ key: string; data?: T; total?: number }>()
  useEffect(() => {
    if (!enabled) return
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      try {
        const res = await request(path, { signal: controller.signal })
        if (!res.ok) throw Error()
        const data = await res.json()
        if (!controller.signal.aborted) setResponse({ key, data, total: Number(res.headers.get('X-Total-Count')) })
      } catch {
        if (!controller.signal.aborted) setResponse({ key })
      }
    }, 150)
    return () => { clearTimeout(timer); controller.abort() }
  }, [key, path, enabled])
  return response?.key === key ? response : undefined
}
