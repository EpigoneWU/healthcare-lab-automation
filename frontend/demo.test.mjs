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
    await page.getByText('1–25 of 60', { exact: true }).waitFor()
    await page.getByText('83.33%').waitFor()
    await page.locator('.recharts-pie-sector').first().waitFor()
    assert.equal(await page.locator('input[type=file]').count(), 0)
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
    await page.screenshot({ path: `dist/${name}.png` })
    await page.locator('#records').getByText('Next').click()
    await page.getByText('26–50 of 60').waitFor()
    await page.getByText('Review invalid records').click()
    await page.getByText('1–10 of 10').waitFor()
    await page.getByLabel('Search records').fill('LAB-0002')
    await page.getByText('1–1 of 1').waitFor()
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
