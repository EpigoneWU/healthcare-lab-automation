import { useEffect, useState } from 'react'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { request } from './api'

type Patient = {
  patient_id: string; alias: string; birth_year: number | null; version: number
  total: number; invalid: number; first: string; last: string
}
type Directory = { patients: Patient[]; missing: number; detached: number }
type Point = { test: string; unit: string; result: string; time: string }
type Event = Point & {
  id: number; source: string; status: string; issues: string[]; effective?: string; approved?: string
}
type History = { rows: Event[]; points: Point[]; total: number; truncated: boolean }
const date = (value: string) => new Date(value).toLocaleString()
const size = 10

function useData<T>(path: string, refresh: number) {
  const key = JSON.stringify([path, refresh])
  const [response, setResponse] = useState<{ key: string; data?: T; total?: number }>()
  useEffect(() => {
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      try {
        const res = await request(path, { signal: controller.signal })
        if (!res.ok) throw Error()
        const data = await res.json()
        if (!controller.signal.aborted) setResponse({ key, data, total: Number(res.headers.get('X-Total-Count')) })
      } catch {
        if (!controller.signal.aborted) setResponse({ key })
      }
    }, 150)
    return () => { clearTimeout(timer); controller.abort() }
  }, [key, path])
  return response?.key === key ? response : undefined
}

function Pager({ offset, total, move }: { offset: number; total: number; move: (n: number) => void }) {
  return <div className="pager">
    <button disabled={!offset} onClick={() => move(offset - size)}>Previous</button>
    <span>{offset < total ? (offset + 1) + '–' + Math.min(offset + size, total) : 0} of {total}</span>
    <button disabled={offset + size >= total} onClick={() => move(offset + size)}>Next</button>
  </div>
}

function Profile({ person, reload }: { person: Patient; reload: () => void }) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  return <form className="profile" onSubmit={async e => {
    e.preventDefault()
    const form = new FormData(e.currentTarget)
    const { patient_id, version } = person
    setBusy(true)
    try {
      const res = await request('/api/patients/profile', {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ patient_id, version, alias: form.get('alias'),
          birth_year: form.get('year') ? Number(form.get('year')) : null }),
      })
      if (res.ok) reload()
      else setError(res.status === 409 ? 'Profile changed. Refresh first.' : 'Could not save. Check the fields.')
    } catch { setError('Unable to confirm save. Refresh first.') }
    finally { setBusy(false) }
  }}>
    <label>Synthetic alias<input name="alias" defaultValue={person.alias} maxLength={80} /></label>
    <label>Birth year<input name="year" type="number" min="1900" max={new Date().getUTCFullYear()} defaultValue={person.birth_year ?? ''} /></label>
    <button disabled={busy}>Save profile</button>
    {error && <p role="alert">{error}</p>}
  </form>
}

function Trend({ points, truncated }: Pick<History, 'points' | 'truncated'>) {
  const [test, setTest] = useState('')
  const group = (p: Point) => p.test + ' · ' + p.unit
  const groups = [...new Set(points.map(group))]
  const selected = groups.includes(test) ? test : groups[0]
  const series = points.filter(p => group(p) === selected).map(p => ({
    imported: date(p.time), value: Number(p.result),
  })).filter(p => Number.isFinite(p.value))
  return <>
    <h3>Result trend</h3>
    {groups.length > 0 && <select aria-label="Trend test and unit" value={selected} onChange={e => setTest(e.target.value)}>
      {groups.map(g => <option key={g}>{g}</option>)}
    </select>}
    <p>Valid results in import order{truncated ? ' · latest 500 valid records' : ''}</p>
    {series.length > 1 ? <ResponsiveContainer width="100%" height={200}>
      <LineChart data={series} margin={{ right: 24, top: 12 }}>
        <CartesianGrid vertical={false} strokeDasharray="4 4" />
        <XAxis dataKey="imported" minTickGap={35} fontSize={11} />
        <YAxis width={52} fontSize={12} />
        <Tooltip />
        <Line type="linear" dataKey="value" stroke="#08776b" strokeWidth={3} isAnimationActive={false} />
      </LineChart>
    </ResponsiveContainer> : <p>{series.length ? 'One result. A trend requires two matching results.' : 'No plottable results.'}</p>}
  </>
}

function Timeline({ id, refresh }: { id: string; refresh: number }) {
  const [offset, move] = useState(0)
  const result = useData<History>('/api/patients/history?' + new URLSearchParams({
    patient_id: id, offset: String(offset), limit: String(size),
  }), refresh)
  if (!result?.data) return <p>{result ? 'Unable to load history. Refresh data.' : 'Loading history…'}</p>
  const history = result.data
  return <>
    <Trend points={history.points} truncated={history.truncated} />
    <h3>Patient timeline</h3>
    {history.rows.map(r => <article key={r.id} className="lab-event">
      <small>Imported {date(r.time)} · {r.source}</small>
      <p><strong>{r.test || 'Missing code'} · {r.result || 'Missing result'} {r.unit}</strong> <span className={'status ' + r.status}>{r.status}</span></p>
      {r.effective && <p>FHIR effective date: {r.effective}</p>}
      {r.approved && <p>Correction approved {date(r.approved)}</p>}
      {r.issues.map(i => <p key={i}>{i}</p>)}
    </article>)}
    <Pager offset={offset} move={move} total={history.total} />
  </>
}

export default function Patients({ admin, refresh, reload }: { admin: boolean; refresh: number; reload: () => void }) {
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('all')
  const [offset, move] = useState(0)
  const [id, setId] = useState('')
  const result = useData<Directory>('/api/patients?' + new URLSearchParams({
    search, status, offset: String(offset), limit: String(size),
  }), refresh)
  const data = result?.data
  const person = data?.patients.find(p => p.patient_id === id)
  return <section id="patients">
    <h2>Patients</h2>
    <p>Use fictional details only. Profiles match exact patient IDs.</p>
    <div className="profile">
      <input aria-label="Find patient" placeholder="Patient ID or alias" value={search} onChange={e => { setSearch(e.target.value); move(0) }} />
      <select aria-label="Patient record status" value={status} onChange={e => { setStatus(e.target.value); move(0) }}>
        <option value="all">All patients</option><option value="invalid">Has invalid records</option><option value="valid">All records valid</option>
      </select>
    </div>
    {!data ? <p>{result ? 'Unable to load patients. Refresh data.' : 'Loading patients…'}</p> : <>
      <p>Workspace checks · {data.missing} records missing an ID · {data.detached} profiles without records</p>
      <div className="patient-grid"><div>
        {!data.patients.length && <p>No matching patients.</p>}
        {data.patients.map(p => <button key={p.patient_id} className="patient-row" aria-pressed={person === p} onClick={() => setId(p.patient_id)}>
          <strong>{p.patient_id} {p.alias}</strong><small>{p.total} records · {p.invalid} invalid</small>
        </button>)}
        <Pager offset={offset} move={move} total={result.total ?? 0} />
      </div><div>
        {person ? <div key={id}>
          <h3>{id} · {person.alias || 'No alias'}</h3>
          <p>Birth year: {person.birth_year ?? 'Unknown'} · First import {date(person.first)} · Latest {date(person.last)}</p>
          {admin && <Profile person={person} reload={reload} />}
          <Timeline id={id} refresh={refresh} />
        </div> : <p>Select a patient to view their history.</p>}
      </div></div>
    </>}
  </section>
}
