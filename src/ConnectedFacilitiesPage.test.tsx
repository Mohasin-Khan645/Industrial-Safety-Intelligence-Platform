import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ConnectedFacilitiesPage } from './ConnectedFacilitiesPage'
import { authenticated } from './services/auth'

vi.mock('./services/auth', () => ({ authenticated: vi.fn() }))

describe('connected factory management', () => {
  beforeEach(() => vi.mocked(authenticated).mockReset())

  it('loads the authenticated factory list and submits a factory to the API', async () => {
    vi.mocked(authenticated).mockImplementation(async path => path === '/v1/auth/me'
      ? { permissions: ['factories.manage'], roles: ['super_admin'] }
      : { items: [] })
    render(<ConnectedFacilitiesPage notify={vi.fn()} setFactoryNames={vi.fn()} setWorkspaceFactory={vi.fn()} setZoneRecords={vi.fn()} />)
    expect(await screen.findByText('No accessible facilities are configured.')).toBeTruthy()
    fireEvent.change(screen.getByLabelText(/factory code/i), { target: { value: 'SITE-A' } })
    fireEvent.change(screen.getByLabelText(/factory name/i), { target: { value: 'Site A' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create factory' }))
    await waitFor(() => expect(authenticated).toHaveBeenCalledWith('/v1/factories', {
      method: 'POST',
      body: JSON.stringify({ code: 'SITE-A', name: 'Site A' }),
    }))
  })
})
