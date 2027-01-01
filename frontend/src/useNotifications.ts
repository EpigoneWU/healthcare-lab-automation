import { useEffect, useState } from 'react'
import { useData } from './useData'


const defaults = { rate: 10, rise: 5, days: 7, pairs: 1 }
type Limits = typeof defaults
type Kind = keyof Limits | 'tasks'
const labels = { rate: 'Invalid records in latest import (%)', rise: 'Increase (percentage points)', days: 'Review age (days)', pairs: 'Open pairs' }
const max = { rate: 100, rise: 100, days: 365, pairs: 1000000 }
const kinds = Object.keys(defaults) as (keyof Limits)[]
export type Notice = { kind: Kind; version: string; title: string; detail: string; target: string }
type Settings = { limits: Limits; read: Partial<Record<Kind, string>> }

function load(key: string): Settings {
  try {
    const saved = JSON.parse(localStorage.getItem(key) ?? 'null')
    if (saved?.read && kinds.every(k => Number.isInteger(saved.limits[k]) &&
      saved.limits[k] >= 1 && saved.limits[k] <= max[k])) return saved
  } catch { /* Keep controls usable without browser storage. */ }
  return { limits: defaults, read: {} }
}

export function useNotifications(username: string | undefined, refresh: number) {
  const key = 'lab.notifications.v1.' + username
  const [settings, setSettings] = useState(() => load(key))
  const [warning, warn] = useState(false)
  const [tick, setTick] = useState(0)
  useEffect(() => {
    if (!username) return
    const timer = setInterval(() => setTick(t => t + 1), 60000)
    return () => clearInterval(timer)
  }, [username])
  const params = kinds.map(k => k + '=' + settings.limits[k]).join('&')
  const page = useData<Notice[]>('/api/notifications?' + params, refresh + tick, !!username)
  const notices = page?.data ?? []
  const unread = notices.filter(n => settings.read[n.kind] !== n.version).length
  function save(next: Settings) {
    setSettings(next)
    try { localStorage.setItem(key, JSON.stringify(next)); warn(false) }
    catch { warn(true) }
  }
  return { settings, save, kinds, defaults, max, labels, notices, unread, warning, page, reload: () => setTick(t => t + 1) }
}
