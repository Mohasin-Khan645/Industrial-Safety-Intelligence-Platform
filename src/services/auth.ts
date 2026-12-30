import { ApiError, apiRequest } from './api'

export type Account = {
  id: string
  full_name: string
  email: string
  status: string
  email_verified: boolean
  roles: string[]
  permissions: string[]
}
type Session =
  | { status: 'loading' | 'signed-out' | 'expired' | 'unavailable' }
  | { status: 'active'; user: Account }
type Token = { access_token: string; expires_in: number }

let session: Session = { status: 'loading' }
let bearer = ''
let generation = 0
let refreshTask: Promise<void> | undefined
let timer: ReturnType<typeof setTimeout> | undefined
const listeners = new Set<() => void>()
let channel: BroadcastChannel | undefined
function sessionChannel() {
  if (!channel && typeof window !== 'undefined' && 'BroadcastChannel' in window) {
    channel = new BroadcastChannel('oraf-auth-events')
    channel.onmessage = ({ data }) => {
      if (data === 'logout') end('signed-out')
      if (data === 'login') {
        end('signed-out')
        void restore()
      }
    }
  }
  return channel
}
export const snapshot = () => session
export function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}
function publish(next: Session) {
  session = next
  listeners.forEach((listener) => listener())
}
function end(status: 'signed-out' | 'expired' | 'unavailable') {
  generation++
  bearer = ''
  clearTimeout(timer)
  publish({ status })
}
function post<T>(path: string, data?: unknown) {
  return apiRequest<T>('/v1/auth/' + path, {
    method: 'POST',
    headers: { 'X-ORAF-CSRF': '1' },
    body: data === undefined ? undefined : JSON.stringify(data),
  })
}
async function cookieOperation<T>(action: () => Promise<T>): Promise<T> {
  if (navigator.locks) return navigator.locks.request('oraf-auth-cookie', action)
  return action()
}
async function loadAccount(token: Token, version: number) {
  const user = await apiRequest<Account>('/v1/auth/me', {
    headers: { Authorization: 'Bearer ' + token.access_token },
    cache: 'no-store',
  })
  if (version !== generation) return
  bearer = token.access_token
  publish({ status: 'active', user })
  clearTimeout(timer)
  timer = setTimeout(
    () => {
      void restore()
    },
    Math.max(1, token.expires_in - 30) * 1000,
  )
}
export function restore(): Promise<void> {
  sessionChannel()
  if (refreshTask) return refreshTask
  const version = generation
  const previous = session.status
  refreshTask = cookieOperation(async () => {
    if (version !== generation) return
    try {
      await loadAccount(await post<Token>('refresh'), version)
    } catch (error) {
      if (version === generation)
        end(
          error instanceof ApiError && error.status === 401
            ? previous === 'active'
              ? 'expired'
              : 'signed-out'
            : 'unavailable',
        )
    }
  }).finally(() => {
    refreshTask = undefined
  })
  return refreshTask
}
export async function login(email: string, password: string) {
  const version = ++generation
  await cookieOperation(async () => {
    await loadAccount(await post<Token>('login', { email, password }), version)
    sessionChannel()?.postMessage('login')
  })
}
export const register = (full_name: string, email: string, password: string) =>
  post<Account>('register', { full_name, email, password })

export async function logout() {
  await cookieOperation(async () => {
    await post<void>('logout')
    end('signed-out')
    sessionChannel()?.postMessage('logout')
  })
}
export async function authenticated<T>(path: string, init: RequestInit = {}): Promise<T> {
  if (session.status !== 'active') throw new ApiError('Sign in to continue.', 401)
  const owner = session.user.id
  const send = () => {
    const headers = new Headers(init.headers)
    headers.set('Authorization', 'Bearer ' + bearer)
    headers.set('X-ORAF-CSRF', '1')
    return apiRequest<T>(path, { ...init, headers, cache: 'no-store' })
  }
  try {
    return await send()
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 401) throw error
    await restore()
    if (session.status !== 'active' || session.user.id !== owner) throw error
    return send()
  }
}
export async function updateProfile(full_name: string) {
  const version = generation
  const user = await authenticated<Account>('/v1/users/me', {
    method: 'PATCH',
    body: JSON.stringify({ full_name }),
  })
  if (version === generation) publish({ status: 'active', user })
}
export async function changePassword(current_password: string, new_password: string) {
  await cookieOperation(async () => {
    await apiRequest<void>('/v1/auth/change-password', {
      method: 'POST',
      headers: {
        Authorization: 'Bearer ' + bearer,
        'X-ORAF-CSRF': '1',
      },
      body: JSON.stringify({ current_password, new_password }),
    })
    end('signed-out')
    sessionChannel()?.postMessage('logout')
  })
}
