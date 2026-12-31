import { vi } from 'vitest'
import type { Account } from '../services/auth'
import type { InboxItem } from '../services/notifications'

export const factoryA = '00000000-0000-4000-8000-00000000000a'
export const factoryB = '00000000-0000-4000-8000-00000000000b'

export function item(id: string, factory = factoryA): InboxItem {
  return {
    id, factory_id: factory, title: 'Notice ' + id, message: 'Investigation updated',
    alert_id: 'test-alert', event_id: 'test-event', event_type: 'escalated',
    metadata_json: { severity: 'high' }, created_at: '2026-08-01T10:00:00Z', read_at: null,
  }
}

export function json(body: unknown, status = 200) {
  return Response.json(body, { status })
}

export function page(items: InboxItem[], total = items.length, offset = 0) {
  return json({ items, total, offset, limit: 20 })
}

type Request = {
  path: string
  query: URLSearchParams
  init: RequestInit
}
type Handler = (request: Request) => Response | Promise<Response> | undefined

export function installInboxApi() {
  const account: Account = {
    id: 'user-a', full_name: 'Operator A', email: 'a@example.test', status: 'active',
    roles: ['operator'], permissions: ['alerts.read', 'factories.read'], email_verified: true,
  }
  const api = {
    account,
    handle: (() => undefined) as Handler,
    requests: [] as Request[],
  }
  vi.stubGlobal('fetch', async (url: string, init: RequestInit) => {
    const target = new URL(url, 'http://localhost')
    const request = { path: target.pathname, query: target.searchParams, init }
    api.requests.push(request)
    const response = api.handle(request)
    if (response) return response
    switch (request.path) {
      case '/api/v1/auth/login':
      case '/api/v1/auth/refresh':
        return json({ access_token: 'test-token-' + api.account.id, expires_in: 3600 })
      case '/api/v1/auth/me':
        return json(api.account)
      case '/api/v1/auth/logout':
        return new Response(null, { status: 204 })
      case '/api/v1/factories':
        return json({
          items: [{ id: factoryA, name: 'Factory A' }, { id: factoryB, name: 'Factory B' }],
          total: 2, offset: 0, limit: 100,
        })
      case '/api/v1/notifications/unread-count':
        return json({ count: 0 })
      case '/api/v1/notifications':
        return page([])
      default:
        return json({ message: 'Unexpected request to ' + request.path }, 500)
    }
  })
  return api
}
