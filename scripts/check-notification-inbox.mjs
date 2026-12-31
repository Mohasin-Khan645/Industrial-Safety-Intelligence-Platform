import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { request } from 'playwright-core'

async function checkPreferences(page) {
  await page.getByRole('button', { name: 'Factories & zones' }).click()
  await page.getByLabel('factory code').fill('BROWSER')
  await page.getByLabel('factory name').fill('Browser test factory')
  await page.getByRole('button', { name: 'Create factory' }).click()
  await page.getByText('factory created.', { exact: true }).waitFor()
  await page.getByRole('button', { name: 'Notifications, 0 unread' }).click()
  const drawer = page.getByRole('dialog', { name: 'Notification inbox' })
  await drawer.getByText('No notifications match this view.').waitFor()
  const selector = drawer.getByLabel('Notification factory')
  await selector.selectOption({ label: 'Browser test factory' })
  const factory = await selector.inputValue()
  await drawer.getByRole('button', { name: 'Preferences', exact: true }).click()
  await drawer.getByLabel('Minimum severity').selectOption('critical')
  await drawer.getByRole('button', { name: 'Save preferences' }).click()
  await drawer.getByText('Preferences saved.').waitFor()
  await page.keyboard.press('Escape')
  await page.reload()
  await page.getByRole('button', { name: 'Notifications, 0 unread' }).click()
  await selector.selectOption({ label: 'Browser test factory' })
  await drawer.getByRole('button', { name: 'Preferences', exact: true }).click()
  assert.equal(await drawer.getByLabel('Minimum severity').inputValue(), 'critical')
  await page.keyboard.press('Escape')
  return factory
}

async function createTestActivity(actor, credentials, factory, member) {
  const login = await actor.post('auth/login', { data: credentials })
  assert.equal(login.status(), 200)
  const { access_token } = await login.json()
  async function create(path, data) {
    const response = await actor.post(path, { data, headers: { Authorization: 'Bearer ' + access_token } })
    assert.ok(response.ok(), path + ' returned ' + response.status())
    return response.json()
  }
  await create('factories/' + factory + '/members', { user_id: member })
  const building = await create('factories/' + factory + '/buildings', { code: 'B', name: 'Test building' })
  const floor = await create('buildings/' + building.id + '/floors', { code: 'F', name: 'Test floor' })
  const zone = await create('floors/' + floor.id + '/zones', { code: 'Z', name: 'Test zone' })
  for (const title of ['Browser incident one', 'Browser incident two']) {
    await create('incidents', {
      title, zone_id: zone.id, category: 'browser test', severity: 'high',
      occurred_at: new Date().toISOString(),
    })
  }
}

// Only called by test-auth-browser on its newly migrated, disposable PostgreSQL container.
export async function checkNotificationInbox({ page, browser, site, credentials }) {
  const factory = await checkPreferences(page)
  const actor = await request.newContext({ baseURL: site + '/api/v1/', extraHTTPHeaders: { 'X-ORAF-CSRF': '1' } })
  const recipient = await browser.newContext({ viewport: { width: 390, height: 844 } })
  try {
    const mobile = await recipient.newPage()
    await mobile.goto(site + '/register')
    await mobile.getByLabel('Full name').fill('Inbox recipient')
    await mobile.getByLabel('Work email').fill(randomUUID() + '@example.org')
    await mobile.getByLabel('Password', { exact: true }).fill(randomUUID())
    const registration = mobile.waitForResponse(response => response.url().endsWith('/auth/register'))
    await mobile.getByRole('button', { name: 'Create account', exact: true }).click()
    const { id } = await (await registration).json()
    await mobile.getByRole('heading', { name: 'Command center' }).waitFor()
    await createTestActivity(actor, credentials, factory, id)
    await mobile.getByRole('button', { name: /^Notifications/ }).click()
    const inbox = mobile.getByRole('dialog', { name: 'Notification inbox' })
    await inbox.getByText('2 unread', { exact: true }).waitFor()
    await inbox.getByRole('button', { name: 'Mark as read', exact: true }).first().click()
    await inbox.getByText('1 unread', { exact: true }).waitFor()
    await inbox.getByLabel('Notification factory').selectOption(factory)
    await inbox.getByRole('button', { name: 'Mark all in this factory as read' }).click()
    await inbox.getByText('Marked 1 as read.').waitFor()
    await inbox.getByText('0 unread', { exact: true }).waitFor()
    assert.equal(await mobile.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
    await mobile.reload()
    await mobile.getByRole('button', { name: 'Notifications, 0 unread' }).click()
    await inbox.getByLabel('Read status').selectOption('read')
    await inbox.getByRole('heading', { name: 'Browser incident one' }).waitFor()
    await inbox.getByRole('heading', { name: 'Browser incident two' }).waitFor()
    console.log('PASS factory preferences after reload, mobile inbox, generated notifications, scoped reads and persisted badges')
  } finally {
    await recipient.close()
    await actor.dispose()
  }
}
