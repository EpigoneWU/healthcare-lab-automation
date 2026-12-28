import { useState } from 'react'
import { request } from './api'
import { useData } from './useData'

const fields = {
  source: 'Source ID', patient: 'Patient ID', test: 'Test', result: 'Raw result', unit: 'Unit',
  loinc: 'LOINC', observed: 'Observation time', imported: 'Imported (UTC)', status: 'Validation',
}
const verdicts = { duplicate: 'Duplicate', repeat: 'Legitimate repeat', uncertain: 'Needs investigation' }
type Row = { id: number } & Record<keyof typeof fields, string | null>
type Pair = {
  rows: [Row, Row]
  total: number
  history: { actor: string; time: string; reason: string; verdict: keyof typeof verdicts; version: number }[]
}

function Comparison({ pair, refresh }: { pair: Pair; refresh: () => void }) {
  const [left, right] = pair.rows
  const [reason, setReason] = useState('')
  const [choice, setChoice] = useState('')
  const [confirmed, setConfirmed] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(false)
  const version = pair.history[0]?.version ?? 0
  async function save() {
    setBusy(true)
    try {
      const res = await request('/api/assistant/' + left.id + '/matches/' + right.id, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ version, verdict: choice, reason, confirmed, statuses: [left.status, right.status] }),
      })
      if (!res.ok) throw Error()
      refresh()
    } catch { setError(true) }
    finally { setBusy(false) }
  }
  return <>
    <div className="table-container"><table>
      <thead><tr><th>Field</th><th>#{left.id}</th><th>#{right.id}</th><th>Comparison</th></tr></thead>
      <tbody>{(Object.keys(fields) as (keyof typeof fields)[]).map(key => {
        const diff = left[key] !== right[key]
        return <tr key={key} className={diff ? 'different' : ''}>
          <th scope="row">{fields[key]}</th><td>{left[key] ?? 'Unavailable'}</td><td>{right[key] ?? 'Unavailable'}</td>
          <td>{!left[key] || !right[key] ? 'Incomplete' : diff ? 'Different' : 'Same'}</td>
        </tr>
      })}</tbody>
    </table></div>
    <p>Patient, test, raw result and unit match. Different source IDs can represent separate tests.
      {' '}{!left.observed || !right.observed ? 'Observation time is missing. Import time cannot establish when a test occurred.'
        : !left.observed.includes('T') || !right.observed.includes('T') ? 'Date precision is limited. Verify collection times.'
        : left.observed === right.observed ? 'Observation timestamps match. Check the original orders.'
        : 'Timestamp strings differ. Verify time zones and collection details.'}</p>
    {left.loinc && right.loinc && left.loinc !== right.loinc && <p>Different LOINC codes map to this test. Verify the source coding.</p>}
    <h4>{version ? 'Decision history · latest first (up to 10)' : 'Awaiting decision'}</h4>
    {pair.history.map(d => <p key={d.version}><strong>v{d.version} · {verdicts[d.verdict]}</strong>
      {' · '}{d.actor} · {new Date(d.time).toLocaleString()} — {d.reason}</p>)}
    <fieldset disabled={busy}>
      <legend>Record a decision for #{left.id} and #{right.id}</legend>
      <select aria-label="Pair decision" value={choice} onChange={e => { setChoice(e.target.value); setConfirmed(false) }}>
        <option value="">Choose a decision</option>
        {Object.entries(verdicts).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select>
      <input aria-label="Decision reason" placeholder="Reason for decision" maxLength={500} spellCheck={false}
        autoComplete="off" value={reason} onChange={e => { setReason(e.target.value); setConfirmed(false) }} />
      <label><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)} />
        I reviewed both records. This decision keeps both records unchanged.</label>
      <button disabled={!confirmed || !choice || !reason.trim()} onClick={() => void save()}>Save decision</button>
      {error && <p role="alert">Unable to save. Reload and verify the latest decision.</p>}
    </fieldset>
  </>
}

export default function PairComparison({id, onDecision}: {id: number; onDecision: () => void}) {
  const [offset, setOffset] = useState<number>()
  const [revision, setRevision] = useState(0)
  const page = useData<Pair>('/api/assistant/' + id + '/matches?offset=' + (offset ?? 0), revision, offset !== undefined)
  function change(next?: number) {
    setOffset(next)
    setRevision(v => v + 1)
  }
  if (offset === undefined) return <button onClick={() => change(0)}>Compare matches</button>
  return <div className="pair">
    <button onClick={() => change()}>Close comparison</button>
    <button onClick={() => change(offset)}>Reload comparison</button>
    {page?.data ? <>
      <h4>Match {offset + 1} of {page.data.total}</h4>
      {offset > 0 && <button onClick={() => change(offset - 1)}>Previous match</button>}
      {offset + 1 < page.data.total && <button onClick={() => change(offset + 1)}>Next match</button>}
      <Comparison key={revision} pair={page.data} refresh={() => { change(offset); onDecision() }} />
    </> : <p>{page ? 'Match unavailable. Refresh the findings.' : 'Loading comparison…'}</p>}
  </div>
}
