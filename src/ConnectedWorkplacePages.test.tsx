import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ConnectedDetectionPage, ConnectedIncidentPage } from './ConnectedWorkplacePages'
import { authenticated } from './services/auth'

vi.mock('./services/auth', () => ({ authenticated: vi.fn() }))

const incident = {
  id: 'incident-1', incident_number: 'INC-2026-ABC', factory_id: 'factory-1', zone_id: 'zone-1',
  camera_id: null, title: 'Guard inspection', description: null, category: 'machine_safety',
  severity: 'high', priority: 'normal', status: 'investigating', occurred_at: '2026-12-30T12:00:00Z',
  assigned_user_id: null, resolution_description: null,
}

describe('connected detection and incident workflows', () => {
  beforeEach(() => vi.mocked(authenticated).mockReset())

  it('shows declared detection provenance and leaves review controls permission gated', async () => {
    vi.mocked(authenticated).mockImplementation(async path => {
      const requestPath = String(path ?? '')
      if (requestPath === '/v1/auth/me') return { permissions: ['detections.read'] }
      if (requestPath.startsWith('/v1/detections?')) return { items: [{ id: 'det-1', camera_id: 'cam-1', factory_id: 'factory-1', zone_id: 'zone-1', category: 'safety', detected_class: 'helmet', confidence: 0.8, severity: 'medium', observed_at: '2026-12-30T12:00:00Z', provenance: 'manual', review_status: 'pending', tracking_identifier: null }], total: 1, limit: 25, offset: 0 }
      if (requestPath.startsWith('/v1/cameras?')) return { items: [], total: 0, limit: 100, offset: 0 }
      return { items: [], total: 0, limit: 100, offset: 0 }
    })
    render(<ConnectedDetectionPage search="" notify={vi.fn()} navigate={vi.fn()} />)
    expect(await screen.findByText('manual')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Record event' })).toHaveProperty('disabled', true)
    expect(screen.queryByRole('button', { name: 'Verify' })).toBeNull()
    expect(vi.mocked(authenticated).mock.calls.some(([path]) => String(path).includes('limit=25'))).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: 'Inspect' }))
    expect(await screen.findByText('camera id')).toBeTruthy()
  })

  it('loads the server timeline and allows assignment only with incidents.assign', async () => {
    const calls: Array<[unknown, unknown]> = []
    vi.mocked(authenticated).mockImplementation(async (path, init) => {
      calls.push([path, init])
      const requestPath = String(path ?? '')
      if (requestPath === '/v1/auth/me') return { permissions: ['incidents.read', 'incidents.assign'] }
      if (requestPath.startsWith('/v1/incidents?')) return { items: [incident], total: 1, limit: 25, offset: 0 }
      if (requestPath === '/v1/factories?limit=100&offset=0') return { items: [], total: 0, limit: 100, offset: 0 }
      if (requestPath === '/v1/incidents/incident-1') return incident
      if (requestPath === '/v1/incidents/incident-1/timeline') return [{ id: 'event-1', kind: 'event', action: 'incident_created', actor_id: 'actor-1', created_at: '2026-12-30T12:00:00Z', metadata: {} }]
      if (requestPath === '/v1/incidents/incident-1/detections') return []
      if (requestPath.startsWith('/v1/detections?')) return { items: [], total: 0, limit: 100, offset: 0 }
      if (requestPath === '/v1/incidents/incident-1/assignment') return incident
      return { items: [], total: 0, limit: 100, offset: 0 }
    })
    render(<ConnectedIncidentPage search="" notify={vi.fn()} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Investigate' }))
    expect(await screen.findByText('incident created')).toBeTruthy()
    expect(screen.getByText(/actor-1/)).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Assignee user ID'), { target: { value: 'user-42' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save assignment' }))
    await waitFor(() => expect(calls.some(([path, init]) => path === '/v1/incidents/incident-1/assignment' && JSON.parse(String((init as RequestInit).body)).assigned_user_id === 'user-42')).toBe(true))
  })

  it('does not render assignment controls without incidents.assign', async () => {
    vi.mocked(authenticated).mockImplementation(async path => {
      const requestPath = String(path ?? '')
      if (requestPath === '/v1/auth/me') return { permissions: ['incidents.read'] }
      if (requestPath.startsWith('/v1/incidents?')) return { items: [incident], total: 1, limit: 25, offset: 0 }
      if (requestPath === '/v1/factories?limit=100&offset=0') return { items: [], total: 0, limit: 100, offset: 0 }
      if (requestPath === '/v1/incidents/incident-1') return incident
      if (requestPath === '/v1/incidents/incident-1/timeline') return []
      if (requestPath === '/v1/incidents/incident-1/detections') return []
      return { items: [], total: 0, limit: 100, offset: 0 }
    })
    render(<ConnectedIncidentPage search="" notify={vi.fn()} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Investigate' }))
    expect(await screen.findByText('No timeline events')).toBeTruthy()
    expect(screen.queryByLabelText('Assignee user ID')).toBeNull()
  })

  it('limits manual detection provenance choices to manual, test and external', async () => {
    vi.mocked(authenticated).mockImplementation(async path => {
      const requestPath = String(path ?? '')
      if (requestPath === '/v1/auth/me') return { permissions: ['detections.read', 'detections.manage'] }
      if (requestPath.startsWith('/v1/detections?')) return { items: [], total: 0, limit: 25, offset: 0 }
      if (requestPath.startsWith('/v1/cameras?')) return { items: [{ id: 'cam-1', code: 'CAM-01', name: 'Line A overview', factory_id: 'factory-1', zone_id: 'zone-1' }], total: 1, limit: 100, offset: 0 }
      return { items: [], total: 0, limit: 100, offset: 0 }
    })
    render(<ConnectedDetectionPage search="" notify={vi.fn()} navigate={vi.fn()} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Record event' }))
    const provenance = await screen.findByLabelText('Provenance') as HTMLSelectElement
    expect(Array.from(provenance.options).map(option => option.value)).toEqual(['manual', 'test', 'external'])
    expect(screen.getByRole('option', { name: 'CAM-01 · Line A overview' })).toBeTruthy()
  })

  it('shows actual incident totals and requests later pages with offset', async () => {
    vi.mocked(authenticated).mockImplementation(async path => {
      const requestPath = String(path ?? '')
      if (requestPath === '/v1/auth/me') return { permissions: ['incidents.read'] }
      if (requestPath.startsWith('/v1/incidents?')) {
        const offset = Number(new URLSearchParams(requestPath.split('?')[1]).get('offset'))
        return { items: offset === 0 ? [incident] : [], total: 51, limit: 25, offset }
      }
      if (requestPath === '/v1/factories?limit=100&offset=0') return { items: [], total: 0, limit: 100, offset: 0 }
      return { items: [], total: 0, limit: 100, offset: 0 }
    })
    render(<ConnectedIncidentPage search="" notify={vi.fn()} />)
    expect(await screen.findByText(/1–1 of 51/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => expect(vi.mocked(authenticated).mock.calls.some(([path]) => String(path).includes('offset=25'))).toBe(true))
  })

  it('lets a resolve-authorized investigator resolve a case with required details', async () => {
    const prompt = vi.fn(() => 'Guard replaced and inspected')
    vi.stubGlobal('prompt', prompt)
    vi.mocked(authenticated).mockImplementation(async path => {
      const requestPath = String(path ?? '')
      if (requestPath === '/v1/auth/me') return { permissions: ['incidents.read', 'incidents.resolve'] }
      if (requestPath.startsWith('/v1/incidents?')) return { items: [incident], total: 1, limit: 100, offset: 0 }
      if (requestPath === '/v1/factories?limit=100&offset=0') return { items: [], total: 0, limit: 100, offset: 0 }
      if (requestPath === '/v1/incidents/incident-1/status') return { ...incident, status: 'resolved', resolution_description: 'Guard replaced and inspected' }
      return { items: [], total: 0, limit: 100, offset: 0 }
    })
    render(<ConnectedIncidentPage search="" notify={vi.fn()} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Resolve' }))
    await waitFor(() => expect(authenticated).toHaveBeenCalledWith('/v1/incidents/incident-1/status', expect.objectContaining({ method: 'PATCH', body: expect.stringContaining('Guard replaced and inspected') })))
    vi.unstubAllGlobals()
  })

  it('requests detection pages with backend offsets and reports the actual total', async () => {
    vi.mocked(authenticated).mockImplementation(async path => {
      const requestPath = String(path ?? '')
      if (requestPath === '/v1/auth/me') return { permissions: ['detections.read'] }
      if (requestPath.startsWith('/v1/detections?')) {
        const offset = Number(new URLSearchParams(requestPath.split('?')[1]).get('offset'))
        const rows = offset === 0
          ? [{ id: 'det-1', camera_id: 'cam-1', factory_id: 'factory-1', zone_id: 'zone-1', category: 'safety', detected_class: 'helmet', confidence: 0.8, severity: 'medium', observed_at: '2026-12-30T12:00:00Z', provenance: 'manual', review_status: 'pending', tracking_identifier: null }]
          : Array.from({ length: 6 }, (_, index) => ({ id: `det-${index + 2}`, camera_id: 'cam-1', factory_id: 'factory-1', zone_id: 'zone-1', category: 'safety', detected_class: 'helmet', confidence: 0.8, severity: 'medium', observed_at: '2026-12-30T12:00:00Z', provenance: 'manual', review_status: 'pending', tracking_identifier: null }))
        return { items: rows, total: 31, limit: 25, offset }
      }
      if (requestPath.startsWith('/v1/cameras?')) return { items: [], total: 0, limit: 100, offset: 0 }
      return { items: [], total: 0, limit: 100, offset: 0 }
    })
    render(<ConnectedDetectionPage search="" notify={vi.fn()} navigate={vi.fn()} />)
    expect(await screen.findByText('1–1 of 31')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => expect(vi.mocked(authenticated).mock.calls.some(([path]) => String(path).includes('offset=25'))).toBe(true))
    expect(await screen.findByText('26–31 of 31')).toBeTruthy()
  })
})
