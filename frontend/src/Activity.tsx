import { useState } from "react"
import { usePage } from "./usePage"

type EventRow = {
  id: number
  created_at: string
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

export default function Activity({ refresh }: { refresh: number }) {
  const [view, setView] = useState('imports')
  const page = usePage<EventRow>('/api/' + view, refresh)
  return (
    <section className="records activity">
      <div className="records-header">
        <div>
          <h2>{view === 'imports' ? 'Import History' : 'Audit Log'}</h2>
          <p>Newest first · Times shown in your local time zone</p>
        </div>
        <select aria-label="Activity view" value={view} onChange={event => {
          setView(event.target.value)
          page.reset()
        }}>
          <option value="imports">Import History</option>
          <option value="audit">Audit Log</option>
        </select>
      </div>
      <div className="table-container">
        <table>
          <thead><tr>
            <th>Time</th><th>Action</th><th>File</th><th>Outcome</th><th>Details</th>
          </tr></thead>
          <tbody>{page.rows.map(row => (
            <tr key={row.id}>
              <td>{new Date(row.created_at).toLocaleString()}</td>
              <td>{row.action} · {row.channel.toUpperCase()}</td>
              <td>{row.filename}</td>
              <td><span className={'status ' + (row.error ? 'invalid' : 'valid')}>{row.outcome}</span></td>
              <td>{row.error || (row.action === 'export'
                ? `${row.exported} exported`
                : `${row.imported} imported · ${row.invalid} invalid · ${row.skipped_duplicates} duplicates${row.skipped_unsupported ? " · " + row.skipped_unsupported + " unsupported" : ""}`)}</td>
            </tr>
          ))}</tbody>
        </table>
        {page.ready && !page.rows.length && <p className="empty">No activity yet.</p>}
      </div>
      {page.pager}
    </section>
  )
}
