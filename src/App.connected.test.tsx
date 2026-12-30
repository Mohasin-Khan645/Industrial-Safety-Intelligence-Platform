import { render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import App from './App'
import type { Account } from './services/auth'

const session = vi.hoisted(() => ({
  current: null as { status: string; user?: Account } | null,
  listeners: new Set<() => void>(),
}))

vi.mock('./services/auth', () => ({
  authenticated: vi.fn(async (path: string) => {
    if (path === '/v1/auth/me') return account
    return { items: [], total: 0, limit: 100, offset: 0 }
  }),
  snapshot: () => session.current,
  subscribe: (listener: () => void) => { session.listeners.add(listener); return () => session.listeners.delete(listener) },
  restore: vi.fn(),
  register: vi.fn(),
  login: vi.fn(),
  logout: vi.fn(),
  updateProfile: vi.fn(),
  changePassword: vi.fn(),
}))

const account: Account = {
  id: 'connected-user', full_name: 'Connected Operator', email: 'operator@example.test',
  status: 'active', email_verified: true, roles: ['super_admin'],
  permissions: ['factories.read', 'buildings.read', 'floors.read', 'zones.read', 'cameras.read', 'cameras.manage'],
}

describe('App mode-aware routing', () => {
  beforeEach(() => {
    localStorage.clear()
    session.current = { status: 'active', user: account }
  })

  it('routes authenticated facilities into the connected facility component', async () => {
    render(<MemoryRouter initialEntries={['/facilities']}><App mode="connected" /></MemoryRouter>)
    expect(await screen.findByRole('heading', { name: 'Factories & zones' })).toBeTruthy()
    expect(await screen.findByText('No accessible facilities are configured.')).toBeTruthy()
  })

  it('routes authenticated cameras into the API-backed inventory', async () => {
    render(<MemoryRouter initialEntries={['/cameras']}><App mode="connected" /></MemoryRouter>)
    expect(await screen.findByRole('heading', { name: 'Camera management' })).toBeTruthy()
    expect(await screen.findByText('No cameras found')).toBeTruthy()
  })

  it('redirects an unauthenticated deep link to sign in', async () => {
    session.current = { status: 'signed-out' }
    render(<MemoryRouter initialEntries={['/cameras']}><App mode="connected" /></MemoryRouter>)
    expect(await screen.findByRole('heading', { name: 'Welcome back' })).toBeTruthy()
  })

  it('keeps demo routes on demo pages and fixtures', async () => {
    render(<MemoryRouter initialEntries={['/']}><App mode="demo" /></MemoryRouter>)
    expect(await screen.findByRole('heading', { name: 'Command center' })).toBeTruthy()
    expect(screen.getByText(/Demonstration data/)).toBeTruthy()
  })
})
