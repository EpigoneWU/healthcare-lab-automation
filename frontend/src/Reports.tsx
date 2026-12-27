import { useState } from 'react'
import { request } from './api'
import { useData } from './useData'

type RecordRow = {
  id: number; period: string; start: string; end: string; created: string
  actor: string; cases: number; records: number
}
type Schedule = { next_run: string | null; version: number }
type History = { rows: RecordRow[]; schedules: Record<string, Schedule>; today: string }
const periods = ['Monthly', 'Quarterly', 'Annual']
const size = 10

export default function Reports({ refresh, admin }: { refresh: number; admin: boolean }) {
  const [revision, update] = useState(0)
  const [offset, move] = useState(0)
  const [period, choose] = useState('Monthly')
  const [start, setStart] = useState<string>()
  const [end, setEnd] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, message] = useState('')
  const response = useData<History>('/api/reports?limit=' + size + '&offset=' + offset, refresh + revision)
  const history = response?.data
  const total = response?.total ?? 0

  async function change(path: string, fields: object) {
    setBusy(true)
    message('')
    try {
      const res = await request('/api/reports' + path, {
        method: path ? 'PUT' : 'POST', body: JSON.stringify(fields),
        headers: { 'Content-Type': 'application/json' },
      })
      const result = await res.json()
      if (!res.ok) {
        message(typeof result.detail === 'string' ? result.detail : 'Check the report settings.')
        return
      }
      if (!path) move(0)
      message(path ? 'Schedule updated.' : 'Report #' + result.id + ' is ready.')
      update(v => v + 1)
    } catch { message('Unable to confirm save. Refresh before retrying.') }
    finally { setBusy(false) }
  }

  async function download(row: RecordRow, kind: string) {
    setBusy(true)
    message('')
    try {
      const res = await request('/api/reports/' + row.id + '/' + kind)
      if (!res.ok) throw Error()
      const link = document.createElement('a')
      link.href = URL.createObjectURL(await res.blob())
      link.download = 'lab-' + row.start + '-' + row.end + '-' + row.id + '.' + kind
      link.click()
      setTimeout(() => URL.revokeObjectURL(link.href), 5000)
    } catch { message('Download failed. Try again.') }
    finally { setBusy(false) }
  }

  return <section id="reports">
    <h2>Reporting centre</h2>
    <p>Save a summary of lab imports and registry diagnoses. Dates are inclusive and use UTC.</p>
    <form className="profile" onSubmit={e => {
      e.preventDefault()
      void change('', { period, start: start ?? history?.today, end: period === 'Custom' ? end : null })
    }}>
      <label>Report period<select aria-label="Report period" value={period} onChange={e => choose(e.target.value)}>
        {[...periods, 'Custom'].map(p => <option key={p}>{p}</option>)}
      </select></label>
      <label>{period === 'Custom' ? 'Start date' : 'Date within period'}
        <input required type="date" min="1900-01-01" max={history?.today}
          value={start ?? history?.today ?? ''} onChange={e => setStart(e.target.value)} />
      </label>
      {period === 'Custom' && <label>End date<input required type="date" min={start ?? history?.today}
        max={history?.today} value={end} onChange={e => setEnd(e.target.value)} /></label>}
      <button disabled={!history || busy}>Generate report</button>
    </form>
    <small>Current periods end today. Saved reports keep the figures available at generation time.</small>
    <p role="status">{notice}</p>
    {!history ? <p>{response ? 'Unable to load reports. Refresh data.' : 'Loading reports…'}</p> : <>
      {admin && <details><summary>Automatic reports</summary>
        <p>The worker must be running. It saves the previous full period on or after the next run date. No email is sent.</p>
        <div className="quality-grid">{periods.map(p => {
          const schedule = history.schedules[p]
          return <div key={p}><b>{p}</b>
            <p>{schedule?.next_run ? 'Next run · ' + schedule.next_run : 'Disabled'}</p>
            <button disabled={busy} onClick={() => void change('/schedules/' + p, {
              enabled: !schedule?.next_run, version: schedule?.version ?? 0,
            })}>{schedule?.next_run ? 'Disable' : 'Enable'} {p.toLowerCase()}</button>
          </div>
        })}</div>
      </details>}
      <div className="trend-header"><h3>Report history</h3>
        <button disabled={busy} onClick={() => update(v => v + 1)}>Refresh history</button>
      </div>
      {!history.rows.length && <p>No reports yet. Select a period to create one.</p>}
      {history.rows.map(row => <article key={row.id}>
        <div><b>#{row.id} · {row.period} · {row.start} – {row.end}</b>
          <p>{row.records} lab records · {row.cases} registry cases</p>
          <small>{row.actor} · {new Date(row.created).toLocaleString()}</small>
        </div>
        <div><button disabled={busy} onClick={() => void download(row, 'xlsx')}>Excel</button>
          <button disabled={busy} onClick={() => void download(row, 'pdf')}>PDF</button></div>
      </article>)}
      <div className="pager">
        <button disabled={!offset || busy} onClick={() => move(offset - size)}>Previous</button>
        {total} reports
        <button disabled={offset + size >= total || busy} onClick={() => move(offset + size)}>Next</button>
      </div>
    </>}
  </section>
}
