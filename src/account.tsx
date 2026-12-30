import { useEffect, useState, useSyncExternalStore, type FormEvent, type ReactNode } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { Badge, Button, PageHeading, Panel, TextField } from './components'
import { ApiError } from './services/api'
import * as auth from './services/auth'
import type { Account } from './services/auth'

function message(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 401) return 'Sign-in details could not be verified.'
    if (error.status === 403) return 'The request was denied. Check your details and try again.'
    if (error.status === 409) return 'Registration could not be completed with this email.'
    if (error.status === 422) return 'Check the email, name and password requirements.'
  }
  return 'The account service is unavailable. Please try again.'
}

function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="auth-page">
      <div className="auth-brand">
        <div className="brand-mark">
          <span>O</span>
          <i />
        </div>
        <b>
          ORAF<span>·</span>YOLO
        </b>
      </div>
      <div className="auth-card">
        <div className="eyebrow">SECURE WORKSPACE</div>
        <h1>{title}</h1>
        {children}
      </div>
    </main>
  )
}

function AccountForm({ registration }: { registration: boolean }) {
  const navigate = useNavigate()
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      if (registration) await auth.register(name.trim(), email, password)
      await auth.login(email, password)
      navigate('/', { replace: true })
    } catch (failure) {
      setError(message(failure))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Card title={registration ? 'Create an account' : 'Welcome back'}>
      <form className="auth-form" onSubmit={submit}>
        {registration && <TextField label="Full name" value={name} onChange={setName} required />}
        <TextField label="Work email" type="email" value={email} onChange={setEmail} required />
        <label className="form-field">
          <span>Password</span>
          <input
            type="password"
            autoComplete={registration ? 'new-password' : 'current-password'}
            minLength={registration ? 15 : 1}
            maxLength={128}
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        {registration && (
          <small>Use 15–128 characters. New accounts start with Viewer access.</small>
        )}
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        <Button type="submit" variant="primary" disabled={busy}>
          {busy ? 'Please wait…' : registration ? 'Create account' : 'Sign in'}
        </Button>
        <Button type="button" onClick={() => navigate(registration ? '/login' : '/register')}>
          {registration ? 'Back to sign in' : 'Create an account'}
        </Button>
      </form>
    </Card>
  )
}

export function AccountGate({ children }: { children: (user: Account) => ReactNode }) {
  const state = useSyncExternalStore(auth.subscribe, auth.snapshot, auth.snapshot)
  const path = useLocation().pathname
  useEffect(() => {
    if (auth.snapshot().status === 'loading') void auth.restore()
  }, [])
  if (state.status === 'loading')
    return (
      <Card title="Loading your session">
        <p role="status">Checking account access…</p>
      </Card>
    )
  if (state.status === 'unavailable')
    return (
      <Card title="Account service unavailable">
        <Button onClick={() => void auth.restore()}>Retry connection</Button>
      </Card>
    )
  if (state.status === 'active') {
    if (['/login', '/register', '/session-expired'].includes(path))
      return <Navigate replace to="/" />
    return children(state.user)
  }
  if (path === '/register' || path === '/login')
    return <AccountForm key={path} registration={path === '/register'} />
  if (path === '/session-expired')
    return (
      <Card title="Session expired">
        <a href="/login">Sign in again</a>
      </Card>
    )
  return <Navigate replace to={state.status === 'expired' ? '/session-expired' : '/login'} />
}

export function AccountProfile({ user }: { user: Account }) {
  const [name, setName] = useState(user.full_name)
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const save = async (event: FormEvent, password: boolean) => {
    event.preventDefault()
    setBusy(true)
    setStatus('')
    try {
      if (password) await auth.changePassword(current, next)
      else {
        await auth.updateProfile(name.trim())
        setStatus('Profile saved.')
      }
    } catch (failure) {
      setStatus(message(failure))
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <PageHeading eyebrow="ACCOUNT" title="My profile" description={user.email} />
      <Panel title="Profile details">
        <Badge>{user.email_verified ? 'Email verified' : 'Email unverified'}</Badge>
        <form className="auth-form" onSubmit={(e) => void save(e, false)}>
          <TextField label="Full name" value={name} onChange={setName} required />
          <Button type="submit" disabled={busy}>
            Save profile
          </Button>
        </form>
        <p>{user.roles.join(', ')}</p>
      </Panel>
      <Panel title="Change password">
        <form className="auth-form" onSubmit={(e) => void save(e, true)}>
          <TextField
            label="Current password"
            type="password"
            value={current}
            onChange={setCurrent}
            required
          />
          <TextField
            label="New password (15–128 characters)"
            type="password"
            value={next}
            onChange={setNext}
            required
          />
          <Button type="submit" disabled={busy || next.length < 15 || next.length > 128}>
            Change password and sign out
          </Button>
        </form>
      </Panel>
      <p role="status">{status}</p>
    </>
  )
}

export const routePermissions: Record<string, string> = {
  '/monitoring': 'cameras.read',
  '/cameras': 'cameras.read',
  '/detections': 'detections.read',
  '/incidents': 'incidents.read',
  '/alerts': 'alerts.read',
  '/facilities': 'factories.read',
  '/analytics': 'analytics.read',
  '/evidence': 'evidence.read',
  '/users': 'users.read',
  '/audit': 'audit.read',
  '/settings': 'settings.manage',
}
export function allowedPaths(user: Account) {
  // Readiness is a public API probe, so every authenticated account can see it.
  const paths = new Set(['/', '/profile', '/health', '/models'])
  for (const [path, permission] of Object.entries(routePermissions)) {
    if (path === '/users' && !user.roles.includes('super_admin')) continue
    if (user.permissions.includes(permission)) paths.add(path)
  }
  return paths
}
function RoleCatalog() {
  const [grants, setGrants] = useState<Record<string, string[]> | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    setError('')
    auth
      .authenticated<Record<string, string[]>>('/v1/auth/roles', { signal: controller.signal })
      .then((result) => {
        if (!controller.signal.aborted) setGrants(result)
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setError(message(failure))
      })
    return () => controller.abort()
  }, [attempt])
  return (
    <Panel title="Role permissions">
      {error ? (
        <>
          <p role="alert">{error}</p>
          <Button onClick={() => setAttempt((value) => value + 1)}>Retry</Button>
        </>
      ) : grants ? (
        Object.entries(grants).map(([role, permissions]) => (
          <details key={role}>
            <summary>
              {role.replaceAll('_', ' ')} ({permissions.length})
            </summary>
            <ul>
              {permissions.map((code) => (
                <li key={code}>{code}</li>
              ))}
            </ul>
          </details>
        ))
      ) : (
        <p role="status">Loading role permissions…</p>
      )}
    </Panel>
  )
}

export function AccountPage({ user, title }: { user: Account; title: string }) {
  const path = useLocation().pathname
  if (!allowedPaths(user).has(path)) {
    return (
      <Panel title="Access denied">
        <p>This account has no access to this module.</p>
      </Panel>
    )
  }
  if (path === '/profile') return <AccountProfile user={user} />
  return (
    <>
      <PageHeading eyebrow="AUTHENTICATED WORKSPACE" title={title} description={user.full_name} />
      {path === '/users' ? (
        <RoleCatalog />
      ) : (
        <Panel title="Account access">
          <p>{user.roles.map((role) => role.replaceAll('_', ' ')).join(', ')}</p>
          <p>
            {user.roles.includes('super_admin')
              ? 'Platform administration'
              : 'Factory assignments are pending.'}
          </p>
          {path === '/' ? (
            <details>
              <summary>Effective permissions ({user.permissions.length})</summary>
              <ul>
                {user.permissions.map((code) => (
                  <li key={code}>{code}</li>
                ))}
              </ul>
            </details>
          ) : (
            <p>Operational records will appear when the domain service is connected.</p>
          )}
        </Panel>
      )}
    </>
  )
}
