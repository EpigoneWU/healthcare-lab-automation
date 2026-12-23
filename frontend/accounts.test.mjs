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
  await page.getByLabel('New username').fill('reader')
  await page.getByLabel('New password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Create account' }).click()
  await page.getByText('Account created.').waitFor()
  await page.getByLabel('Role for reader').waitFor()
  await page.getByRole('button', { name: 'Sign out' }).click()
  await login('reader', password)
  await page.getByText('reader · viewer').waitFor()
  assert.equal(await page.locator('#accounts, #activity, input[type=file], .controls button').count(), 0)
  await page.getByRole('button', { name: 'Sign out' }).click()
  await page.getByRole('button', { name: 'Sign in' }).waitFor()
} finally {
  await browser.close()
}
