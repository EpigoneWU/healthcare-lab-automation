import { useState } from 'react'
import { request } from './api'
import { useData } from './useData'
import './Monitor.css'

type Counts = { total: number; pending: number; active: number; approved: number }
type Report = {
  summary: string
  scope: string
  totals: Counts
  cohorts: (Counts & { period: string })[]
  pairs: { total: number; duplicate: number; repeat: number; uncertain: number; pending: number }
}
const rate = (count: number, total: number) => total ? 100 * count / total : 0
const percent = (count: number, total: number) => total ? rate(count, total).toFixed(1) + '%' : '—'
const original = (c: Counts) => c.pending + c.active + c.approved

function Breakdown({report}: {report: Report}) {
  const {totals: t, pairs: p, cohorts} = report
  const [index, setIndex] = useState(0)
  const start = index < cohorts.length ? index : 0
  const resolved = p.repeat + p.duplicate
  const change = cohorts.length > 1
    ? rate(original(cohorts[0]), cohorts[0].total) - rate(original(cohorts[1]), cohorts[1].total)
    : null
  if (!t.total) return <p>No matching records. Choose another range or import a file.</p>
  return <>
    <div className="quality-grid">
      <div>Invalid at import<strong>{percent(original(t), t.total)}</strong>{original(t)} of {t.total} records</div>
      <div>Still invalid<strong>{percent(t.pending + t.active, t.total)}</strong>{t.pending + t.active} unresolved</div>
      <div>Awaiting review<strong>{t.pending}</strong>{t.active} in progress</div>
      <div>Approved fixes<strong>{t.approved}</strong>{original(t) ? percent(t.approved, original(t)) + ' of initial failures' : 'No initial failures'}</div>
      <div>Failure rate reduction<strong>{rate(t.approved, t.total).toFixed(1)} pp</strong>Across selected imports</div>
    </div>
    <h3>Failure rates by import period</h3>
    <p>{change === null ? 'A second import period is needed to measure change.'
      : 'At import, ' + cohorts[0].period + ' was ' + (change > 0 ? '+' : '') + change.toFixed(1) + ' percentage points vs ' + cohorts[1].period + '.'}</p>
    <p>Each row compares the same records at import and today. Only periods with imports appear. Dates use UTC.</p>
    <div className="table-container"><table>
      <thead><tr><th>Period</th><th>Records</th><th>At import</th><th>Still invalid</th><th>Approved fixes</th></tr></thead>
      <tbody>{cohorts.slice(start, start + 8).map(c => <tr key={c.period}>
        <th scope="row">{c.period}</th><td>{c.total}</td>
        {[original(c), c.pending + c.active].map((value, i) => <td key={i}>
          <div className="rate-bar"><span><i style={{width: rate(value, c.total) + '%'}} /></span>{percent(value, c.total)}</div>
        </td>)}<td>{c.approved}</td>
      </tr>)}</tbody>
    </table></div>
    {start > 0 && <button onClick={() => setIndex(start - 8)}>Newer periods</button>}
    {start + 8 < cohorts.length && <button onClick={() => setIndex(start + 8)}>Older periods</button>}
    <h3>Matching pair decisions</h3>
    {p.total ? <>
      <p><strong>{resolved} of {p.total} pairs resolved</strong> · {percent(resolved, p.total)}</p>
      <progress aria-label="Resolved matching pairs" value={resolved} max={p.total} />
      <p>{p.pending} awaiting decision · {p.uncertain} under investigation · {p.duplicate} marked duplicate · {p.repeat} marked repeat</p>
      <small>Only the latest decision for each currently matching pair counts. Decisions leave validation rates unchanged.</small>
    </> : <p>No matching pairs in the current records.</p>}
    <p><a href="#quality">Review invalid records</a> · <a href="#assistant">Compare possible duplicates</a></p>
  </>
}

export default function Monitor({refresh}: {refresh: number}) {
  const [period, setPeriod] = useState('month')
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const valid = (!start && !end) || !!(start && end && start <= end)
  const path = '/api/quality/monitor?period=' + period + (start ? '&start=' + start + '&end=' + end : '')
  const page = useData<Report>(path, refresh, valid)

  async function download(format: string) {
    setBusy(true)
    setError('')
    try {
      const response = await request(path + '&format=' + format)
      if (!response.ok) throw Error()
      const link = document.createElement('a')
      link.href = URL.createObjectURL(await response.blob())
      link.download = 'quality-' + period + '-' + (start ? start + '-to-' + end : 'all-imports') + '.' + format
      link.click()
      setTimeout(() => URL.revokeObjectURL(link.href), 5000)
    } catch { setError('Could not download the report. Please retry.') }
    finally { setBusy(false) }
  }
  return <section id="monitor">
    <div className="records-header">
      <h2>Quality monitor</h2>
      <select aria-label="Import period" value={period} onChange={e => setPeriod(e.target.value)}>
        <option value="month">Monthly</option><option value="day">Daily</option>
      </select>
    </div>
    <div className="quality-filters">
      <label>Imported from (UTC)<input type="date" value={start} onChange={e => setStart(e.target.value)} /></label>
      <label>Imported through (UTC)<input type="date" value={end} onChange={e => setEnd(e.target.value)} /></label>
      <button onClick={() => { setStart(''); setEnd(''); setError('') }}>All imports</button>
      <button disabled={busy || !valid || !page?.data} onClick={() => void download('xlsx')}>Quality Excel</button>
      <button disabled={busy || !valid || !page?.data} onClick={() => void download('pdf')}>Quality PDF</button>
    </div>
    {error && <p role="alert">{error}</p>}
    {!valid ? <p role="status">Select both dates in chronological order.</p> : page?.data ? <>
      <div className="executive"><strong>Executive summary · {page.data.scope} (UTC)</strong>
        <p>{page.data.summary}</p>
        <small>Both records in a pair must be in range. Downloads use the latest data and include all matching periods.</small>
      </div>
      <Breakdown report={page.data} />
    </> : <p>{page ? 'Unable to load quality monitoring.' : 'Loading quality trends…'}</p>}
  </section>
}
