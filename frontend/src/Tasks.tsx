import { useState } from 'react'
import { request } from './api'
import { useData } from './useData'
import './Tasks.css'

type Card = {
  id: number; source: string; stage: string; owner: string | null; version: number
  priority: string; due: string | null; overdue: boolean
}
type Board = { rows: Card[]; users: string[]; completed: number; average_hours: number | null }
type Props = {
  admin: boolean; username: string; refresh: number; reload: () => void
  open: (id: number, done: boolean) => void
}
const lanes = [
  ['To do', ['Pending']],
  ['In progress', ['Under review', 'Corrected']],
  ['Awaiting approval', ['Revalidated']],
  ['Done', ['Approved']],
] as const

function Task({ row, users, options }: { row: Card; users: string[]; options: Props }) {
  const { admin, username, reload, open } = options
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const done = row.stage === 'Approved'
  const unavailable = admin && row.owner && !users.includes(row.owner)
  async function save(data: FormData) {
    setBusy(true)
    setError('')
    try {
      const res = await request('/api/tasks/' + row.id, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ version: row.version, owner: admin ? data.get('owner') || null : username,
          priority: data.get('priority'), due: data.get('due') || null }),
      })
      if (!res.ok) {
        setError(res.status === 409 ? 'Task changed. Refresh before editing.' : 'Unable to save. Check the assignee and date.')
        return
      }
      reload()
    } catch { setError('Connection failed. Refresh to check the assignment.') }
    finally { setBusy(false) }
  }
  return <article className={row.overdue ? 'late' : ''}>
    <strong>#{row.id} · {row.source}</strong>
    <p>{row.priority} · {row.owner ?? 'Unassigned'}{unavailable ? ' (unavailable)' : ''}</p>
    <p>{row.overdue ? 'Overdue · ' : ''}{row.due || 'No deadline'}</p>
    <a href="#quality" onClick={() => open(row.id, done)}>{done ? 'View history' : 'Open review'}</a>
    {!done && (admin || !row.owner || row.owner === username) && <details>
      <summary>{admin ? 'Assign or edit' : row.owner ? 'Edit plan' : 'Claim task'}</summary>
      <form onSubmit={e => { e.preventDefault(); void save(new FormData(e.currentTarget)) }}>
        {admin && <label>Assignee<select name="owner" defaultValue={row.owner ?? ''}>
          <option value="">Unassigned</option>
          {unavailable && <option value={row.owner ?? ''}>Unavailable</option>}
          {users.map(user => <option key={user}>{user}</option>)}
        </select></label>}
        <label>Priority<select name="priority" defaultValue={row.priority}>
          <option>High</option><option>Normal</option><option>Low</option>
        </select></label>
        <label>Due date (UTC)<input type="date" name="due" defaultValue={row.due ?? ''} /></label>
        <button disabled={busy}>{admin || row.owner ? 'Save task' : 'Assign to me'}</button>
        {error && <p role="alert">{error}</p>}
      </form>
    </details>}
  </article>
}

export default function Tasks(options: Props) {
  const [mine, setMine] = useState(false)
  const page = useData<Board>('/api/tasks?mine=' + mine, options.refresh)
  const board = page?.data
  return <section id="tasks">
    <div className="records-header">
      <h2>Review tasks</h2>
      <select aria-label="Task scope" value={String(mine)} onChange={e => setMine(e.target.value === 'true')}>
        <option value="false">Team board</option><option value="true">My tasks</option>
      </select>
    </div>
    <p>Review actions move cards. Deadlines use UTC. Overdue and high priority tasks appear first.</p>
    {!board ? <p>{page ? 'Unable to load tasks.' : 'Loading tasks…'}</p> : <>
      <div className="quality-grid">
        <div>Open tasks<strong>{board.rows.length - board.completed}</strong></div>
        <div>Overdue<strong>{board.rows.filter(r => r.overdue).length}</strong></div>
        <div>Completed<strong>{board.completed} / {board.rows.length}</strong>
          {board.rows.length > 0 && <progress aria-label="Review completion" value={board.completed} max={board.rows.length} />}</div>
        <div>Mean review time<strong>{board.average_hours === null ? '—' : board.average_hours + ' h'}</strong>Start to approval</div>
      </div>
      <div className="task-board">{lanes.map(([name, stages]) => {
        const cards = board.rows.filter(row => stages.some(s => s === row.stage))
        return <div key={name}><h3>{name} · {cards.length}</h3>
          {cards.map(row => <Task key={row.id} row={row} users={board.users} options={options} />)}
          {!cards.length && <small>No tasks</small>}
        </div>
      })}</div>
    </>}
  </section>
}
