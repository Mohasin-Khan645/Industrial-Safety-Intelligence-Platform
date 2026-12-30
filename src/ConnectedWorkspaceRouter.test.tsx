import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, useLocation } from 'react-router-dom'
import { AccountGate } from './account'
import { ConnectedWorkspaceRouter } from './ConnectedWorkspaceRouter'
import type { Account } from './services/auth'
import { authenticated } from './services/auth'

const authState = vi.hoisted(() => ({
  current: null as { status: string; user?: Account } | null,
  listeners: new Set<() => void>(),
}))

vi.mock('./services/auth', () => ({
  authenticated: vi.fn(),
  snapshot: () => authState.current,
  subscribe: (listener: () => void) => { authState.listeners.add(listener); return () => authState.listeners.delete(listener) },
  restore: vi.fn(),
  register: vi.fn(),
  login: vi.fn(),
  logout: vi.fn(),
  updateProfile: vi.fn(),
  changePassword: vi.fn(),
}))

const admin: Account = {
  id: 'user-1', full_name: 'Connected Operator', email: 'operator@example.test', status: 'active',
  email_verified: true, roles: ['super_admin'],
  permissions: ['factories.read', 'factories.manage', 'buildings.read', 'floors.read', 'zones.read', 'zones.manage', 'cameras.read', 'cameras.manage', 'detections.read', 'incidents.read', 'incidents.manage', 'analytics.read', 'evidence.read', 'alerts.read', 'users.read', 'audit.read', 'settings.manage'],
}

function AuthenticatedRoute() {
  const location = useLocation()
  return <AccountGate>{user => <ConnectedWorkspaceRouter
    account={user}
    path={location.pathname}
    search={location.search}
    navigate={vi.fn()}
    notify={vi.fn()}
    setFactory={vi.fn()}
    setFactoryNames={vi.fn()}
    setZoneRecords={vi.fn()}
  />}</AccountGate>
}

function renderRoute(path: string) {
  return render(<MemoryRouter initialEntries={[path]}><AuthenticatedRoute /></MemoryRouter>)
}

describe('authenticated connected workspace routing', () => {
  beforeEach(() => {
    authState.current = { status: 'active', user: admin }
    vi.mocked(authenticated).mockReset().mockImplementation(async path => {
      const url = String(path ?? '')
      if (url === '/v1/auth/me') return admin
      if (url === '/v1/auth/roles') return { super_admin: ['factories.read', 'cameras.read'] }
      return { items: [], total: 0, limit: 100, offset: 0 }
    })
  })

  it('renders authenticated facilities from the API with an honest empty state', async () => {
    renderRoute('/facilities')
    expect(await screen.findByRole('heading', { name: 'Factories & zones' })).toBeTruthy()
    expect(await screen.findByText('No accessible facilities are configured.')).toBeTruthy()
    expect(authenticated).toHaveBeenCalledWith('/v1/factories?limit=100')
    expect(screen.queryByText('North Assembly')).toBeNull()
  })

  it('renders authenticated cameras from the API without fixture rows', async () => {
    renderRoute('/cameras')
    expect(await screen.findByRole('heading', { name: 'Camera management' })).toBeTruthy()
    expect(await screen.findByText('No cameras found')).toBeTruthy()
    expect(vi.mocked(authenticated).mock.calls.some(([path]) => String(path).startsWith('/v1/cameras?'))).toBe(true)
    expect(screen.queryByText('Assembly East')).toBeNull()
  })

  it('shows an explicit loading state while the connected facility API is pending', () => {
    vi.mocked(authenticated).mockImplementation(path => path === '/v1/factories?limit=100'
      ? new Promise(() => undefined)
      : Promise.resolve(admin))
    renderRoute('/facilities')
    expect(screen.getByText('Loading the facility hierarchy…')).toBeTruthy()
  })

  it('retains the live role catalog on the users and permissions route', async () => {
    renderRoute('/users')
    expect(await screen.findByRole('heading', { name: 'Users & permissions' })).toBeTruthy()
    expect(await screen.findByText(/super admin/)).toBeTruthy()
    expect(vi.mocked(authenticated).mock.calls.some(([path]) => path === '/v1/auth/roles')).toBe(true)
  })

  it('shows access denied for a route outside the account permission set', async () => {
    authState.current = { status: 'active', user: { ...admin, roles: ['viewer'], permissions: ['cameras.read'] } }
    renderRoute('/incidents')
    expect(await screen.findByRole('heading', { name: 'Access denied' })).toBeTruthy()
    expect(authenticated).not.toHaveBeenCalledWith(expect.stringContaining('/v1/incidents'))
  })

  it('shows integration pending without connected-mode demo fixtures for unsupported modules', async () => {
    renderRoute('/')
    expect(await screen.findByRole('heading', { name: 'Command center' })).toBeTruthy()
    expect(screen.getByText('No operational records are shown')).toBeTruthy()
    expect(screen.getByText(/does not substitute demonstration metrics/)).toBeTruthy()
    expect(screen.queryByText('North Assembly')).toBeNull()
  })

  it('offers retry after a connected API failure', async () => {
    vi.mocked(authenticated)
      .mockRejectedValueOnce(new Error('API temporarily unavailable'))
      .mockImplementation(async path => path === '/v1/auth/me'
        ? admin
        : { items: [], total: 0, limit: 100, offset: 0 })
    renderRoute('/facilities')
    expect((await screen.findByRole('alert')).textContent).toContain('API temporarily unavailable')
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('No accessible facilities are configured.')).toBeTruthy()
  })

  it('sends unauthenticated deep links to sign in', async () => {
    authState.current = { status: 'signed-out' }
    renderRoute('/cameras')
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Welcome back' })).toBeTruthy())
  })
})
