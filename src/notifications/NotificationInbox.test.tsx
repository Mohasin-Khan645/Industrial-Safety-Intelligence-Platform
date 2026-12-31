import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { login, logout, restore } from '../services/auth'
import { factoryA, factoryB, installInboxApi, item, json, page } from './testInboxApi'

const base = '/api/v1/notifications'
let api: ReturnType<typeof installInboxApi>

function mount(path = '/alerts', mode: 'connected' | 'demo' = 'connected') {
  return render(<MemoryRouter initialEntries={[path]}><App mode={mode} /></MemoryRouter>)
}

function click(name: string | RegExp) {
  fireEvent.click(screen.getByRole('button', { name }))
}

function select(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } })
}

beforeEach(async () => {
  api = installInboxApi()
  await login('a@example.test', 'test-password')
})

afterEach(async () => {
  cleanup()
  api.handle = () => undefined
  await logout()
  vi.unstubAllGlobals()
})

describe('connected notification inbox', () => {
  it('loads a page, paginates and resets offset for server-side filters', async () => {
    api.handle = ({ path, query }) => {
      if (path !== base) return
      if (query.get('read') === 'unread') return page([])
      const offset = Number(query.get('offset'))
      return page(offset ? [item('21')] : Array.from({ length: 20 }, (_, i) => item(String(i + 1))), 21, offset)
    }
    mount()
    expect(screen.getByText('Loading notifications…')).toBeTruthy()
    expect(await screen.findByText('1–20 of 21')).toBeTruthy()
    expect(screen.getAllByText('high', { selector: 'span' })).toHaveLength(20)
    click('Next')
    expect(await screen.findByText('Notice 21')).toBeTruthy()
    select('Read status', 'unread')
    expect(await screen.findByText('No notifications match this view.')).toBeTruthy()
    select('Severity', 'critical')
    select('Event type', 'closed')
    await waitFor(() => {
      const last = api.requests.filter(r => r.path === base).at(-1)
      expect(Object.fromEntries(last!.query)).toEqual({
        read: 'unread', severity: 'critical', event_type: 'closed', limit: '20', offset: '0',
      })
      expect(new Headers(last!.init.headers).get('authorization')).toBe('Bearer test-token-user-a')
      expect(last!.init.credentials).toBe('include')
    })
  })

  it('shares one badge count and reloads rows and totals after individual and scoped bulk reads', async () => {
    const rows = [item('one'), item('two'), item('outside', factoryB)]
    api.handle = ({ path, init, query }) => {
      const scope = query.get('factory_id')
      const scoped = rows.filter(row => !scope || row.factory_id === scope)
      if (path === base) return page(scoped)
      if (path === base + '/unread-count') return json({ count: scoped.filter(row => !row.read_at).length })
      if (path === base + '/one/read' && init.method === 'PATCH') {
        rows[0].read_at = '2026-08-02T10:00:00Z'
        return json(rows[0])
      }
      if (path === base + '/read-all' && init.method === 'POST') {
        expect(scope).toBe(factoryA)
        const unread = scoped.filter(row => !row.read_at)
        for (const row of unread) row.read_at = '2026-08-02T10:01:00Z'
        return json({ updated: unread.length })
      }
    }
    mount()
    await screen.findByRole('button', { name: 'Notifications, 3 unread' })
    expect(screen.getByRole('button', { name: 'Alerts' }).getAttribute('aria-description')).toBe('3 unread')
    expect(api.requests.filter(r => r.path.endsWith('/unread-count'))).toHaveLength(1)
    await screen.findByRole('option', { name: 'Factory A' })
    select('Notification factory', factoryA)
    await screen.findByRole('button', { name: 'Notifications, 2 unread' })
    const row = (await screen.findByText('Notice one')).closest('li')!
    fireEvent.click(within(row).getByRole('button', { name: 'Mark as read' }))
    await screen.findByRole('button', { name: 'Notifications, 1 unread' })
    expect(await screen.findByText('Read', { selector: '.badge' })).toBeTruthy()
    click('Mark all in this factory as read')
    expect(await screen.findByText('Marked 1 as read.')).toBeTruthy()
    await screen.findByRole('button', { name: 'Notifications, 0 unread' })
    expect(screen.getByRole('button', { name: 'Alerts' }).hasAttribute('aria-description')).toBe(false)
    select('Notification factory', '')
    await screen.findByRole('button', { name: 'Notifications, 1 unread' })
    expect(await screen.findByText('Notice outside')).toBeTruthy()
  })

  it('loads defaults and saves only the chosen factory preference', async () => {
    let saved = false
    api.handle = ({ path, init, query }) => {
      if (path !== base + '/preferences') return
      const preference = { factory_id: factoryA, in_app_enabled: false, minimum_severity: 'high' }
      if (init.method === 'PUT') {
        expect(JSON.parse(String(init.body))).toEqual(preference)
        saved = true
        return json(preference)
      }
      return json(saved && query.get('factory_id') === factoryA ? [preference] : [])
    }
    mount()
    click('Preferences')
    expect(screen.getByText(/Select a factory to edit/)).toBeTruthy()
    await screen.findByRole('option', { name: 'Factory A' })
    select('Notification factory', factoryA)
    const checkbox = await screen.findByRole('checkbox')
    expect((checkbox as HTMLInputElement).checked).toBe(true)
    fireEvent.click(checkbox)
    select('Minimum severity', 'high')
    click('Save preferences')
    expect(await screen.findByText('Preferences saved.')).toBeTruthy()
    select('Notification factory', factoryB)
    expect((await screen.findByLabelText<HTMLSelectElement>('Minimum severity')).value).toBe('low')
    select('Notification factory', factoryA)
    expect((await screen.findByLabelText<HTMLSelectElement>('Minimum severity')).value).toBe('high')
    expect((screen.getByRole('checkbox') as HTMLInputElement).checked).toBe(false)
  })

  it('reports failures without marking rows read or substituting fixtures, and supports retry', async () => {
    let failed = true
    api.handle = ({ path }) => {
      if (path === base) return failed ? json({ message: 'Inbox unavailable' }, 503) : page([item('retry')])
      if (path.endsWith('/unread-count')) return failed ? json({}, 503) : json({ count: 1 })
      if (path.endsWith('/retry/read')) return json({ message: 'Factory access revoked' }, 404)
      if (path.endsWith('/read-all')) return json({ message: 'Bulk request failed' }, 503)
    }
    mount()
    await screen.findByText('Inbox unavailable')
    expect(screen.queryByRole('listitem')).toBeNull()
    expect(screen.getByText(/Unread count unavailable/)).toBeTruthy()
    failed = false
    click('Retry inbox')
    await screen.findByText('Notice retry')
    click('Mark as read')
    await screen.findByText('Factory access revoked')
    click('Mark all notifications as read')
    await screen.findByText('Bulk request failed')
    expect(screen.getByRole('button', { name: 'Notifications, 1 unread' })).toBeTruthy()
    expect(screen.getByText('Unread', { selector: '.badge' })).toBeTruthy()
  })

  it('honors the route guard and lets an authenticated user open their own inbox without directory permission', async () => {
    api.account.permissions = []
    await restore()
    mount()
    await screen.findByRole('heading', { name: 'Access denied' })
    expect(api.requests.some(r => r.path === base)).toBe(false)
    click(/^Notifications/)
    expect(await screen.findByText('No notifications match this view.')).toBeTruthy()
    expect(api.requests.some(r => r.path === '/api/v1/factories')).toBe(false)
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('keeps the current scope when an older factory response arrives late', async () => {
    let finish: ((response: Response) => void) | undefined
    let finishCount: ((response: Response) => void) | undefined
    api.handle = ({ path, query }) => {
      const oldScope = query.get('factory_id') === factoryA
      if (path === base && oldScope) return new Promise(resolve => { finish = resolve })
      if (path.endsWith('/unread-count') && oldScope) return new Promise(resolve => { finishCount = resolve })
      if (path === base && query.get('factory_id') === factoryB) return page([item('current', factoryB)])
    }
    mount()
    await screen.findByRole('option', { name: 'Factory A' })
    select('Notification factory', factoryA)
    await waitFor(() => expect(finishCount && finish).toBeTypeOf('function'))
    select('Notification factory', factoryB)
    await screen.findByText('Notice current')
    await act(async () => {
      finish!(page([item('obsolete')]))
      finishCount!(json({ count: 31 }))
    })
    expect(screen.queryByText('Notice obsolete')).toBeNull()
    expect(screen.getByRole('button', { name: 'Notifications, 0 unread' })).toBeTruthy()
  })

  it('keeps preference reads and writes honest when factory access fails', async () => {
    let available = false
    api.handle = ({ path, init }) => {
      if (path !== base + '/preferences') return
      if (init.method === 'PUT') return json({ message: 'Factory access denied' }, 403)
      return available ? json([]) : json({ message: 'Preferences unavailable' }, 503)
    }
    mount()
    await screen.findByRole('option', { name: 'Factory A' })
    select('Notification factory', factoryA)
    click('Preferences')
    await screen.findByText('Preferences unavailable')
    expect(screen.queryByRole('checkbox')).toBeNull()
    available = true
    click('Retry preferences')
    await screen.findByRole('checkbox')
    click('Save preferences')
    await screen.findByText('Factory access denied')
    expect(screen.queryByText('Preferences saved.')).toBeNull()
  })

  it('clears previous account state and ignores a late response after switching and logout', async () => {
    let finish: ((response: Response) => void) | undefined
    api.handle = ({ path, query }) => {
      if (path !== base) return
      if (api.account.id === 'user-b') return page([item('B-private')])
      if (query.get('read') === 'unread') return new Promise(resolve => { finish = resolve })
      return page([item('A-private')])
    }
    mount()
    await screen.findByText('Notice A-private')
    select('Read status', 'unread')
    await waitFor(() => expect(finish).toBeTypeOf('function'))
    api.account = { ...api.account, id: 'user-b', full_name: 'Operator B' }
    await act(() => login('b@example.test', 'test-password'))
    expect(await screen.findByText('Notice B-private')).toBeTruthy()
    await act(async () => { finish!(page([item('late-A')])) })
    expect(screen.queryByText('Notice late-A')).toBeNull()
    click('Sign out')
    await screen.findByRole('heading', { name: 'Welcome back' })
    expect(screen.queryByText('Notice B-private')).toBeNull()
    expect(screen.queryByRole('button', { name: /^Notifications/ })).toBeNull()
  })

  it('removes the inbox on notification 401 and failed session refresh', async () => {
    api.handle = ({ path }) => {
      if (path === base || path.endsWith('/auth/refresh')) return json({}, 401)
    }
    mount()
    expect(await screen.findByRole('heading', { name: 'Session expired' })).toBeTruthy()
    expect(screen.queryByLabelText('Inbox controls')).toBeNull()
  })

  it('keeps the demo bell and alert page independent of the notification API', async () => {
    mount('/alerts', 'demo')
    click('Notifications')
    expect(await screen.findByRole('button', { name: 'Open alert centre' })).toBeTruthy()
    expect(api.requests.some(r => r.path.startsWith(base))).toBe(false)
  })
})
