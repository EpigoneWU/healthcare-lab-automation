import { useEffect, useRef, useState } from 'react'
import { request } from './api'
import { usePage } from './usePage'

type Health = { checked: string; codes: Record<string, string> }
type Batch = {
  id: number; name: string; actor: string; time: string; error: string | null
  imported: number; invalid: number; duplicates: number
}
type LinkedResult = {
  source: string; record: { test: string; result: string; unit: string; status: string } | null
}
type Diagnostic = {
  id: string; label: string; patient: string; status: string; results: LinkedResult[]
}
const base = '/api/integration/'

function Monitor() {
  const [health, setHealth] = useState<Health | null>()
  const [revision, retry] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    async function check() {
      try {
        const res = await request(base + 'status', {
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]),
        })
        if (!res.ok) throw Error()
        const data = await res.json()
        if (!controller.signal.aborted) setHealth(data)
      } catch {
        if (!controller.signal.aborted) setHealth(null)
      }
    }
    void check()
    const timer = setInterval(check, 60000)
    return () => { controller.abort(); clearInterval(timer) }
  }, [revision])
  return <div className="connector">
    <div className="trend-header">
      <strong role="status">{health ? 'Local API connected' : health === null ? 'Local API unavailable' : 'Checking connection…'}</strong>
      <button onClick={() => retry(v => v + 1)}>Check connection</button>
    </div>
    {health && <>
      <small>API and database checked {new Date(health.checked).toLocaleString()} · Every 60 seconds</small>
      <details><summary>Field mapping and supported codes</summary>
        <p>Patient.id → Patient ID · Observation.id → Source ID with fhir: prefix</p>
        <p>Observation.valueQuantity → Result and unit · DiagnosticReport.result → Observation links</p>
        <p>{Object.entries(health.codes).map(([code, test]) => code + ' → ' + test).join(' · ')}</p>
      </details>
    </>}
  </div>
}

export default function Integrations({ canImport, admin, refresh, reload }: { canImport: boolean; admin: boolean; refresh: number; reload: () => void }) {
  const batches = usePage<Batch>(base + 'batches', refresh)
  const reports = usePage<Diagnostic>(base + 'reports', refresh)
  const [files, select] = useState<File[]>([])
  const [mapping, setMapping] = useState('id')
  const [busy, setBusy] = useState(false)
  const [results, setResults] = useState<string[]>([])
  const input = useRef<HTMLInputElement>(null)
  async function example() {
    setBusy(true)
    setResults([])
    try {
      const res = await request(base + 'example')
      if (!res.ok) throw Error()
      const file = new File([await res.blob()], 'demo16.json', { type: 'application/json' })
      if (input.current) input.current.value = ''
      select([file])
      setResults(['Preview only · DEMO-16 · 1 Patient, 2 Observations and 1 DiagnosticReport. Import to save.'])
    } catch { setResults(['Unable to load the example. Check the connection.']) }
    finally { setBusy(false) }
  }
  async function upload() {
    setBusy(true)
    setResults([])
    try {
      for (const file of files) {
        const form = new FormData()
        form.set('file', file)
        const res = await request(base + 'import?mapping=' + mapping, { method: 'POST', body: form })
        const data = await res.json()
        const description = res.ok
          ? data.imported + ' new results · ' + data.invalid + ' invalid · ' + data.skipped_duplicates +
            ' duplicates · ' + data.reports + ' new reports · ' + data.profiles + ' new profiles'
          : typeof data.detail === 'string' ? data.detail : 'Invalid file'
        setResults(prev => [...prev, file.name + ' · ' + description])
        if (res.status === 401 || res.status === 403 || res.status >= 500) break
      }
    } catch { setResults(prev => [...prev, 'Batch interrupted. Check history before retrying.']) }
    finally {
      setBusy(false)
      reports.reset()
      batches.reset()
      reload()
    }
  }
  return <section id="integrations">
    <h2>FHIR integrations</h2>
    <p>Use synthetic R4 collection Bundles. Include Patient and Observation resources in each file. DiagnosticReport is optional.</p>
    <Monitor />
    {canImport ? <>
    <div className="profile">
      <label>Bundle files<input ref={input} type="file" multiple accept=".json,application/json,application/fhir+json"
        disabled={busy} onChange={e => { select(Array.from(e.target.files ?? [])); setResults([]) }} /></label>
      <label>Patient mapping<select aria-label="Patient mapping" disabled={busy} value={mapping} onChange={e => setMapping(e.target.value)}>
        <option value="id">Link by ID only</option>
        {admin && <option value="profile">Create missing profiles with birth year</option>}
      </select></label>
    </div>
    <div className="profile">
      <button disabled={busy} onClick={example}>Load API example</button>
      <button disabled={busy || !files.length} onClick={upload}>{busy ? 'Processing…' : 'Import selected files'}</button>
    </div>
    <small>{files.length} selected · Up to 5 MiB and 500 entries per file. Each file commits separately.</small>
    <div aria-live="polite">{results.map((line, i) => <p key={i}>{line}</p>)}</div>
    </> : <p>Imports disabled by an administrator.</p>}
    <h3>Diagnostic reports</h3>
    {reports.ready && !reports.rows.length && <p>No linked reports yet.</p>}
    {reports.rows.map(row => <details key={row.id}>
      <summary>{row.label} · {row.id} · Patient {row.patient} · {row.status}</summary>
      {row.results.map(({ source, record }) => <p key={source}>{source} · {record ?
        [record.test, record.result, record.unit, record.status].join(' · ') : 'Link unavailable. Check patient association.'}</p>)}
    </details>)}
    {reports.pager}
    <h3>Import attempts</h3>
    {batches.rows.map(row => <article className="lab-event" key={row.id}>
      <b>{row.name}</b> · {row.actor} · {new Date(row.time).toLocaleString()}
      {row.error ? <p className="error">{row.error}</p> :
        <p>{row.imported} imported · {row.invalid} invalid · {row.duplicates} duplicates</p>}
    </article>)}
    {batches.pager}
  </section>
}
