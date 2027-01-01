import { useState } from "react"
import { isDemo } from './demo'
import { usePage } from "./usePage"

type EventRow = {
  id: number
  created_at: string
  actor?: string
  action: string
  channel: string
  filename: string
  outcome: string
  imported: number
  invalid: number
  skipped_duplicates: number
  skipped_unsupported: number
  exported: number
  error: string | null
}

export default function Activity({ refresh, canAudit }: { refresh: number; canAudit: boolean }) {
  const [view, setView] = useState('imports')
  const [revision, setRevision] = useState(0)
  const page = usePage<EventRow>('/api/' + view, refresh + revision)
  const jobs = view === 'jobs'
  return (
    <section className="records activity">
      <div className="records-header">
        <div>
          <h2>{jobs ? 'Automation' : view === 'imports' ? 'Import History' : 'Audit Log'}</h2>
          <p>Newest first · Times shown in your local time zone</p>
        </div>
        {jobs && <button onClick={() => { page.reset(); setRevision(value => value + 1) }}>Refresh jobs</button>}
        <select aria-label="Activity view" value={view} onChange={event => {
          setView(event.target.value)
          page.reset()
        }}>
          <option value="imports">Import History</option>
          {canAudit && <option value="audit">Audit Log</option>}
          {!isDemo && <option value="jobs">Automation</option>}
        </select>
      </div>
      <div className="table-container">
        <table>
          <thead><tr>
            <th>Time</th><th>Action</th>{!isDemo && <th>Actor</th>}<th>File or event</th><th>Outcome</th><th>Details</th>
          </tr></thead>
          <tbody>{page.rows.map(row => (
            <tr key={row.id}>
              <td>{new Date(row.created_at).toLocaleString()}</td>
              <td>{row.action} · {row.channel.toUpperCase()}</td>
              {!isDemo && <td>{row.actor ?? '—'}</td>}
              <td>{row.filename}</td>
              <td><span className={'status ' + (row.error || row.action === 'quality' ? 'invalid' : 'valid')}>
                {row.action === 'quality' ? 'Alert' : row.outcome}
              </span></td>
              <td>{details(row)}</td>
            </tr>
          ))}</tbody>
        </table>
        {page.ready && !page.rows.length && <p className="empty">{jobs ? 'No scheduled jobs recorded. Start the worker to process the inbox.' : 'No activity yet.'}</p>}
      </div>
      {page.pager}
    </section>
  )
}

function details(row: EventRow) {
  if (row.error) return row.error
  if (row.channel === 'rules') return 'Local rules'
  if (row.channel === 'account') return 'Completed'
  switch (row.action) {
    case 'assignment': return 'Task updated'
    case "review": return "Record review"
    case "profile": return "Synthetic profile updated"
    case "registry": return "Registry updated"
    case "report": return "Report saved"
    case "schedule": return "Report schedule updated"
    case 'backup': return 'Backup verified'
    case 'email': return 'Alert sent'
    case 'quality': return `${row.invalid} of ${row.imported} invalid · ${(100 * row.invalid / row.imported).toFixed(1)}%`
    case 'export': return `${row.exported} exported`
    default: return [
      `${row.imported} imported`, `${row.invalid} invalid`, `${row.skipped_duplicates} duplicates`,
      ...(row.skipped_unsupported ? [`${row.skipped_unsupported} unsupported`] : []),
    ].join(' · ')
  }
}
