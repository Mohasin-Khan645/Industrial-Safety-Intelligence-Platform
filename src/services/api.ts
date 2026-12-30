import { appConfig } from '../config/env'

export class ApiError extends Error {
  readonly status: number
  readonly details: unknown

  constructor(message: string, status: number, details?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.details = details
  }
}

export function resolveApiUrl(path: string): string {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`
  if (normalizedPath.startsWith('/health/')) {
    const apiOrigin = new URL(appConfig.apiBaseUrl, window.location.origin).origin
    return `${apiOrigin}${normalizedPath}`
  }
  return `${appConfig.apiBaseUrl}${normalizedPath}`
}

export async function apiRequest<TResponse>(path: string, init: RequestInit = {}): Promise<TResponse> {
  const headers = new Headers(init.headers)
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  let response: Response
  try {
    response = await fetch(resolveApiUrl(path), { ...init, headers, credentials: 'include' })
  } catch (error) {
    throw new ApiError('The API could not be reached.', 0, error)
  }
  const contentType = response.headers.get('content-type') ?? ''
  const payload: unknown = response.status === 204 ? undefined : contentType.includes('application/json') ? await response.json() : await response.text()
  if (!response.ok) {
    const message = typeof payload === 'object' && payload !== null && 'message' in payload && typeof payload.message === 'string' ? payload.message : `Request failed with status ${response.status}.`
    throw new ApiError(message, response.status, payload)
  }
  return payload as TResponse
}
