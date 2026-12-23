import { request } from './api'
import { useEffect, useState } from 'react'

const size = 25

export function usePage<T>(path: string, refresh: number) {
  const [offset, setOffset] = useState(0)
  const [result, setResult] = useState<{
    key: string
    rows: T[]
    total: number
    error?: string
  }>()
  const url = new URL(path, 'https://local.invalid')
  url.searchParams.set('limit', String(size))
  url.searchParams.set('offset', String(offset))
  const endpoint = url.pathname + url.search
  const key = endpoint + '#' + refresh

  useEffect(() => {
    const controller = new AbortController()
    const timer = window.setTimeout(async () => {
      try {
        const response = await request(endpoint, { signal: controller.signal })
        if (!response.ok) throw new Error()
        const rows: T[] = await response.json()
        const total = Number(response.headers.get('X-Total-Count'))
        if (!controller.signal.aborted) setResult({ key, rows, total })
      } catch {
        if (!controller.signal.aborted) {
          setResult({ key, rows: [], total: 0, error: 'Unable to load data. Try Refresh Data.' })
        }
      }
    }, 180)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [endpoint, key])

  const current = result?.key === key ? result : undefined
  const total = current?.total ?? 0
  const rows = current?.rows ?? []
  const pager = (
    <div className="pager">
      <span aria-live="polite">
        {!current ? 'Loading…' : current.error || (total
          ? `${offset + 1}–${offset + rows.length} of ${total}`
          : '0 results')}
      </span>
      <button disabled={!offset} onClick={() => setOffset(offset - size)}>Previous</button>
      <button disabled={offset + size >= total} onClick={() => setOffset(offset + size)}>Next</button>
    </div>
  )
  return { rows, pager, reset: () => setOffset(0), ready: !!current && !current.error }
}
