import { afterEach, describe, expect, it, vi } from 'vitest'
import { apiRequest, resolveApiUrl } from './api'
import { isReadiness } from '../ConnectedWorkspaceRouter'

describe('API URL and health responses', () => {
  afterEach(() => vi.restoreAllMocks())

  it('sends readiness requests to the root health endpoint, outside the API prefix', () => {
    const url = new URL(resolveApiUrl('/health/ready'))
    expect(url.pathname).toBe('/health/ready')
    expect(url.pathname).not.toContain('/api/')
  })

  it('returns a valid readiness payload from the health endpoint', async () => {
    const payload = { status: 'ready', application: 'ready', dependencies: { postgresql: 'healthy', yolo: 'not_configured' } }
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify(payload), { status: 200, headers: { 'content-type': 'application/json' } }))
    await expect(apiRequest('/health/ready')).resolves.toEqual(payload)
    expect(fetchSpy).toHaveBeenCalledWith(resolveApiUrl('/health/ready'), expect.anything())
  })

  it('preserves a structured not-ready payload returned with HTTP 503', async () => {
    const payload = { status: 'not_ready', application: 'ready', dependencies: { postgresql: 'unavailable', yolo: 'not_configured' } }
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify(payload), { status: 503, headers: { 'content-type': 'application/json' } }))
    await expect(apiRequest('/health/ready')).rejects.toMatchObject({ status: 503, details: payload })
  })

  it('reports an unavailable backend as an API error', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new Error('network down'))
    await expect(apiRequest('/health/ready')).rejects.toMatchObject({ status: 0, message: 'The API could not be reached.' })
  })

  it('rejects malformed readiness bodies before the UI renders dependency fields', () => {
    expect(isReadiness({ status: 'ready' })).toBe(false)
    expect(isReadiness({ status: 'ready', application: 'ready', dependencies: { postgresql: 'healthy', yolo: 'not_configured' } })).toBe(true)
  })
})
