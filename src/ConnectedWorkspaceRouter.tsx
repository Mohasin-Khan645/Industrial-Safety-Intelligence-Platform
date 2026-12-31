import { useEffect, useState } from 'react'
import type { Account } from './services/auth'
import { allowedPaths, AccountPage } from './account'
import { ConnectedCameraPage } from './ConnectedCameraPage'
import { NotificationInbox } from './notifications/NotificationInbox'
import { ConnectedFacilitiesPage } from './ConnectedFacilitiesPage'
import { ConnectedDetectionPage, ConnectedIncidentPage } from './ConnectedWorkplacePages'
import { Button, EmptyState, PageHeading, Panel } from './components'
import type { ZoneRecord } from './data'
import { ApiError, apiRequest } from './services/api'

type Props = {
  account: Account
  path: string
  search: string
  navigate: (path: string) => void
  notify: (message: string) => void
  setFactory: (value: string | ((current: string) => string)) => void
  setFactoryNames: (value: string[]) => void
  setZoneRecords: (value: ZoneRecord[]) => void
}

type Readiness = {
  status: 'ready' | 'not_ready'
  application: 'ready' | 'not_ready'
  dependencies: { postgresql: 'not_checked' | 'not_configured' | 'healthy' | 'unavailable'; yolo: 'not_configured' }
}

const pendingModules: Record<string, { title: string; description: string }> = {
  '/': { title: 'Command center', description: 'A persisted dashboard aggregation API is not available yet. This connected workspace does not substitute demonstration metrics.' },
  '/monitoring': { title: 'Live monitoring', description: 'Camera inventory is connected, but there is no authorized live preview or real-time monitoring service.' },
  '/analytics': { title: 'Analytics & reports', description: 'Persisted analytics and reporting APIs are not available yet.' },
  '/evidence': { title: 'Evidence library', description: 'Evidence metadata and object storage APIs are not available yet.' },
  '/models': { title: 'AI model management', description: 'Model configuration and deployment APIs are not available yet.' },
  '/audit': { title: 'Audit logs', description: 'A read API for domain audit events is not available yet.' },
  '/settings': { title: 'Settings', description: 'Server-backed workspace settings are not available yet. Theme selection remains a local browser preference.' },
}

function IntegrationPending({ path }: { path: string }) {
  const module = pendingModules[path] ?? { title: 'Workspace module', description: 'This module is not connected to a backend service yet.' }
  return <>
    <PageHeading eyebrow="CONNECTED WORKSPACE" title={module.title} description="Integration pending" />
    <Panel title="Backend integration pending">
      <EmptyState title="No operational records are shown" description={module.description} />
    </Panel>
  </>
}

function ConnectedHealthPage() {
  const [state, setState] = useState<'loading' | 'loaded' | 'error'>('loading')
  const [result, setResult] = useState<Readiness | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setState('loading')
    setError('')
    apiRequest<Readiness>('/health/ready', { signal: controller.signal, cache: 'no-store' })
      .then((health) => {
        if (controller.signal.aborted) return
        if (!isReadiness(health)) throw new Error('The health endpoint returned an invalid readiness response.')
        setResult(health)
        setState('loaded')
      })
      .catch((cause: unknown) => {
        if (controller.signal.aborted) return
        if (cause instanceof ApiError && cause.status === 503 && isReadiness(cause.details)) {
          setResult(cause.details)
          setState('loaded')
          return
        }
        setError(cause instanceof Error ? cause.message : 'System health could not be loaded.')
        setState('error')
      })
    return () => controller.abort()
  }, [attempt])

  return <>
    <PageHeading eyebrow="SERVICE STATUS · CONNECTED" title="System health" description="Readiness is reported by the configured API service." />
    <Panel title="API readiness">
      {state === 'loading' && <p role="status">Checking API readiness…</p>}
      {state === 'error' && <div role="alert"><p>{error}</p><Button onClick={() => setAttempt((value) => value + 1)}>Retry</Button></div>}
      {state === 'loaded' && result && <div className="detail-grid">
        <div><small>Application</small><b>{result.application}</b></div>
        <div><small>Readiness</small><b>{result.status}</b></div>
        <div><small>PostgreSQL</small><b>{result.dependencies.postgresql}</b></div>
        <div><small>Inference service</small><b>{result.dependencies.yolo}</b></div>
        <p>The API reports its own readiness values. No model performance or camera connectivity is inferred here.</p>
        <Button onClick={() => setAttempt((value) => value + 1)}>Refresh health</Button>
      </div>}
    </Panel>
  </>
}

export function isReadiness(value: unknown): value is Readiness {
  if (!value || typeof value !== 'object') return false
  const body = value as Partial<Readiness>
  if (body.status !== 'ready' && body.status !== 'not_ready') return false
  if (body.application !== 'ready' && body.application !== 'not_ready') return false
  const dependencies = body.dependencies
  if (!dependencies || typeof dependencies !== 'object') return false
  return ['not_checked', 'not_configured', 'healthy', 'unavailable'].includes(String(dependencies.postgresql))
    && dependencies.yolo === 'not_configured'
}

export function ConnectedWorkspaceRouter(props: Props) {
  const { account, path } = props
  if (!allowedPaths(account).has(path)) {
    return <AccountPage user={account} title="Access denied" />
  }

  switch (path) {
    case '/alerts':
      return <>
        <PageHeading eyebrow="CONNECTED WORKSPACE" title="Notification inbox"
          description="Alert activity delivered to your account." />
        <Panel><NotificationInbox canListFactories={account.permissions.includes('factories.read')} /></Panel>
      </>
    case '/profile':
    case '/users':
      // Keep the connected profile editor and existing live role-permission catalog.
      return <AccountPage user={account} title={path === '/users' ? 'Users & permissions' : 'My profile'} />
    case '/facilities':
      return <ConnectedFacilitiesPage
        notify={props.notify}
        setFactoryNames={props.setFactoryNames}
        setWorkspaceFactory={props.setFactory}
        setZoneRecords={props.setZoneRecords}
      />
    case '/cameras':
      return <ConnectedCameraPage notify={props.notify} />
    case '/detections':
      return <ConnectedDetectionPage search={props.search} notify={props.notify} navigate={props.navigate} />
    case '/incidents':
      return <ConnectedIncidentPage search={props.search} notify={props.notify} />
    case '/health':
      return <ConnectedHealthPage />
    default:
      return <IntegrationPending path={path} />
  }
}
