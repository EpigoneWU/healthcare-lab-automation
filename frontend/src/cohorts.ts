export type Group = {
  year: number; month: number; category: string; stage: string; status: string
  cases: number; due: number; attended: number
}
export type Snapshot = { groups: Group[]; as_of: string }
export const categories = ['Breast', 'Lung', 'Colorectal', 'Prostate', 'Liver', 'Stomach',
  'Pancreatic', 'Cervical', 'Ovarian', 'Oral', 'Thyroid']
export const stages = ['0', 'I', 'II', 'III', 'IV', 'Unknown', 'Not applicable']
export const statuses = ['Not started', 'Active', 'Completed', 'Transferred', 'Discontinued']

// An entirely fictional registry, independent of the lab demo and workspace.
export function example(): Snapshot {
  let seed = 14
  const pick = (n: number) => {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
    return Math.floor(seed * n / 4294967296)
  }
  const groups: Group[] = []
  for (let year = 2023; year <= 2025; year++) {
    for (let month = 1; month <= 12; month++) {
      const count = 12 + (year - 2023) * 3 + pick(10)
      for (let i = 0; i < count; i++) {
        const due = pick(3)
        const status = pick(100) < 52 ? 'Completed' : statuses[pick(statuses.length)]
        groups.push({ year, month, category: categories[pick(categories.length)],
          stage: stages[pick(stages.length)], status, cases: 1, due, attended: pick(due + 1) })
      }
    }
  }
  return { groups, as_of: '2025-12-31' }
}

function rate(n: number, d: number) {
  return { n, d, value: d ? n * 100 / d : null }
}

export function summarise(rows: Group[]) {
  let cases = 0, started = 0, active = 0, complete = 0, attended = 0, due = 0
  for (const row of rows) {
    cases += row.cases
    if (row.status !== 'Not started') started += row.cases
    if (row.status === 'Active') active += row.cases
    if (row.status === 'Completed') complete += row.cases
    attended += row.attended
    due += row.due
  }
  return { cases, started, complete, completion: rate(complete, started),
    retention: rate(complete + active, started), followup: rate(attended, due) }
}

export function periods(rows: Group[], year: number, interval: string, cutoff: string) {
  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
  const end = year === Number(cutoff.slice(0, 4)) ? Number(cutoff.slice(5, 7)) : 12
  const annual = interval === 'Annual'
  const step = interval === 'Quarterly' ? 3 : 1
  const first = Math.max(1900, year - 4)
  return Array.from({ length: annual ? year - first + 1 : Math.ceil(end / step) }, (_, i) => {
    const label = annual ? String(first + i) : step === 3 ? 'Q' + (i + 1) : months[i]
    const group = rows.filter(r => annual ? r.year === first + i :
      r.year === year && Math.floor((r.month - 1) / step) === i)
    return { label, cases: summarise(group).cases }
  })
}
