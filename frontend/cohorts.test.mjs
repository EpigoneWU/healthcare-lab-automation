import assert from 'node:assert/strict'
import { test } from 'node:test'
import { example, summarise, periods } from './src/cohorts.ts'

test('example is repeatable with independent denominators for visits and courses', () => {
  const { groups } = example()
  assert.deepEqual(groups, example().groups)
  assert.equal(groups.length, 691)
  const summary = summarise(groups.filter(g => g.year === 2025))
  assert.equal(summary.cases, 258)
  assert.equal(summary.started, 237)
  assert.equal(summary.completion.n, 169)
  assert.equal(summary.retention.n, 187)
  assert.equal(summary.followup.d, 263)
  assert.equal(summary.followup.n, 156)
})

test('grouped counts are weighted, missing denominators remain null', () => {
  const base = { year: 2025, month: 3, category: 'Lung', stage: 'II', attended: 0, due: 0 }
  const summary = summarise([
    { ...base, cases: 8, status: 'Completed' },
    { ...base, cases: 2, status: 'Transferred' },
    { ...base, cases: 1, status: 'Not started' },
  ])
  assert.equal(summary.completion.value, 80)
  assert.equal(summary.retention.value, 80)
  assert.equal(summary.followup.value, null)
  assert.equal(summarise([]).completion.value, null)
})

test('periods conserve totals and omit future months', () => {
  const { groups } = example()
  for (const interval of ['Monthly', 'Quarterly', 'Annual']) {
    const bins = periods(groups, 2025, interval, '2025-12-31')
    assert.equal(bins.reduce((n, b) => n + b.cases, 0), interval === 'Annual' ? 691 : 258)
  }
  assert.equal(periods([], 2026, 'Monthly', '2026-05-15').length, 5)
  assert.equal(periods([], 2026, 'Quarterly', '2026-05-15').length, 2)
})
