import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Activity, Bell, BookOpen, FlaskConical, LogOut, Menu, Moon, Search, Sun, X } from 'lucide-react'
import type { Identity } from './Access'
import type { useWorkspace } from './useWorkspace'
import { isDemo } from './demo'

function preference(key: string) {
  try { return localStorage.getItem(key) === 'true' } catch { return false }
}
function remember(key: string, value: boolean) {
  try { localStorage.setItem(key, String(value)) } catch { /* Session only */ }
}

type Props = {
  workspace: ReturnType<typeof useWorkspace>
  identity?: Identity
  unread?: number
  logout?: () => void
  find: (value: string) => void
  refresh: () => void
  loading: boolean
}

export function Navigation({ workspace, identity, unread, logout, find, refresh, loading }: Props) {
  const { available, current, team } = workspace
  const [compact, setCompact] = useState(() => preference('lab.compact'))
  const [dark, setDark] = useState(() => preference('lab.dark'))
  const [mobile, setMobile] = useState(false)
  const sidebar = useRef<HTMLElement>(null)
  const toggle = useRef<HTMLButtonElement>(null)
  useLayoutEffect(() => {
    const root = document.documentElement
    root.classList.toggle('lab-dark', dark)
    root.classList.toggle('lab-compact', compact)
    return () => root.classList.remove('lab-dark', 'lab-compact')
  }, [dark, compact])
  useEffect(() => {
    if (mobile) sidebar.current?.querySelector<HTMLAnchorElement>('a[aria-current]')?.focus()
    function close() { setMobile(false) }
    function escape(e: KeyboardEvent) {
      if (e.key === 'Escape' && mobile) { close(); toggle.current?.focus() }
    }
    window.addEventListener('hashchange', close)
    window.addEventListener('keydown', escape)
    window.addEventListener('resize', close)
    return () => {
      window.removeEventListener('hashchange', close)
      window.removeEventListener('keydown', escape)
      window.removeEventListener('resize', close)
    }
  }, [mobile])
  return <>
    <header className="topbar">
      <button ref={toggle} aria-label="Toggle navigation" aria-controls="sidebar" onClick={() => {
        if (matchMedia('(max-width: 900px)').matches) setMobile(!mobile)
        else { remember('lab.compact', !compact); setCompact(!compact) }
      }}>{mobile ? <X /> : <Menu />}</button>
      <strong>{current[1]}</strong>
      <form role="search" onSubmit={e => {
        e.preventDefault()
        find(String(new FormData(e.currentTarget).get('term')).trim())
        location.hash = 'records'
        window.scrollTo(0, 0)
      }}>
        <input type="search" name="term" autoComplete="off" spellCheck={false}
          aria-label="Find laboratory records" placeholder="Patient, source or test" />
        <button aria-label="Submit search"><Search /></button>
      </form>
      {team && <a href="#notifications" aria-label="Notifications"><Bell />{unread !== undefined && <b>{unread}</b>}</a>}
      <button aria-label="Dark mode" aria-pressed={dark} onClick={() => {
        remember('lab.dark', !dark); setDark(!dark)
      }}>{dark ? <Sun /> : <Moon />}</button>
      {identity && <span>{identity.username} · {identity.role}</span>}
      {logout && <button aria-label="Sign out" title="Sign out" onClick={() => {
        history.replaceState(null, '', location.pathname + location.search)
        logout()
      }}><LogOut /></button>}
    </header>
    {mobile && <button className="nav-shade" aria-label="Close navigation" onClick={() => setMobile(false)} />}
    <nav ref={sidebar} id="sidebar" className={mobile ? 'sidebar opened' : 'sidebar'} aria-label="Dashboard navigation">
      {mobile && <button onClick={() => { setMobile(false); toggle.current?.focus() }}><X /> Close menu</button>}
      <a href="#overview" className="lab-logo" aria-label="Healthcare Lab" onClick={() => setMobile(false)}>
        <FlaskConical /><span>Healthcare Lab</span>
      </a>
      {available.map(([id, label, Icon, , group], i) => <div key={id}>
        {available[i - 1]?.[4] !== group && <small>{group}</small>}
        <a href={'#' + id} aria-label={label} title={label} aria-current={current[0] === id ? 'page' : undefined}
          onClick={() => setMobile(false)}><Icon /><span>{label}</span></a>
      </div>)}
      <footer>
        {!isDemo && <button disabled={loading} aria-label="Refresh workspace" onClick={refresh}><Activity /><span>Refresh workspace</span></button>}
        {(!isDemo || location.protocol !== 'file:') && <a href={isDemo ? './' : '?demo=1'} aria-label={isDemo ? 'Exit demo' : 'View demo'}>
          <BookOpen /><span>{isDemo ? 'Exit demo' : 'View demo'}</span>
        </a>}
      </footer>
    </nav>
  </>
}
