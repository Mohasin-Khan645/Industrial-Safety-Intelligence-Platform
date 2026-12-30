import React from 'react'
import { renderToString } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { createServer } from 'vite'

// This route smoke checks the demo shell. Connected routing is covered by
// App.connected.test.tsx with the authenticated API mocked explicitly.
process.env.VITE_DEMO_MODE = 'true'

const storage = new Map([['oraf.demoRole', JSON.stringify('ADMIN')]])
globalThis.localStorage = {
  getItem: key => storage.get(key) ?? null,
  setItem: (key, value) => storage.set(key, String(value)),
  removeItem: key => storage.delete(key),
  clear: () => storage.clear(),
  key: index => [...storage.keys()][index] ?? null,
  get length() { return storage.size },
}

const routeChecks = [
  ['/', 'Command center'],
  ['/monitoring', 'Live monitoring'],
  ['/detections', 'Detection events'],
  ['/incidents', 'Incident management'],
  ['/alerts', 'Alert centre'],
  ['/cameras', 'Camera management'],
  ['/facilities', 'Factories & zones'],
  ['/analytics', 'Analytics & reports'],
  ['/evidence', 'Evidence library'],
  ['/models', 'AI model management'],
  ['/users', 'Users & permissions'],
  ['/audit', 'Activity trail'],
  ['/health', 'System health'],
  ['/settings', 'Settings'],
  ['/profile', 'My profile'],
  ['/login', 'Welcome back'],
  ['/forgot-password', 'Reset your password'],
  ['/reset-password', 'Choose a new password'],
  ['/access-denied', 'Access denied'],
  ['/session-expired', 'Session expired'],
  ['/route-that-does-not-exist', 'This workspace location is unavailable.'],
]
const actionChecks = new Map([
  ['/monitoring', 'DEMO STILL'],
  ['/detections', 'Verify'],
  ['/incidents', 'Create incident'],
  ['/alerts', 'Acknowledge'],
  ['/cameras', 'Register camera'],
  ['/facilities', 'Create zone'],
  ['/analytics', 'Export CSV'],
  ['/evidence', 'Add evidence'],
  ['/models', 'Activate selected record'],
  ['/users', 'Add user'],
  ['/audit', 'Export CSV'],
  ['/health', 'Refresh status'],
  ['/settings', 'Save changes'],
  ['/profile', 'Save profile'],
  ['/login', 'Continue to workspace'],
  ['/forgot-password', 'Send recovery link'],
  ['/reset-password', 'Update password'],
])

const server = await createServer({ configFile: './vite.config.ts', server: { middlewareMode: true }, appType: 'custom' })
try {
  const { default: App } = await server.ssrLoadModule('/src/App.tsx')
  const failures = []
  for (const [path, expected] of routeChecks) {
    try {
      const html = renderToString(React.createElement(MemoryRouter, { initialEntries: [path] }, React.createElement(App)))
      const plainText = html.replace(/<[^>]+>/g, ' ').replaceAll('&amp;', '&').replace(/\s+/g, ' ')
      if (!plainText.includes(expected)) failures.push(`${path}: expected heading text "${expected}"`)
      else if (actionChecks.has(path) && !plainText.includes(actionChecks.get(path))) failures.push(`${path}: expected visible action "${actionChecks.get(path)}"`)
      else process.stdout.write(`PASS ${path}${actionChecks.has(path) ? ' · primary action present' : ''}\n`)
    } catch (error) {
      failures.push(`${path}: ${error instanceof Error ? error.message : String(error)}`)
    }
  }
  storage.set('oraf.demoRole', JSON.stringify('SAFETY_OFFICER'))
  const restrictedHtml = renderToString(React.createElement(MemoryRouter, { initialEntries: ['/users'] }, React.createElement(App)))
  if (restrictedHtml.includes('ROLE PERMISSION PREVIEW')) process.stdout.write('PASS /users permission guard\n')
  else failures.push(`/users permission guard: expected a role-aware denial; rendered ${restrictedHtml.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').slice(0, 220)}`)
  if (failures.length) {
    process.stderr.write(`\n${failures.length} route smoke check(s) failed:\n${failures.map(item => `- ${item}`).join('\n')}\n`)
    process.exitCode = 1
  }
} finally {
  await server.close()
}
