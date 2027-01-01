import { useLayoutEffect, useSyncExternalStore } from 'react'
import {
  Activity, Bell, BookOpen, ChartColumn, ClipboardCheck, FileChartColumn,
  HeartPulse, House, Kanban, Plug, ShieldCheck, Sparkles,
  TableProperties, Users,
} from 'lucide-react'
import type { Identity } from './Access'
import { isDemo } from './demo'

function subscribe(update: () => void) {
  window.addEventListener('hashchange', update)
  return () => window.removeEventListener('hashchange', update)
}
const hash = () => window.location.hash.slice(1)

export function useWorkspace(identity?: Identity) {
  const route = useSyncExternalStore(subscribe, hash)
  const team = !!identity && !isDemo && identity.role !== 'viewer'
  const pages = [
    ['overview', 'Overview', House, true, 'Workspace'],
    ['records', 'Records', TableProperties, true, 'Workspace'],
    ['patients', 'Patients', Users, team, 'Workspace'],
    ['registry', 'Cancer registry', BookOpen, team, 'Workspace'],
    ['tasks', 'Tasks', Kanban, team, 'Quality'],
    ['quality', 'Data quality', ClipboardCheck, !isDemo, 'Quality'],
    ['assistant', 'Assistant', Sparkles, team, 'Quality'],
    ['monitor', 'Monitor', HeartPulse, team, 'Quality'],
    ['notifications', 'Alerts', Bell, team, 'Quality'],
    ['insights', 'Insights', ChartColumn, isDemo || team, 'Analysis'],
    ['reports', 'Reports', FileChartColumn, team, 'Analysis'],
    ['integrations', 'Integrations', Plug, team, 'Analysis'],
    ['activity', 'Activity', Activity, identity?.role !== 'viewer', 'Analysis'],
    ['security', 'Security', ShieldCheck, !!identity, 'Administration'],
    ['accounts', 'Accounts', Users, identity?.role === 'admin', 'Administration'],
  ] as const
  const available = pages.filter(p => p[3])
  const current = available.find(p => p[0] === route) ?? pages[0]
  const title = current[1]
  useLayoutEffect(() => {
    document.title = title + ' · Healthcare Lab'
    window.scrollTo(0, 0)
  }, [route, title])
  return { available, current, team }
}
