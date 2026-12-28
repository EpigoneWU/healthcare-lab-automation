import PairComparison from "./PairComparison"
import { useState } from 'react'
import { request } from './api'
import { useData } from './useData'
import './Assistant.css'

const topics = {
  summary: ['All findings', /summary|overview|quality|anomal|findings|摘要|總覽|品質|異常/i],
  missing: ['Missing fields', /missing|empty|incomplete|blank|缺|空白/i],
  duplicates: ['Possible duplicates', /duplicat|repeat|重複|重复/i],
  results: ['Invalid results', /numeric|number|invalid results?|non-numeric|數值|數字|結果/i],
  units: ['Unit conflicts', /units?|單位|单位/i],
  codes: ['Unknown tests', /unknown tests?|codes?|代碼|未知/i],
} as const
type Intent = keyof typeof topics
const intents = Object.keys(topics) as Intent[]
type Report = {
  counts: Record<Intent | 'total' | 'invalid', number>
  skipped: number
  items: {id: number; source: string; duplicate: boolean; reasons: string[]; advice: string[]; pending: boolean}[]
}

async function post(path: string, body: object) {
  const response = await request('/api/assistant/' + path, {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
  })
  if (!response.ok) throw Error()
  return response.json()
}

export default function Assistant({refresh, reload, onDecision}: {onDecision: () => void; refresh: number; reload: () => void}) {
  const [question, setQuestion] = useState('')
  const [intent, setIntent] = useState<Intent>('summary')
  const [offset, setOffset] = useState(0)
  const [answer, setAnswer] = useState<{report: Report; refresh: number}>()
  const [selected, select] = useState<number>()
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const answered = answer?.refresh === refresh && !offset
  const page = useData<Report>('/api/assistant?intent=' + intent + '&offset=' + offset, refresh, !answered)
  const report = answered ? answer.report : page?.data
  const counts = report?.counts

  function choose(id?: number) {
    select(id)
    setReason('')
    setNotice('')
  }

  async function ask(topic?: Intent) {
    choose()
    if (!topic) {
      const matches = intents.filter(key => topics[key][1].test(question))
      if (matches.length !== 1) return setNotice('Ask about one topic or select a category below.')
      topic = matches[0]
    }
    setBusy(true)
    try {
      const result = await post('query', {intent: topic})
      setAnswer({report: result, refresh})
      setIntent(topic)
      setOffset(0)
      setQuestion('')
    } catch { setNotice('Query failed. Please retry.') }
    finally { setBusy(false) }
  }

  async function confirmReview(id: number) {
    setBusy(true)
    try {
      await post(id + '/review', {confirmed: true, reason})
      choose()
      setNotice('Review started for #' + id + '. Continue in Data quality.')
      setOffset(0)
      reload()
    } catch { setNotice('Could not start review. Refresh and check the current stage.') }
    finally { setBusy(false) }
  }

  return <section id="assistant">
    <h2>Quality assistant</h2>
    <p>Local rules only · Committed records · No clinical interpretation</p>
    {counts && <p><strong>{counts.summary} of {counts.total} records flagged.</strong> {counts.invalid} failed validation.
      {' '}{counts.duplicates} may be repeats. Categories can overlap.
      {' '}{report.skipped} duplicate rows were skipped during imports.</p>}
    <form onSubmit={e => { e.preventDefault(); void ask() }}>
      <input aria-label="Quality question" placeholder="Which fields are missing? / 哪些資料重複？"
        value={question} onChange={e => setQuestion(e.target.value)} maxLength={200} autoComplete="off" spellCheck={false} />
      <button disabled={busy || !question.trim()}>Ask locally</button>
    </form>
    <p>Choose one topic by keyword. Only the topic is sent to the local API. No patient filters.</p>
    <div className="topics">{intents.map(key =>
      <button key={key} disabled={busy} aria-pressed={intent === key} onClick={() => void ask(key)}>
        {topics[key][0]} · {counts?.[key] ?? '…'}
      </button>)}</div>
    <p role="status">{notice}</p>
    {!report ? <p>{page ? 'Unable to load findings.' : 'Checking records…'}</p> : <>
      <h3>{topics[intent][0]} · {report.counts[intent]}</h3>
      {!report.items.length && <p>No matching records on this page.</p>}
      {report.items.map(row => <article key={row.id}>
        <strong>#{row.id} · {row.source}</strong>
        <ul>{row.reasons.map(reason => <li key={reason}>{reason}</li>)}</ul>
        {row.advice.map(tip => <p key={tip}>{tip}</p>)}
        {row.duplicate && <PairComparison onDecision={onDecision} id={row.id} />}
        {row.pending && (selected === row.id ? <>
          <p>Start a review for #{row.id}? This records your reason and leaves all values unchanged.</p>
          <input aria-label="Assistant review reason" spellCheck={false} autoComplete="off" placeholder="Reason for review" value={reason}
            maxLength={500} onChange={e => setReason(e.target.value)} />
          <button disabled={busy || !reason.trim()} onClick={() => void confirmReview(row.id)}>Confirm review</button>
          <button disabled={busy} onClick={() => choose()}>Cancel</button>
        </> : <button disabled={busy} onClick={() => choose(row.id)}>Review finding</button>)}
      </article>)}
      {offset > 0 && <button disabled={busy} onClick={() => { choose(); setOffset(offset - 10) }}>Previous findings</button>}
      {offset + 10 < report.counts[intent] && <button disabled={busy} onClick={() => { choose(); setAnswer(undefined); setOffset(offset + 10) }}>More findings</button>}
    </>}
    <p><a href="#quality">Go to Data quality</a></p>
  </section>
}
