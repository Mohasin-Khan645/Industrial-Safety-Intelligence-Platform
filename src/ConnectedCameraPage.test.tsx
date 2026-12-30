import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ConnectedCameraPage } from './ConnectedCameraPage'
import { authenticated } from './services/auth'

vi.mock('./services/auth', () => ({ authenticated: vi.fn() }))

const camera = {
  id: 'camera-uuid',
  code: 'CAM-1',
  name: 'Loading bay',
  description: null,
  camera_type: 'fixed',
  manufacturer: null,
  model_name: null,
  serial_number: null,
  factory_id: 'factory-uuid',
  zone_id: 'zone-uuid',
  connection_protocol: null,
  operational_status: 'active',
  connectivity_status: 'unknown',
  enabled: true,
  installed_at: null,
  last_connectivity_check_at: null,
} as const

describe('connected camera management', () => {
  beforeEach(() => vi.mocked(authenticated).mockReset())

  it('keeps connectivity unknown and hides management actions from a viewer', async () => {
    vi.mocked(authenticated).mockImplementation(async path => {
      const requestPath = String(path ?? '')
      if (requestPath === '/v1/auth/me') return { permissions: ['cameras.read'] }
      if (requestPath.startsWith('/v1/cameras?')) return { items: [camera], total: 1, limit: 25, offset: 0 }
      if (requestPath === '/v1/factories?limit=100') return { items: [] }
      return { items: [] }
    })
    render(<ConnectedCameraPage notify={vi.fn()} />)
    const row = await screen.findByRole('row', { name: /CAM-1 Loading bay/ })
    expect(row.textContent).toContain('unknown')
    expect(row.textContent).toContain('Not checked')
    expect(screen.getByRole('button', { name: 'Register camera' })).toHaveProperty('disabled', true)
    fireEvent.click(screen.getByRole('button', { name: 'Details' }))
    expect(await screen.findByText('Live stream unavailable')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Configure connection' })).toBeNull()
  })

  it('registers camera metadata through the authenticated API', async () => {
    vi.mocked(authenticated).mockImplementation(async path => {
      const requestPath = String(path ?? '')
      if (requestPath === '/v1/auth/me') return { permissions: ['cameras.read', 'cameras.manage'] }
      if (requestPath.startsWith('/v1/cameras?')) return { items: [], total: 0, limit: 25, offset: 0 }
      if (requestPath.startsWith('/v1/factories?')) return { items: [{ id: 'factory-uuid', code: 'F-1', name: 'Factory One', status: 'active' }], total: 1, limit: 100, offset: 0 }
      if (requestPath.includes('/buildings?')) return { items: [{ id: 'building-uuid', code: 'B-1', name: 'Building One', status: 'active' }], total: 1, limit: 100, offset: 0 }
      if (requestPath.includes('/floors?')) return { items: [{ id: 'floor-uuid', code: 'FL-1', name: 'Floor One', status: 'active' }], total: 1, limit: 100, offset: 0 }
      if (requestPath.includes('/zones?')) return { items: [{ id: 'zone-uuid', code: 'Z-1', name: 'Zone One', status: 'active' }], total: 1, limit: 100, offset: 0 }
      if (requestPath === '/v1/cameras') return { ...camera, code: 'CAM-NEW', name: 'New camera', zone_id: 'zone-uuid' }
      return camera
    })
    const notify = vi.fn()
    render(<ConnectedCameraPage notify={notify} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Register camera' }))
    fireEvent.change(screen.getByLabelText(/camera code/i), { target: { value: 'CAM-NEW' } })
    fireEvent.change(screen.getByLabelText(/camera name/i), { target: { value: 'New camera' } })
    fireEvent.change(screen.getByLabelText(/factory and zone/i), { target: { value: 'zone-uuid' } })
    fireEvent.click(screen.getAllByRole('button', { name: 'Register camera' })[1])
    await waitFor(() => expect(notify).toHaveBeenCalledWith('CAM-NEW registered. Connectivity remains unknown until a real probe runs.'))
    expect(authenticated).toHaveBeenCalledWith('/v1/cameras', expect.objectContaining({
      method: 'POST',
      body: expect.stringContaining('zone-uuid'),
    }))
  })
})
