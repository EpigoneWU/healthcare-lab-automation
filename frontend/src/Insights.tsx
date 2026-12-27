import { useState } from 'react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { categories, example, periods, stages, statuses, summarise } from './cohorts'
import type { Snapshot } from './cohorts'
import { useData } from './useData'
import { isDemo } from './demo'

const metrics = { completion: 'Completion', retention: 'Retention', followup: 'Follow-up attendance' }
const names = Object.keys(metrics) as (keyof typeof metrics)[]
const options = (values: string[]) => values.map(v => <option key={v}>{v}</option>)
const format = (v: number | null) => v === null ? '—' : v.toFixed(1) + '%'

function Breakdown({ heading, items }: { heading: string; items: [string, number][] }) {
  const max = Math.max(1, ...items.map(([, n]) => n))
  return <article><h3>{heading}</h3>{items.map(([name, n]) =>
    <div className="insight-bar" key={name}><span>{name}</span>
      <div><i style={{ width: (n / max * 100) + '%' }} /></div><strong>{n}</strong>
    </div>)}</article>
}

function Dashboard({ data }: { data: Snapshot }) {
  const { groups, as_of } = data
  const latest = Number(as_of.slice(0, 4))
  const [year, setYear] = useState(groups.reduce((max, g) => Math.max(max, g.year), 0) || latest)
  const [category, setCategory] = useState('')
  const [stage, setStage] = useState('')
  const [status, setStatus] = useState('')
  const [interval, setInterval] = useState('Monthly')
  const filtered = groups.filter(g => (!category || g.category === category) &&
    (!stage || g.stage === stage) && (!status || g.status === status))
  const rows = filtered.filter(g => g.year === year)
  const current = summarise(rows)
  const previous = summarise(filtered.filter(g => g.year === year - 1))
  const trend = periods(filtered, year, interval, as_of)
  const top = [...trend].sort((a, b) => b.cases - a.cases)[0]
  const count = (key: 'category' | 'stage', list: string[]): [string, number][] =>
    list.map(label => [label, summarise(rows.filter(g => g[key] === label)).cases])
  const partial = latest === year && !as_of.endsWith('12-31')
  return <>
    <div className="profile">
      <label>Diagnosis year<select aria-label="Insight year" value={year} onChange={e => setYear(Number(e.target.value))}>
        {Array.from({ length: latest - 1899 }, (_, i) => <option key={i}>{latest - i}</option>)}
      </select></label>
      <label>Category<select aria-label="Insight category" value={category} onChange={e => setCategory(e.target.value)}>
        <option value="">All categories</option>{options(categories)}</select></label>
      <label>Stage<select aria-label="Insight stage" value={stage} onChange={e => setStage(e.target.value)}>
        <option value="">All stages</option>{options(stages)}</select></label>
      <label>Treatment<select aria-label="Insight treatment" value={status} onChange={e => setStatus(e.target.value)}>
        <option value="">All statuses</option>{options(statuses)}</select></label>
      <button onClick={() => { setCategory(''); setStage(''); setStatus('') }}>Clear filters</button>
    </div>
    <div className="brief">
      <strong>Executive summary · {year}{partial && ' through ' + as_of}</strong>
      <p>{current.cases ? current.cases + (current.cases === 1 ? ' case matched. ' : ' cases matched. ') + current.started + ' started treatment and ' +
        current.complete + ' completed it. ' + (current.followup.d - current.followup.n) +
        ' of ' + current.followup.d + ' visits due had no recorded attendance.' : 'No matching cases this year.'}</p>
      <small>Prior year ({year - 1}): {previous.cases} cases. {partial && 'Current year is incomplete. Prior year covers the full calendar year.'}</small>
    </div>
    <div className="quality-grid">{names.map(key => {
      const now = current[key], before = previous[key]
      const delta = now.value === null || before.value === null ? null : now.value - before.value
      return <div key={key}>{metrics[key]}<strong>{format(now.value)}</strong>
        <small>{now.n}/{now.d} · Prior {format(before.value)} ({before.n}/{before.d})</small>
        <p>{delta === null ? 'No comparable rate' : (delta > 0 ? '+' : '') + delta.toFixed(1) + ' percentage points'}</p>
      </div>
    })}</div>
    <div className="trend-header"><h3>Cases by diagnosis period</h3>
      <select aria-label="Trend interval" value={interval} onChange={e => setInterval(e.target.value)}>
        {options(['Monthly', 'Quarterly', 'Annual'])}
      </select>
    </div>
    <p>{interval === 'Annual' ? 'Up to five years ending in ' + year : year} · {top.cases ? 'Peak: ' + top.label + ' (' + top.cases + ')' : 'No cases in range'}</p>
    <ResponsiveContainer width="100%" height={210}>
      <BarChart data={trend} margin={{ top: 10, right: 8 }}>
        <CartesianGrid vertical={false} strokeDasharray="3 4" />
        <XAxis dataKey="label" fontSize={12} minTickGap={8} />
        <YAxis allowDecimals={false} width={36} fontSize={12} />
        <Tooltip />
        <Bar dataKey="cases" fill="#08786e" radius={[5, 5, 0, 0]} isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
    <div className="breakdowns">
      <Breakdown heading="Cancer categories" items={count('category', categories)} />
      <Breakdown heading="Recorded stage" items={count('stage', stages)} />
      <Breakdown heading="Treatment funnel" items={[[ 'Registered', current.cases ], [ 'Started', current.started ], [ 'Completed', current.complete ]]} />
    </div>
    <small>Stages and treatment status reflect the diagnosis year cutoff. Rates use the filtered population. A dash means no eligible cases or visits.</small>
  </>
}

function Workspace({ refresh }: { refresh: number }) {
  const result = useData<Snapshot>('/api/registry/insights', refresh)
  if (!result?.data) return <p>{result ? 'Unable to load insights. Refresh data.' : 'Loading insights…'}</p>
  return result.data.groups.length ? <Dashboard data={result.data} /> :
    <p>No registered cases. Register a synthetic case or explore the separate example.</p>
}

export default function Insights({ refresh }: { refresh: number }) {
  const [sample, show] = useState(isDemo)
  const [fixture] = useState(example)
  return <section id="insights">
    <div className="trend-header"><h2>Registry insights</h2>
      {!isDemo && <button onClick={() => show(!sample)}>{sample ? 'Return to workspace' : 'Explore example'}</button>}
    </div>
    <p className="eyebrow">{sample ? 'Fictional registry · 2023–2025 · Separate from lab records' : 'Workspace registry · Synthetic data'}</p>
    {sample ? <Dashboard data={fixture} /> : <Workspace refresh={refresh} />}
  </section>
}
