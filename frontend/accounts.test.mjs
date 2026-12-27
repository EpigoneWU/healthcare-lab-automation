import assert from 'node:assert/strict'
import { randomBytes } from 'node:crypto'
import { chromium } from 'playwright-core'

const browser = await chromium.launch({ channel: 'chrome' })
try {
  const page = await browser.newPage()
  const password = randomBytes(24).toString('hex')
  await page.goto('http://127.0.0.1:18971/')
  async function login(username, secret) {
    await page.getByLabel('Username', { exact: true }).fill(username)
    await page.getByLabel('Password', { exact: true }).fill(secret)
    await page.getByRole('button', { name: 'Sign in' }).click()
    await page.getByText('Lab data quality', { exact: true }).waitFor()
  }
  await login('owner', process.env.TEST_ADMIN_PASSWORD)
  await page.locator('input[type=file]').setInputFiles({
    name: 'review.csv', mimeType: 'text/csv',
    buffer: Buffer.from('source_id,patient_id,test_code,result,unit\nTEST-1,P1,GLUCOSE,pending,mg/dL\nTEST-2,P1,GLUCOSE,82,mg/dL\n'),
  })
  await page.getByRole('button', { name: 'Upload & Validate' }).click()
  const review = page.locator('.revision')
  async function step(name, stage) {
    await review.getByLabel('Reason for this step').fill('Synthetic fixture check')
    await review.getByRole('button', { name, exact: true }).click()
    if (stage) await review.locator('h3').filter({ hasText: stage }).waitFor()
  }
  await step('Start review', 'Under review')
  await review.getByLabel('Result').fill('75')
  await step('Save correction', 'Corrected')
  await step('Revalidate', 'Revalidated')
  await step('Approve changes')
  await review.waitFor({ state: 'detached' })
  await page.getByLabel('Review stage').selectOption('true')
  await review.locator('h3').filter({ hasText: 'Approved' }).waitFor()
  await review.locator('summary').click()
  await review.getByText('Result: pending → 75').waitFor()
  const patients = page.locator('#patients')
  await patients.locator('.patient-row').click()
  await patients.getByText('Patient timeline', { exact: true }).waitFor()
  await patients.locator('.recharts-line-curve').waitFor({ state: 'attached' })
  await patients.getByText(/Correction approved/).waitFor()
  assert.equal(await patients.locator('.lab-event').count(), 2)
  await patients.getByLabel('Synthetic alias').fill('Demo Pilot')
  await patients.getByLabel('Birth year').fill('1990')
  await patients.getByRole('button', { name: 'Save profile' }).click()
  await patients.locator('.patient-row').filter({ hasText: 'Demo Pilot' }).waitFor()
  await patients.getByLabel('Find patient').fill('absent')
  await patients.getByText('No matching patients.').waitFor()
  await patients.getByLabel('Find patient').fill('Pilot')
  await patients.locator('.patient-row').waitFor()
  await page.getByLabel('New username').fill('reader')
  await page.getByLabel('New password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Create account' }).click()
  await page.getByText('Account created.').waitFor()
  await page.getByLabel('Role for reader').waitFor()
  await page.getByRole('button', { name: 'Sign out' }).click()
  await login('reader', password)
  await page.getByText('reader · viewer').waitFor()
  assert.equal(await page.locator('#accounts, #activity, #patients, .revision, input[type=file], .controls button').count(), 0)
  await page.getByRole('button', { name: 'Sign out' }).click()
  await page.getByRole('button', { name: 'Sign in' }).waitFor()
} finally {
  await browser.close()
}
