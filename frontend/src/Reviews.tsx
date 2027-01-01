import { useEffect, useState } from 'react'
import { request } from './api'
import { usePage } from './usePage'

const labels = { source_id: 'Source ID', patient_id: 'Patient ID', test_code: 'Test code', result: 'Result', unit: 'Unit' }
type Key = keyof typeof labels
const keys = Object.keys(labels) as Key[]
type Fields = Record<Key, string>
type Revision = {
  version: number
  fields: Fields
  issues: { message: string }[]
  actor: string
  stage: string
  time: string
  reason: string
}
type Item = { id: number; original: Fields; fhir: boolean; history: Revision[]; issues: string[] }
type Props = { focus?: { id: number; done: boolean }; clear: () => void; refresh: number; role?: string; reload: () => void }
const hints: Record<string, string> = {
  Completeness: 'No missing fields',
  'Accuracy proxy': 'No numeric rule failures',
  Consistency: 'No code or unit conflicts',
  Uniqueness: 'Stored / stored + skipped duplicates',
  Validity: 'All checks passed',
}

function Editor({ row, role, reload }: Pick<Props, 'role' | 'reload'> & { row: Item }) {
  const latest = row.history.at(-1)
  const current = latest?.fields ?? row.original
  const stage = latest?.stage ?? 'Pending'
  const editing = !!role && stage !== 'Approved'
  const [fields, setFields] = useState(current)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const changed = keys.filter(k => fields[k] !== current[k])
  const issues = latest?.issues.map(i => i.message) ?? row.issues

  async function submit(action: string) {
    setBusy(true)
    setError('')
    try {
      const changes = Object.fromEntries(changed.map(k => [k, fields[k]]))
      const response = await request('/api/reviews/' + row.id, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action, version: latest?.version ?? 0, changes, reason }),
      })
      if (!response.ok) {
        const { detail } = await response.json()
        setError(typeof detail === 'string' ? detail : 'Check your inputs and try again.')
      } else reload()
    } catch { setError('Unable to confirm this change. Refresh before retrying.') }
    finally { setBusy(false) }
  }

  function button(action: string, title: string, disabled = false) {
    return <button disabled={busy || !reason.trim() || disabled} onClick={() => void submit(action)}>{title}</button>
  }

  return <article className="revision">
    <h3>#{row.id} · {current.source_id || 'Missing ID'} · {stage}</h3>
    <p>{issues.join(' · ') || 'All field checks pass.'}</p>
    <div className="review-fields">{keys.map(k => <label key={k}>{labels[k]}
      <input value={fields[k]} maxLength={512}
        disabled={busy || !editing || !latest || (k === 'source_id' && !!row.original[k]) || (row.fhir && k === 'test_code')}
        onChange={e => setFields({ ...fields, [k]: e.target.value })} />
      {fields[k] !== row.original[k] && <small>Original: {row.original[k] || 'empty'}</small>}
    </label>)}</div>
    {editing && <>
      <label>Reason for this step<input value={reason} maxLength={500} disabled={busy}
        onChange={e => setReason(e.target.value)} placeholder="Describe what you checked or changed" /></label>
      {!latest ? button('start', 'Start review') : <>
        {button('correct', 'Save correction', !changed.length)}
        {stage === 'Corrected' && button('validate', 'Revalidate', !!changed.length || !!issues.length)}
        {stage === 'Revalidated' && (role === 'admin' ? button('approve', 'Approve changes', !!changed.length) : 'Awaiting admin approval')}
      </>}
      {error && <p role="alert">{error}</p>}
    </>}
    {latest && <details><summary>Version history ({latest.version})</summary>
      {row.history.map((v, i) => {
        const before = row.history[i - 1]?.fields ?? row.original
        return <div key={v.version}><strong>v{v.version} · {v.stage} · {v.actor}</strong> · {new Date(v.time).toLocaleString()}
          <p>{v.reason}</p>
          {keys.filter(k => before[k] !== v.fields[k]).map(k =>
            <p key={k}>{labels[k]}: {before[k] || 'empty'} → {v.fields[k] || 'empty'}</p>)}
          {v.issues.map(x => <small key={x.message}>{x.message} </small>)}
        </div>
      })}
    </details>}
  </article>
}

function Queue({ refresh, role, reload, focus, clear }: Props) {
  const [approved, setApproved] = useState(focus?.done ?? false)
  const page = usePage<Item>('/api/reviews?approved=' + approved + (focus ? '&record_id=' + focus.id : ''), refresh)
  return <>
    <h2>Review queue</h2>
    {focus && <p>Showing task #{focus.id} <button onClick={clear}>Show all reviews</button></p>}
    {!role && <p>Sign in with an analyst or administrator account to edit.</p>}
    <select aria-label="Review stage" value={String(approved)} onChange={e => {
      page.reset()
      setApproved(e.target.value === 'true')
    }}>
      <option value="false">Open reviews</option><option value="true">Approved history</option>
    </select>
    {page.rows.map(row => <Editor row={row} key={row.id} role={role} reload={reload} />)}
    {page.ready && !page.rows.length && <p>No reviews on this page.</p>}
    {page.pager}
  </>
}

export default function Reviews(props: Props) {
  const [metrics, setMetrics] = useState<Record<string, number | null>>()
  useEffect(() => {
    const controller = new AbortController()
    request('/api/quality', { signal: controller.signal }).then(async response => {
      if (!response.ok) throw Error()
      const data = await response.json()
      if (!controller.signal.aborted) setMetrics(data)
    }).catch(() => { if (!controller.signal.aborted) setMetrics({}) })
    return () => controller.abort()
  }, [props.refresh])
  return <section id="quality">
    <h2>Data quality</h2>
    <p>Committed records only. Rule checks cannot establish clinical accuracy.</p>
    <div className="quality-grid">{metrics && Object.entries(metrics).map(([label, value]) =>
      <div key={label}>{label}<strong>{value === null ? '—' : value + '%'}</strong><small>{hints[label]}</small></div>)}</div>
    {metrics && !Object.keys(metrics).length && <p>Unable to load quality metrics.</p>}
    {props.role !== 'viewer' && <Queue key={props.focus ? props.focus.id + '-' + props.focus.done : 'all'} {...props} />}
  </section>
}
