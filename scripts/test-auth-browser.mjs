// End-to-end against a dedicated database, real Uvicorn, Vite and a clean browser profile.
import assert from 'node:assert/strict'
import { execFileSync, spawn } from 'node:child_process'
import { randomBytes, randomUUID } from 'node:crypto'
import { mkdtemp, rm } from 'node:fs/promises'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { resolve } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { chromium } from 'playwright-core'
import { checkNotificationInbox } from './check-notification-inbox.mjs'
import { createServer as createViteServer } from 'vite'

const backend = resolve('backend')
const python = resolve(
  backend,
  process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python',
)
const secret = () => randomBytes(32).toString('hex')
const env = {
  ...process.env,
  POSTGRES_PASSWORD: secret(),
  ORAF_JWT_SIGNING_KEY: secret(),
  ORAF_ENVIRONMENT: 'testing',
}
const docker = (...args) =>
  execFileSync('docker', args, { env, encoding: 'utf8', windowsHide: true }).trim()
async function port() {
  const server = createServer()
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve))
  const value = server.address().port
  await new Promise((resolve) => server.close(resolve))
  return value
}
async function waitFor(name, check) {
  for (let i = 0; i < 100; i++) {
    for (const { child, command, diagnostics } of children) {
      if (child.exitCode !== null) {
        throw new Error(command + ' exited during startup: ' + diagnostics.join('').slice(-1600))
      }
    }
    try {
      if (await check()) return
    } catch {
      /* service is starting */
    }
    await delay(300)
  }
  throw new Error('Timed out waiting for ' + name)
}
const children = []
function start(command, args, cwd) {
  const child = spawn(command, args, {
    cwd,
    env,
    windowsHide: true,
    stdio: ['ignore', 'ignore', 'pipe'],
  })
  const diagnostics = []
  child.stderr.on('data', (data) => {
    diagnostics.push(
      data
        .toString()
        .replaceAll(env.POSTGRES_PASSWORD, '[redacted]')
        .replaceAll(env.ORAF_JWT_SIGNING_KEY, '[redacted]'),
    )
    if (diagnostics.length > 8) diagnostics.shift()
  })
  children.push({ child, command, diagnostics })
}
let browser
let vite
let cacheDir
const db = docker(
  'run',
  '--rm',
  '-d',
  '--tmpfs',
  '/var/lib/postgresql/data',
  '-p',
  '127.0.0.1::5432',
  '-e',
  'POSTGRES_PASSWORD',
  'postgres:17-bookworm',
)
try {
  const apiPort = await port()
  const uiPort = await port()
  const site = 'http://127.0.0.1:' + uiPort
  const api = 'http://127.0.0.1:' + apiPort
  const pgPort = docker('port', db, '5432/tcp').split(':').at(-1)
  Object.assign(env, {
    ORAF_HOST: '127.0.0.1',
    ORAF_PORT: String(apiPort),
    ORAF_CORS_ORIGINS: JSON.stringify([site]),
    ORAF_DATABASE_URL:
      'postgresql+asyncpg://postgres:' +
      env.POSTGRES_PASSWORD +
      '@127.0.0.1:' +
      pgPort +
      '/postgres',
    VITE_DEMO_MODE: 'false',
    VITE_API_BASE_URL: api + '/api',
  })
  await waitFor('PostgreSQL', () =>
    docker('exec', db, 'pg_isready', '-h', '127.0.0.1', '-U', 'postgres').includes(
      'accepting connections',
    ),
  )
  execFileSync(python, ['-m', 'alembic', 'upgrade', 'head'], {
    cwd: backend,
    env,
    windowsHide: true,
  })
  start(python, ['-m', 'app.main'], backend)
  process.env.VITE_DEMO_MODE = 'false'
  const sameOrigin = process.env.ORAF_TEST_SAME_ORIGIN === '1'
  process.env.ORAF_DEV_API_ORIGIN = api
  process.env.VITE_API_BASE_URL = sameOrigin ? '/api' : api + '/api'
  cacheDir = await mkdtemp(resolve(tmpdir(), 'oraf-auth-vite-'))
  vite = await createViteServer({
    cacheDir,
    server: { host: '127.0.0.1', port: uiPort, strictPort: true },
  })
  await vite.listen()
  await waitFor('FastAPI', async () => (await fetch(api + '/health/ready')).ok)
  await waitFor('Vite', async () => (await fetch(site)).ok)
  browser = await chromium.launch(
    process.env.ORAF_BROWSER_PATH
      ? { executablePath: process.env.ORAF_BROWSER_PATH }
      : { channel: 'chrome' },
  )
  const context = await browser.newContext()
  const page = await context.newPage()
  const errors = []
  page.on('pageerror', (error) => errors.push(error.name))
  const password = secret()
  const email = randomUUID() + '@example.org'
  await page.goto(site + '/profile')
  await page.waitForURL('**/login')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Full name').fill('Browser Test')
  await page.getByLabel('Work email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Create account', exact: true }).click()
  await page.getByRole('heading', { name: 'Command center' }).waitFor()
  assert.equal(await page.getByRole('button', { name: 'Users & permissions' }).count(), 0)
  await page.goto(site + '/users')
  await page.getByRole('heading', { name: 'Access denied' }).waitFor()
  await page.goto(site + '/profile')
  await page.getByLabel('Full name').fill('Updated Browser Name')
  await page.getByRole('button', { name: 'Save profile' }).click()
  await page.getByText('Profile saved.').waitFor()
  await page.reload()
  await page.getByRole('heading', { name: 'My profile' }).waitFor()
  assert.equal(await page.getByLabel('Full name').inputValue(), 'Updated Browser Name')
  assert.equal(await page.evaluate(() => document.cookie.includes('oraf_refresh')), false)
  const stored = await page.evaluate(() =>
    Object.keys(localStorage).concat(Object.keys(sessionStorage)),
  )
  assert.ok(stored.every((key) => ['oraf.theme', 'oraf.sidebar'].includes(key)))
  const second = await context.newPage()
  await second.goto(site + '/profile')
  await second.getByRole('heading', { name: 'My profile' }).waitFor()
  await page.getByRole('button', { name: 'Sign out', exact: true }).click()
  await Promise.all([page.waitForURL('**/login'), second.waitForURL('**/login')])
  await page.getByLabel('Work email').fill(email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await page.getByRole('heading', { name: 'Command center' }).waitFor()
  await page.getByRole('button', { name: 'My profile', exact: true }).click()
  await page.getByLabel('Current password').fill(password)
  await page.getByLabel('New password (15–128 characters)').fill(secret())
  await page.getByRole('button', { name: 'Change password and sign out' }).click()
  await page.waitForURL('**/login')
  const adminPassword = secret()
  const adminEmail = randomUUID() + '@example.org'
  const bootstrap = [
    'import asyncio, os',
    'from app.auth.bootstrap import bootstrap',
    'from app.core.config import Settings',
    'from app.schemas.auth import Register',
    'data = Register(email=os.environ["TEST_ADMIN_EMAIL"], password=os.environ["TEST_ADMIN_PASSWORD"], full_name="Browser Admin")',
    'asyncio.run(bootstrap(Settings(), data))',
  ].join('\n')
  execFileSync(python, ['-c', bootstrap], {
    cwd: backend,
    windowsHide: true,
    env: { ...env, TEST_ADMIN_EMAIL: adminEmail, TEST_ADMIN_PASSWORD: adminPassword },
  })
  await page.getByLabel('Work email').fill(adminEmail)
  await page.getByLabel('Password', { exact: true }).fill(adminPassword)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await page.getByRole('button', { name: 'Users & permissions', exact: true }).click()
  const roles = page.locator('details')
  await roles.filter({ hasText: 'super admin' }).locator('summary').click()
  await page.getByText('users.deactivate', { exact: true }).waitFor()
  assert.equal(await roles.count(), 6)
  if (sameOrigin) {
    await checkNotificationInbox({
      page, browser, site, credentials: { email: adminEmail, password: adminPassword },
    })
  }
  // Expire sessions on the disposable test server and exercise the normal protected request path.
  docker(
    'exec',
    db,
    'psql',
    '-U',
    'postgres',
    '-v',
    'ON_ERROR_STOP=1',
    '-c',
    'UPDATE refresh_sessions SET expires_at = CURRENT_TIMESTAMP',
  )
  await page.getByRole('button', { name: 'My profile', exact: true }).click()
  await page.getByRole('button', { name: 'Save profile', exact: true }).click()
  await page.waitForURL('**/session-expired')
  await page.getByRole('heading', { name: 'Session expired' }).waitFor()
  assert.deepEqual(errors, [])
  console.log(
    'PASS registration, login, Viewer denial, profile save, refresh after reload, browser storage, cross-tab logout, password change, Super Admin role catalog and session expiry',
  )
} finally {
  try {
    await browser?.close()
  } finally {
    try {
      await vite?.close()
      if (cacheDir) await rm(cacheDir, { recursive: true, force: true })
    } finally {
      for (const { child } of children) child.kill()
      docker('stop', db)
    }
  }
}
