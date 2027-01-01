import assert from 'node:assert/strict'
import { pathToFileURL } from 'node:url'
import { chromium } from 'playwright-core'
import { preview } from 'vite'

const server = await preview({ preview: { host: '127.0.0.1', port: 4173, strictPort: true } })
const browser = await chromium.launch({ channel: 'chrome' })
try {
  for (const [name, width, height] of [['desktop', 1440, 980], ['mobile', 390, 844]]) {
    const page = await browser.newPage({ viewport: { width, height } })
    const requests = []
    const errors = []
    page.on('request', r => { if (r.url().includes('/api/')) requests.push(r.url()) })
    page.on('pageerror', error => errors.push(error.message))
    await page.goto(name === 'desktop' ? 'http://127.0.0.1:4173/?demo=1' :
      pathToFileURL('dist/Healthcare-Lab-Demo.html').href)
    const bar = page.locator('.topbar')
    const toggle = page.getByRole('button', { name: 'Toggle navigation' })
    async function visit(id) {
      if (width < 901) await toggle.click()
      await page.locator('#sidebar a[title][href="#' + id + '"]').click()
      await page.locator('#' + id).waitFor()
      assert.equal(await page.locator('.dashboard > div:visible').count(), 1)
    }
    await page.getByText('83.33%').waitFor()
    await page.locator('.recharts-pie-sector').first().waitFor()
    assert.equal(await page.locator('input[type=file]').count(), 0)
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
    await page.screenshot({ path: `dist/${name}.png` })
    if (width > 900) {
      const rail = page.locator('#sidebar')
      const initial = await rail.boundingBox()
      await toggle.click()
      await page.locator('html.lab-compact').waitFor()
      assert.ok((await rail.boundingBox()).width < initial.width)
      await toggle.click()
    }
    const theme = page.getByRole('button', { name: 'Dark mode' })
    await theme.click()
    await page.locator('html.lab-dark').waitFor()
    await theme.click()
    await visit('insights')
    const insights = page.locator('#insights')
    assert.ok((await insights.boundingBox()).y >= (await bar.boundingBox()).height - 1)
    await insights.getByText(/258 cases matched/).waitFor()
    await insights.getByLabel('Insight category').selectOption('Lung')
    await insights.getByLabel('Insight stage').selectOption('III')
    await insights.getByLabel('Insight treatment').selectOption('Completed')
    await insights.getByText(/^1 case matched/).waitFor()
    await insights.getByLabel('Trend interval').selectOption('Quarterly')
    await insights.getByText(/Peak: Q1/).waitFor()
    await insights.getByLabel('Trend interval').selectOption('Annual')
    await insights.getByText(/Up to five years/).waitFor()
    await insights.getByRole('button', { name: 'Clear filters' }).click()
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
    assert.equal((await bar.boundingBox()).y, 0)
    await visit('records')
    await page.getByText('1–25 of 60', { exact: true }).waitFor()
    assert.ok((await page.locator('#records').boundingBox()).y >= (await bar.boundingBox()).height - 1)
    await page.locator('#records').getByText('Next').click()
    await page.getByText('26–50 of 60').waitFor()
    await visit('overview')
    await page.getByText('Review invalid records').click()
    await page.getByText('1–10 of 10').waitFor()
    await page.getByLabel('Search records').fill('LAB-0002')
    await page.getByText('1–1 of 1').waitFor()
    await visit('overview')
    await bar.getByLabel('Find laboratory records').fill('LAB-0002')
    await bar.getByRole('button', { name: 'Submit search' }).click()
    await page.locator('#records').waitFor()
    assert.equal(await page.getByLabel('Record status').inputValue(), 'all')
    await page.goBack()
    await page.locator('#overview').waitFor()
    await visit('activity')
    await page.getByLabel('Activity view').selectOption('audit')
    await page.getByText(/58 duplicates/).waitFor()
    assert.deepEqual(requests, [])
    assert.deepEqual(errors, [])
    await page.close()
  }
} finally {
  await browser.close()
  await server.close()
}
