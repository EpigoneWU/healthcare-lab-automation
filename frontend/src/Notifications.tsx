import { useState } from 'react'
import type { Notice, useNotifications } from './useNotifications'
import './Notifications.css'

export function Notifications({ centre }: { centre: ReturnType<typeof useNotifications> }) {
  const { defaults, kinds, labels, max, settings, save, notices, unread, warning, page, reload } = centre
  const [onlyUnread, filter] = useState(false)
  const [message, setMessage] = useState('')
  function mark(items: Notice[], value: boolean) {
    const read = { ...settings.read }
    for (const item of items) {
      if (value) read[item.kind] = item.version
      else delete read[item.kind]
    }
    save({ ...settings, read })
  }
  return <section id="notifications">
    <div className="records-header">
      <h2>Notification centre</h2>
      <button onClick={reload}>Check alerts</button>
    </div>
    <p>Active conditions only · Checked every minute while open · No email sent by this centre</p>
    <details>
      <summary>Alert thresholds</summary>
      <p>Compare the last two successful imports with new records. Review age starts at import and stops when review begins.</p>
      <form key={JSON.stringify(settings.limits)} onChange={() => setMessage('')} onSubmit={e => {
        e.preventDefault()
        const form = new FormData(e.currentTarget)
        const limits = { ...defaults }
        for (const k of kinds) limits[k] = Number(form.get(k))
        save({ ...settings, limits })
        setMessage('Thresholds applied.')
      }}>
        {kinds.map(k => <label key={k}>{labels[k]}
          <input type="number" name={k} min={1} max={max[k]} step={1} required defaultValue={settings.limits[k]} />
        </label>)}
        <button>Apply thresholds</button>
      </form>
      <p role="status">{message}</p>
    </details>
    <small>Thresholds and read status are local to this account and browser.</small>
    {warning && <p role="alert">Browser storage unavailable. Changes will last only for this session.</p>}
    <div className="notice-tools">
      <button aria-pressed={onlyUnread} onClick={() => filter(!onlyUnread)}>{onlyUnread ? 'Show all alerts' : 'Unread only'}</button>
      <button disabled={!unread} onClick={() => mark(notices, true)}>Mark all as read</button>
    </div>
    {!page ? <p>Checking alerts…</p> : !page.data ? <p role="alert">Unable to check alerts. Please retry.</p>
      : !notices.length ? <p>No active alerts.</p> : onlyUnread && !unread ? <p>No unread alerts.</p> : null}
    {notices.map(n => {
      const read = settings.read[n.kind] === n.version
      if (onlyUnread && read) return null
      return <article key={n.kind} className={read ? 'seen' : 'new'}>
        <h3>{n.title}</h3>
        <p>{n.detail}</p>
        <strong>{read ? 'Read' : 'Unread'}</strong> · <a href={'#' + n.target}>Open {n.target}</a>
        <button onClick={() => mark([n], !read)}>{read ? 'Mark unread' : 'Mark read'}</button>
      </article>
    })}
  </section>
}
