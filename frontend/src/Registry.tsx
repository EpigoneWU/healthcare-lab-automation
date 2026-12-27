import { useState } from 'react'
import { request } from './api'
import { useData } from './useData'

type Entry = {
  day: string; action: string; actor: string; stage?: string; treatment?: string; due?: string
}
type Case = {
  id: number; version: number; patient_id: string; category: string; diagnosed: string
  stage: string; status: string; actions: string[]; events: Entry[]; linked: boolean
  due?: string; attended: boolean
}
type Directory = {
  rows: Case[]; categories: string[]; stages: string[]; treatments: string[]; today: string
}
type Rate = { n: number; d: number; percent: number | null }
type Metrics = { cases: number; completion: Rate; retention: Rate; followup: Rate }
type Report = { cutoff: string; total: Metrics; groups: Record<string, Metrics> }
const labels = { completion: 'Treatment completion', retention: 'Treatment retention', followup: 'Follow-up attendance' }
const keys = Object.keys(labels) as (keyof typeof labels)[]
const percent = (r: Rate) => r.percent == null ? '—' : r.percent + '%'
const options = (list: string[]) => list.map(v => <option key={v}>{v}</option>)
const base = '/api/registry'

function Annual({ refresh, year, setYear }: { refresh: number; year: string; setYear: (s: string) => void }) {
  const url = base + '/annual?year=' + year
  const response = useData<Report>(url, refresh)
  const report = response?.data
  const [failed, setFailed] = useState(false)
  async function download() {
    setFailed(false)
    try {
      const res = await request(url + '&download=true')
      if (!res.ok) throw Error()
      const a = document.createElement('a')
      a.href = URL.createObjectURL(await res.blob())
      a.download = 'registry-' + year + '.csv'
      a.click()
      setTimeout(() => URL.revokeObjectURL(a.href), 1000)
    } catch { setFailed(true) }
  }
  return <>
    <div className="profile">
      <label>Diagnosis year<input type="number" min="1900" max={new Date().getUTCFullYear()}
        value={year} onChange={e => setYear(e.target.value)} /></label>
      <button disabled={!report} onClick={download}>Download annual CSV</button>
    </div>
    {failed && <p role="alert">Download failed. Retry the export.</p>}
    {report ? <>
      <p>{report.total.cases} cases diagnosed in {year} · Events through {report.cutoff} UTC</p>
      <div className="quality-grid">{keys.map(key => {
        const rate = report.total[key]
        return <div key={key}>{labels[key]}<strong>{percent(rate)}</strong>
          <small>{rate.n} of {rate.d} {key === 'followup' ? 'visits due' : 'courses started'}</small>
        </div>
      })}</div>
      <details><summary>11 categories and calculation rules</summary>
        <p>Completion counts completed courses. Retention counts active and completed courses. Attendance counts attended visits due by the cutoff. A dash means no eligible cases or visits.</p>
        <div className="table-container"><table><thead><tr><th>Category</th><th>Cases</th>
          {keys.map(k => <th key={k}>{labels[k]}</th>)}</tr></thead>
          <tbody>{Object.entries(report.groups).map(([name, row]) =>
            <tr key={name}><td>{name}</td><td>{row.cases}</td>{keys.map(k =>
              <td key={k}>{percent(row[k])} ({row[k].n}/{row[k].d})</td>)}</tr>)}</tbody>
        </table></div>
      </details>
    </> : <p>{response ? 'Check the report year or refresh data.' : 'Loading report…'}</p>}
  </>
}

type Save = (path: string, fields: object) => Promise<void>

function EventForm({ row, data, save, busy }: { row: Case; data: Directory; save: Save; busy: boolean }) {
  const [action, choose] = useState(row.actions[0])
  const [day, setDay] = useState(data.today)
  return <form className="profile" onSubmit={e => {
    e.preventDefault()
    const fields = Object.fromEntries(new FormData(e.currentTarget))
    void save('/' + row.id + '/events', { ...fields, action, day, version: row.version })
  }}>
    <label>Case event<select aria-label="Case event" value={action} onChange={e => choose(e.target.value)}>{options(row.actions)}</select></label>
    <label>Event date<input required type="date" min={row.events.at(-1)?.day} max={data.today} value={day} onChange={e => setDay(e.target.value)} /></label>
    {action === 'Stage updated' && <label>New stage<select aria-label="New stage" name="stage" required><option value="">Choose</option>{options(data.stages)}</select></label>}
    {action === 'Treatment started' && <label>Treatment type<select aria-label="Treatment type" name="treatment" required><option value="">Choose</option>{options(data.treatments)}</select></label>}
    {action === 'Follow-up scheduled' && <label>Visit due<input name="due" type="date" min={day} required /></label>}
    <button disabled={busy}>Add event</button>
  </form>
}

export default function Registry({ refresh, reload }: { refresh: number; reload: () => void }) {
  const [year, setYear] = useState(String(new Date().getUTCFullYear()))
  const [patient, search] = useState('')
  const [category, filter] = useState('')
  const [offset, move] = useState(0)
  const [selected, select] = useState<number>()
  const [busy, setBusy] = useState(false)
  const [notice, message] = useState('')
  const params = new URLSearchParams({ patient, offset: String(offset) })
  if (category) params.set('category', category)
  const response = useData<Directory>(base + '?' + params, refresh)
  const data = response?.data
  const total = response?.total ?? 0
  const save: Save = async (path, fields) => {
    setBusy(true)
    message('')
    try {
      const res = await request(base + path, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(fields),
      })
      const result = await res.json()
      if (!res.ok) {
        message(typeof result.detail === 'string' ? result.detail : 'Check all required fields.')
        return
      }
      if (!path && 'diagnosed' in fields && 'patient_id' in fields && 'category' in fields) {
        setYear(String(fields.diagnosed).slice(0, 4))
        search(String(fields.patient_id))
        filter(String(fields.category))
        move(0)
      }
      select(result.id)
      message('Saved case #' + result.id + ' · version ' + result.version)
      reload()
    } catch { message('Unable to confirm save. Refresh before retrying.') }
    finally { setBusy(false) }
  }
  return <section id="registry">
    <h2>Cancer registry</h2>
    <p>Synthetic cases only. Demonstration metrics and manually recorded stages.</p>
    <Annual refresh={refresh} year={year} setYear={setYear} />
    <h3>Case register · all years</h3>
    {data && <details><summary>Register a case</summary>
      <form className="profile" onSubmit={e => {
        e.preventDefault()
        void save('', Object.fromEntries(new FormData(e.currentTarget)))
      }}>
        <label>Existing patient ID<input name="patient_id" required /></label>
        <label>Cancer category<select aria-label="Cancer category" name="category" required><option value="">Choose</option>{options(data.categories)}</select></label>
        <label>Diagnosis date<input name="diagnosed" type="date" min="1900-01-01" max={data.today} required /></label>
        <label>Initial stage<select aria-label="Initial stage" name="stage">{options(data.stages)}</select></label>
        <button disabled={busy}>Save case</button>
      </form>
    </details>}
    <p role="status">{notice}</p>
    <div className="profile">
      <input aria-label="Search registry" placeholder="Search patient ID" value={patient} onChange={e => { search(e.target.value); move(0) }} />
      <select aria-label="Filter cancer category" value={category} onChange={e => { filter(e.target.value); move(0) }}>
        <option value="">All categories</option>{options(data?.categories ?? (category ? [category] : []))}
      </select>
    </div>
    {!data ? <p>{response ? 'Unable to load cases. Refresh data.' : 'Loading cases…'}</p> : <>
      {!data.rows.length && <p>No matching cases.</p>}
      {data.rows.map(row => <article className="lab-event" key={row.id}>
        <button aria-expanded={selected === row.id} onClick={() => select(selected === row.id ? undefined : row.id)}>
          #{row.id} · {row.patient_id} · {row.category}
        </button>
        <p>{row.diagnosed} · Stage {row.stage} · {row.status}</p>
        {!row.linked && <p>Patient ID no longer linked to a lab record.</p>}
        {row.due && !row.attended && <p>{row.due < data.today ? 'Overdue' : 'Follow-up due'} · {row.due}</p>}
        {selected === row.id && <>
          <ol>{row.events.map((item, index) => <li key={index}>
            {item.day} · {item.action} {item.stage ?? item.treatment ?? item.due} · {item.actor}
          </li>)}</ol>
          <EventForm row={row} data={data} save={save} busy={busy} />
        </>}
      </article>)}
      <div className="pager"><button disabled={!offset} onClick={() => move(offset - 10)}>Previous</button>
        {total} cases<button disabled={offset + 10 >= total} onClick={() => move(offset + 10)}>Next</button></div>
    </>}
  </section>
}
