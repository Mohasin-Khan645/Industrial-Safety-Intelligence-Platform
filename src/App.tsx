import { useEffect, useMemo, useState, type FormEvent } from 'react'
import {
  Activity, AlertTriangle, ArrowLeft, Bell, Building2, Camera, ChartNoAxesCombined,
  ChevronDown, Command, FileClock, FileImage, HardDrive,
  LayoutDashboard, LogOut, Menu, Moon, PanelLeftClose, PanelLeftOpen, Search, Settings,
  ShieldAlert, ShieldCheck, Sun, Users, Video, X, Cpu,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { useLocation, useNavigate } from 'react-router-dom'
import { auditRows as fixtureAudit, cameras as fixtureCameras, detections as fixtureDetections, evidenceRows as fixtureEvidence, factories, initialAlerts, initialIncidents, initialUsers, initialZones, modelVersions as fixtureModels } from './services/mock'
import type { Alert, Camera as CameraRecord, Detection, Incident, ModelVersion, TableItem, UserRecord, ZoneRecord } from './data'
import { Badge, Button, IconButton, keepDialogFocus, PageHeading, Panel, TextField } from './components'
import { PageView } from './pages'
import { ConnectedWorkspaceRouter } from './ConnectedWorkspaceRouter'
import { NotificationBell } from './notifications/NotificationInbox'
import { NotificationWorkspace, useNotificationWorkspace } from './notifications/NotificationWorkspace'
import { appConfig } from './config/env'
import { AccountGate, allowedPaths } from './account'
import { logout, type Account } from './services/auth'

type NavItem = { label: string; path: string; icon: LucideIcon }
type DemoRole = 'ADMIN' | 'SUPERVISOR' | 'SAFETY_OFFICER' | 'OPERATOR' | 'VIEWER'
const roleNames: Record<DemoRole, string> = { ADMIN: 'Administrator', SUPERVISOR: 'Supervisor', SAFETY_OFFICER: 'Safety officer', OPERATOR: 'Operator', VIEWER: 'Viewer' }
const groups: { label: string; items: NavItem[] }[] = [
  { label: 'OPERATIONS', items: [
    { label: 'Command center', path: '/', icon: LayoutDashboard }, { label: 'Live monitoring', path: '/monitoring', icon: Video },
    { label: 'Detection intelligence', path: '/detections', icon: Activity }, { label: 'Incidents', path: '/incidents', icon: ShieldAlert },
    { label: 'Alerts', path: '/alerts', icon: Bell },
  ] },
  { label: 'FACILITIES', items: [
    { label: 'Cameras', path: '/cameras', icon: Camera }, { label: 'Factories & zones', path: '/facilities', icon: Building2 },
  ] },
  { label: 'INTELLIGENCE', items: [
    { label: 'Analytics & reports', path: '/analytics', icon: ChartNoAxesCombined }, { label: 'Evidence library', path: '/evidence', icon: FileImage },
    { label: 'AI model management', path: '/models', icon: Cpu },
  ] },
  { label: 'ADMINISTRATION', items: [
    { label: 'Users & permissions', path: '/users', icon: Users }, { label: 'Audit logs', path: '/audit', icon: FileClock },
    { label: 'System health', path: '/health', icon: HardDrive }, { label: 'Settings', path: '/settings', icon: Settings },
  ] },
]
const allPaths = new Set(groups.flatMap(group => group.items.map(item => item.path)).concat(['/profile']))
const rolePaths: Record<DemoRole, Set<string>> = {
  ADMIN: allPaths,
  SUPERVISOR: new Set(['/', '/monitoring', '/detections', '/incidents', '/alerts', '/cameras', '/facilities', '/analytics', '/evidence', '/models', '/audit', '/health', '/settings', '/profile']),
  SAFETY_OFFICER: new Set(['/', '/monitoring', '/detections', '/incidents', '/alerts', '/cameras', '/facilities', '/analytics', '/evidence', '/health', '/profile']),
  OPERATOR: new Set(['/', '/monitoring', '/detections', '/alerts', '/cameras', '/facilities', '/health', '/profile']),
  VIEWER: new Set(['/', '/monitoring', '/detections', '/incidents', '/alerts', '/cameras', '/facilities', '/analytics', '/evidence', '/health', '/profile']),
}

function readStored<T>(key: string, fallback: T): T {
  try { const value = localStorage.getItem(key); return value ? JSON.parse(value) as T : fallback } catch { return fallback }
}

function useStoredState<T>(key: string, initial: T, demoMode = appConfig.isDemo): [T, (value: T | ((current: T) => T)) => void] {
  const persist = demoMode || key === 'oraf.theme'
  const [value, setValue] = useState<T>(() => persist ? readStored(key, initial) : initial)
  useEffect(() => { if (persist) localStorage.setItem(key, JSON.stringify(value)) }, [key, value, persist])
  return [value, setValue]
}

type SidebarProps = {
  account?: Account
  collapsed: boolean
  setCollapsed: (value: boolean) => void
  mobileOpen: boolean
  closeMobile: () => void
  current: string
  navigate: (path: string) => void
  unread: number
  role: DemoRole
  factory: string
  factoryNames: string[]
  setFactory: (value: string) => void
}

function Sidebar({ account, collapsed, setCollapsed, mobileOpen, closeMobile, current, navigate, unread, role, factory, factoryNames, setFactory }: SidebarProps) {
  const visible = account ? allowedPaths(account) : rolePaths[role]
  const name = account?.full_name ?? 'Maya Patel'
  const compact = collapsed && !mobileOpen
  const toggleLabel = collapsed ? 'Expand sidebar' : 'Collapse sidebar'
  const visit = (path: string) => {
    closeMobile()
    navigate(path)
  }

  return <>
    {mobileOpen && <button type="button" className="mobile-scrim" tabIndex={-1} aria-label="Dismiss navigation backdrop" onClick={closeMobile} />}
    <aside
      id="primary-sidebar"
      className={`sidebar${compact ? ' sidebar-collapsed' : ''}${mobileOpen ? ' sidebar-mobile-open' : ''}`}
      role={mobileOpen ? 'dialog' : undefined}
      aria-label="Primary navigation"
      aria-modal={mobileOpen || undefined}
      onKeyDown={mobileOpen ? keepDialogFocus : undefined}
    >
      <div className="brand">
        <div className="brand-mark" role="img" aria-label="ORAF-YOLO"><span>O</span><i /></div>
        <div className="brand-copy"><strong>ORAF<span>·</span>YOLO</strong><small>SAFETY INTELLIGENCE</small></div>
        {mobileOpen
          ? <IconButton className="sidebar-mobile-close" icon={X} label="Close navigation" onClick={closeMobile} />
          : <button
              type="button"
              className="sidebar-collapse"
              aria-label={toggleLabel}
              title={toggleLabel}
              aria-expanded={!collapsed}
              aria-controls="primary-sidebar-navigation"
              onClick={() => setCollapsed(!collapsed)}
            >
              {collapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}
            </button>}
      </div>
      {account ? <div className="workspace-switch"><ShieldCheck size={16} /><span>Account workspace</span></div> : <div className="workspace-switch">
        <div className="workspace-icon"><Building2 size={16} /></div>
        <span role={compact ? 'tooltip' : undefined}>
          <b>Operations workspace</b>
          <small>{factory === 'All facilities' ? 'Industrial safety' : factory}</small>
        </span>
        <ChevronDown size={14} />
        <select aria-label="Workspace facility" value={factory} onChange={event => setFactory(event.target.value)}>
          <option>All facilities</option>
          {factoryNames.map(name => <option key={name}>{name}</option>)}
        </select>
      </div>}
      <nav id="primary-sidebar-navigation" className="sidebar-nav" aria-label="Workspace modules">
        {groups.map(group => {
          const items = group.items.filter(item => visible.has(item.path))
          if (!items.length) return null
          return <div className="nav-group" key={group.label}>
            <div className="nav-label">{group.label}</div>
            {items.map(item => {
              const active = current === item.path || (item.path !== '/' && current.startsWith(`${item.path}/`))
              const showCount = item.path === '/alerts' && unread > 0
              return <button
                key={item.path}
                type="button"
                className={`nav-item${active ? ' active' : ''}`}
                aria-label={item.label}
                aria-current={active ? 'page' : undefined}
                aria-description={showCount ? `${unread} unread` : undefined}
                onClick={() => visit(item.path)}
              >
                <item.icon size={17} strokeWidth={1.8} />
                <span role={compact ? 'tooltip' : undefined}>{item.label}</span>
                {showCount && <i className="nav-count">{unread}</i>}
              </button>
            })}
          </div>
        })}
      </nav>
      <div className="sidebar-bottom">
        <div className="sidebar-status"><span className="status-dot amber" /><span>{account ? 'Authenticated' : 'Demo environment'}</span><span className="side-status-text">{account ? 'API' : 'LOCAL'}</span></div>
        <button type="button" className="profile-mini" aria-label={name + ' profile'} aria-current={current === '/profile' ? 'page' : undefined} onClick={() => visit('/profile')}>
          <div className="avatar">{account ? name.slice(0, 1) : 'MP'}</div>
          <span role={compact ? 'tooltip' : undefined}><b>{name}</b><small>{account ? account.roles.join(', ') : roleNames[role]}</small></span>
          <ChevronDown size={14} />
        </button>
      </div>
    </aside>
  </>
}

function Topbar({ path, factory, setFactory, factoryNames, theme, setTheme, mobileOpen, toggleMobile, incidents, cameras, alerts, navigate, role, setRole }: { path: string; factory: string; setFactory: (value: string) => void; factoryNames: string[]; theme: 'dark' | 'light'; setTheme: (value: 'dark' | 'light') => void; mobileOpen: boolean; toggleMobile: () => void; incidents: Incident[]; cameras: CameraRecord[]; alerts: Alert[]; navigate: (path: string) => void; role: DemoRole; setRole: (value: DemoRole) => void }) {
  const [searchOpen, setSearchOpen] = useState(false)
  const [search, setSearch] = useState('')
  const [notificationsOpen, setNotificationsOpen] = useState(false)
  const [userOpen, setUserOpen] = useState(false)
  const currentItem = groups.flatMap(group => group.items).find(item => item.path === path)
  const title = path === '/profile' ? 'My profile' : currentItem?.label ?? 'Workspace'
  const results = useMemo(() => {
    const term = search.trim().toLowerCase()
    if (!term) return []
    return [
      ...incidents.filter(item => `${item.id} ${item.title} ${item.factory}`.toLowerCase().includes(term)).slice(0, 3).map(item => ({ title: item.title, meta: `${item.id} · ${item.status}`, path: `/incidents?incident=${encodeURIComponent(item.id)}` })),
      ...cameras.filter(item => `${item.id} ${item.name} ${item.zone}`.toLowerCase().includes(term)).slice(0, 3).map(item => ({ title: item.name, meta: `${item.id} · ${item.zone}`, path: `/cameras?camera=${encodeURIComponent(item.id)}` })),
      ...groups.flatMap(group => group.items).filter(item => item.label.toLowerCase().includes(term)).slice(0, 3).map(item => ({ title: item.label, meta: 'Workspace module', path: item.path })),
    ].slice(0, 6)
  }, [cameras, incidents, search])
  const unread = alerts.filter(alert => alert.status === 'Unread')
  useEffect(() => {
    const handle = (event: KeyboardEvent) => { if (!mobileOpen && (event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); setSearchOpen(true) } if (event.key === 'Escape') { setSearchOpen(false); setNotificationsOpen(false); setUserOpen(false) } }
    window.addEventListener('keydown', handle)
    return () => window.removeEventListener('keydown', handle)
  }, [mobileOpen])
  return <header className="topbar">
    <div className="topbar-left"><IconButton className="mobile-menu" icon={Menu} label="Open navigation" aria-expanded={mobileOpen} aria-controls="primary-sidebar" onClick={toggleMobile} /><div className="breadcrumbs"><span>Workspace</span><span className="crumb-slash">/</span><b>{title}</b></div></div>
    <div className="topbar-actions">
      <label className="factory-select"><Building2 size={14} /><select aria-label="Select facility" value={factory} onChange={event => setFactory(event.target.value)}><option>All facilities</option>{factoryNames.map(name => <option key={name}>{name}</option>)}</select><ChevronDown size={12} /></label>
      <button className="global-search" onClick={() => setSearchOpen(true)}><Search size={15} /><span>Search anything</span><kbd>⌘ K</kbd></button><div className="topbar-divider" /><div className="system-connectivity"><span className="status-dot amber" /><span>Demo mode</span></div>
      <IconButton icon={theme === 'dark' ? Sun : Moon} label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`} onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')} />
      <div className="popover-anchor"><IconButton icon={Bell} label="Notifications" onClick={() => { setNotificationsOpen(value => !value); setUserOpen(false) }} />{unread.length > 0 && <i className="notification-count">{unread.length}</i>}{notificationsOpen && <div className="top-popover notification-popover"><div className="popover-head"><b>Notifications</b><span>{unread.length} unread</span></div>{alerts.slice(0, 4).map(alert => <button key={alert.id} className="notification-item" onClick={() => { navigate(`/alerts?alert=${encodeURIComponent(alert.id)}`); setNotificationsOpen(false) }}><span className={`notification-mark ${alert.severity.toLowerCase()}`} /><span><b>{alert.title}</b><small>{alert.source} · {alert.timestamp}</small></span>{alert.status === 'Unread' && <i />}</button>)}<button className="popover-footer" onClick={() => { navigate('/alerts'); setNotificationsOpen(false) }}>Open alert centre</button></div>}</div>
      <div className="popover-anchor"><button className="top-avatar" aria-label="Account menu" aria-expanded={userOpen} onClick={() => { setUserOpen(value => !value); setNotificationsOpen(false) }}>MP<ChevronDown size={13} /></button>{userOpen && <div className="top-popover user-popover"><div className="user-popover-person"><div className="avatar">MP</div><span><b>Maya Patel</b><small>{roleNames[role]}</small></span></div><div className="role-switcher"><small>DEMO ROLE PREVIEW</small>{(Object.keys(roleNames) as DemoRole[]).map(option => <button className={role === option ? 'selected' : ''} key={option} onClick={() => { setRole(option); setUserOpen(false) }}><span className="role-check">{role === option ? '✓' : ''}</span>{roleNames[option]}</button>)}</div><button onClick={() => { navigate('/profile'); setUserOpen(false) }}><Users size={14} />My profile</button>{rolePaths[role].has('/settings') && <button onClick={() => { navigate('/settings'); setUserOpen(false) }}><Settings size={14} />Settings</button>}<button onClick={() => { navigate('/login'); setUserOpen(false) }}><LogOut size={14} />Exit demo workspace</button></div>}</div>
    </div>
    {searchOpen && <div className="search-backdrop" onMouseDown={event => { if (event.target === event.currentTarget) setSearchOpen(false) }}><div className="command-palette"><div className="palette-input"><Search size={18} /><input autoFocus value={search} onChange={event => setSearch(event.target.value)} placeholder="Search incidents, cameras, modules…" /><kbd>ESC</kbd><IconButton icon={X} label="Close search" onClick={() => setSearchOpen(false)} /></div>{search.trim() ? results.length ? <div className="palette-results">{results.map((result, index) => <button key={`${result.path}-${result.title}-${index}`} onClick={() => { navigate(result.path); setSearchOpen(false); setSearch('') }}><span className="result-icon"><Search size={15} /></span><span><b>{result.title}</b><small>{result.meta}</small></span><span className="result-open">↵</span></button>)}</div> : <div className="palette-empty">No matching incidents, cameras or modules.</div> : <div className="palette-hint"><Command size={15} />Search across incidents, cameras and workspace modules</div>}</div></div>}
  </header>
}

function Toast({ message, onClose }: { message: string; onClose: () => void }) {
  useEffect(() => { if (!message) return; const timeout = window.setTimeout(onClose, 3600); return () => window.clearTimeout(timeout) }, [message, onClose])
  if (!message) return null
  return <div className="toast"><div><CheckCircle2Icon />{message}</div><IconButton icon={X} label="Dismiss notification" onClick={onClose} /></div>
}
function CheckCircle2Icon() { return <span className="toast-check"><ShieldCheck size={15} /></span> }

function ProfilePage({ notify }: { notify: (message: string) => void }) {
  const savedProfile = (() => { try { return JSON.parse(localStorage.getItem('oraf.profile') ?? '{}') as Record<string, unknown> } catch { return {} } })()
  const [name, setName] = useState(typeof savedProfile.name === 'string' ? savedProfile.name : 'Maya Patel')
  const [email, setEmail] = useState(typeof savedProfile.email === 'string' ? savedProfile.email : 'maya.patel@example.org')
  const [notifications, setNotifications] = useState(savedProfile.notifications !== false)
  useEffect(() => { localStorage.setItem('oraf.profile', JSON.stringify({ name, email, notifications })) }, [name, email, notifications])
  return <><PageHeading eyebrow="ACCOUNT" title="My profile" description="Manage local account preferences for the demo workspace." actions={<Button variant="primary" onClick={() => notify('Profile preferences saved locally.')}>Save profile</Button>} /><div className="profile-layout"><Panel title="Profile details" subtitle="Identity is provided by the connected auth service in production"><div className="profile-card"><div className="profile-large-avatar">MP</div><div><b>{name}</b><span>Safety officer · North Assembly</span><small>Demo account</small></div></div><div className="profile-fields"><TextField label="Full name" value={name} onChange={setName} /><TextField label="Email" value={email} onChange={setEmail} type="email" /><div className="settings-row"><div><b>Operational notifications</b><span>Notification delivery is not connected.</span></div><button className={`switch ${notifications ? 'on' : ''}`} role="switch" aria-checked={notifications} onClick={() => setNotifications(value => !value)}><i /></button></div></div></Panel><Panel title="Access summary" subtitle="Example role context"><div className="profile-access"><Badge tone="info">SAFETY_OFFICER</Badge><p>Access to assigned facility incidents, alerts, camera metadata and evidence review.</p><div className="secure-hint"><ShieldCheck size={15} />Actual permissions must be enforced by backend authorization.</div></div></Panel></div></>
}

function AuthPage({ path, navigate }: { path: string; navigate: (path: string) => void }) {
  const [email, setEmail] = useState('maya.patel@example.org')
  const [password, setPassword] = useState('demo-password')
  const [showPassword, setShowPassword] = useState(false)
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [resetPassword, setResetPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const submit = (event: FormEvent) => { event.preventDefault(); setError(''); setBusy(true); window.setTimeout(() => { setBusy(false); if (path === '/login') { navigate('/'); return } if (path === '/forgot-password') setMessage('If the address is registered, a reset link will be sent by the configured service.'); else if (path === '/reset-password') { if (resetPassword.length < 8) setError('Use at least 8 characters.'); else if (resetPassword !== confirmPassword) setError('Passwords do not match.'); else setMessage('Password updated in this local demo flow.') } }, 500) }
  const title = path === '/forgot-password' ? 'Reset your password' : path === '/reset-password' ? 'Choose a new password' : path === '/access-denied' ? 'Access denied' : path === '/session-expired' ? 'Session expired' : 'Welcome back'
  if (path === '/access-denied' || path === '/session-expired') return <main className="auth-page"><div className="auth-brand"><div className="brand-mark"><span>O</span><i /></div><b>ORAF<span>·</span>YOLO</b></div><div className="auth-card auth-message-card"><div className="auth-symbol"><ShieldAlert size={21} /></div><div className="eyebrow">{path === '/access-denied' ? 'ACCESS CONTROL' : 'SESSION STATUS'}</div><h1>{title}</h1><p>{path === '/access-denied' ? 'Your current demo role cannot open this resource. Request access from an administrator.' : 'Your local demo session ended. Sign in again to continue.'}</p><Button variant="primary" onClick={() => navigate(path === '/access-denied' ? '/' : '/login')}>{path === '/access-denied' ? 'Return to command center' : 'Return to sign in'}</Button></div><div className="auth-foot">ORAF-YOLO · industrial safety intelligence</div></main>
  return <main className="auth-page"><div className="auth-brand"><div className="brand-mark"><span>O</span><i /></div><b>ORAF<span>·</span>YOLO</b></div><div className="auth-card"><div className="eyebrow">SAFETY INTELLIGENCE PLATFORM</div><h1>{title}</h1><p className="auth-intro">{path === '/login' ? 'Sign in to your operations workspace.' : path === '/forgot-password' ? 'Enter your work email to start account recovery.' : 'Use a secure password for your account.'}</p>{path === '/login' && <div className="auth-demo-notice"><ShieldCheck size={15} /><span><b>Demo access</b> · this form does not authenticate against a production service.</span></div>}{message && <div className="form-success"><CheckCircle2Icon />{message}</div>}{error && <div className="form-error"><AlertTriangle size={15} />{error}</div>}<form onSubmit={submit} className="auth-form">{path !== '/reset-password' ? <TextField label="Work email" value={email} onChange={setEmail} type="email" required /> : <><label className="form-field"><span>New password</span><div className="password-wrap"><input type={showPassword ? 'text' : 'password'} value={resetPassword} onChange={e => setResetPassword(e.target.value)} minLength={8} required /><button type="button" onClick={() => setShowPassword(value => !value)}>{showPassword ? 'Hide' : 'Show'}</button></div></label><TextField label="Confirm new password" value={confirmPassword} onChange={setConfirmPassword} type="password" required /></>}{path === '/login' && <label className="form-field"><span>Password</span><div className="password-wrap"><input type={showPassword ? 'text' : 'password'} value={password} onChange={e => setPassword(e.target.value)} required /><button type="button" onClick={() => setShowPassword(value => !value)}>{showPassword ? 'Hide' : 'Show'}</button></div></label>}{path === '/login' && <div className="auth-options"><label><input type="checkbox" defaultChecked />Remember me</label><button type="button" onClick={() => navigate('/forgot-password')}>Forgot password?</button></div>}<Button variant="primary" type="submit" className="auth-submit" disabled={busy}>{busy ? 'Please wait…' : path === '/login' ? 'Continue to workspace' : path === '/forgot-password' ? 'Send recovery link' : 'Update password'}</Button></form>{path !== '/login' && <button className="auth-back" onClick={() => navigate('/login')}><ArrowLeft size={14} />Back to sign in</button>}</div><div className="auth-foot">ORAF-YOLO · industrial safety intelligence · demo interface</div></main>
}

function NotFound({ navigate }: { navigate: (path: string) => void }) {
  return <main className="not-found"><div className="not-found-mark">404</div><div className="eyebrow">PAGE NOT FOUND</div><h1>This workspace location is unavailable.</h1><p>The link may be outdated or the route may not be enabled in this build.</p><Button variant="primary" onClick={() => navigate('/')}>Return to command center</Button></main>
}

export default function App({ mode }: { mode?: 'demo' | 'connected' } = {}) {
  const isDemo = mode ? mode === 'demo' : appConfig.isDemo
  if (isDemo) return <Workspace demoMode />
  return <AccountGate>{user => <NotificationWorkspace key={user.id}>
    <Workspace account={user} demoMode={false} />
  </NotificationWorkspace>}</AccountGate>
}

function Workspace({ account, demoMode = appConfig.isDemo }: { account?: Account; demoMode?: boolean }) {
  const inbox = useNotificationWorkspace()
  const location = useLocation()
  const navigateTo = useNavigate()
  const path = location.pathname
  const navigate = (next: string) => navigateTo(next)
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem('oraf.sidebar') === 'collapsed')
  const [mobileOpen, setMobileOpen] = useState(false)
  const [factory, setFactory] = useStoredState('oraf.factory', 'All facilities', demoMode)
  const [theme, setTheme] = useStoredState<'dark' | 'light'>('oraf.theme', 'dark', demoMode)
  const [role, setRole] = useStoredState<DemoRole>('oraf.demoRole', 'SAFETY_OFFICER', demoMode)
  const [factoryNames, setFactoryNames] = useStoredState('oraf.factories', factories, demoMode)
  const [zoneRecords, setZoneRecords] = useStoredState<ZoneRecord[]>('oraf.zones', initialZones, demoMode)
  const [audit, setAudit] = useStoredState<TableItem[]>('oraf.audit', fixtureAudit, demoMode)
  const [incidents, setIncidents] = useStoredState<Incident[]>('oraf.incidents', initialIncidents, demoMode)
  const [alerts, setAlerts] = useStoredState<Alert[]>('oraf.alerts', initialAlerts, demoMode)
  const [cameras, setCameras] = useStoredState<CameraRecord[]>('oraf.cameras', fixtureCameras, demoMode)
  const [users, setUsers] = useStoredState<UserRecord[]>('oraf.users', initialUsers, demoMode)
  const [detections, setDetections] = useStoredState<Detection[]>('oraf.detections', fixtureDetections, demoMode)
  const [evidence, setEvidence] = useStoredState<TableItem[]>('oraf.evidence', fixtureEvidence, demoMode)
  const [models, setModels] = useStoredState<ModelVersion[]>('oraf.models', fixtureModels, demoMode)
  const [toast, setToast] = useState('')
  const [toastId, setToastId] = useState(0)
  useEffect(() => { setMobileOpen(false) }, [location.key])
  useEffect(() => {
    if (!mobileOpen) return
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    document.querySelector<HTMLButtonElement>('.sidebar-mobile-close')?.focus()
    const dismissOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMobileOpen(false)
    }
    const closeOnResize = () => {
      if (window.innerWidth > 650) setMobileOpen(false)
    }
    window.addEventListener('keydown', dismissOnEscape)
    window.addEventListener('resize', closeOnResize)
    return () => {
      document.body.style.overflow = previousOverflow
      window.removeEventListener('keydown', dismissOnEscape)
      window.removeEventListener('resize', closeOnResize)
      document.querySelector<HTMLButtonElement>(window.innerWidth > 650 ? '.sidebar-collapse' : '.mobile-menu')?.focus()
    }
  }, [mobileOpen])
  const notify = (message: string) => { setToast(message); setToastId(id => id + 1) }
  const recordAudit = (action: string, resource: string, details = '') => setAudit(current => {
    const nextNumber = Math.max(8000, ...current.map(item => Number(item.id.replace('AUD-', '')))) + 1
    return [{ id: `AUD-${nextNumber}`, user: 'Maya Patel', action, resource, timestamp: 'Just now', ip: 'Backend pending', details }, ...current]
  })
  useEffect(() => { document.documentElement.dataset.theme = theme }, [theme])
  useEffect(() => { localStorage.setItem('oraf.sidebar', collapsed ? 'collapsed' : 'expanded') }, [collapsed])
  const isAuth = ['/login', '/forgot-password', '/reset-password', '/access-denied', '/session-expired'].includes(path)
  if (isAuth && !account) return <AuthPage key={path} path={path} navigate={navigate} />
  if (!allPaths.has(path)) return <NotFound navigate={navigate} />
  const unread = alerts.filter(alert => alert.status === 'Unread').length
  return <div className={`app-shell ${collapsed ? 'shell-collapsed' : ''}`}>
    <Sidebar account={account}
      collapsed={collapsed} setCollapsed={setCollapsed} mobileOpen={mobileOpen} closeMobile={() => setMobileOpen(false)}
      current={path} navigate={navigate} unread={account ? inbox?.count ?? 0 : unread} role={role}
      factory={factory} factoryNames={factoryNames} setFactory={setFactory}
    />
    <div className="main-column" inert={mobileOpen}>
      {account ? <header className="topbar">
        <div className="topbar-left"><IconButton className="mobile-menu" icon={Menu} label="Open navigation" aria-expanded={mobileOpen} aria-controls="primary-sidebar" onClick={() => setMobileOpen(true)} />
          <div className="breadcrumbs"><span>Workspace</span><span className="crumb-slash">/</span><b>{path === '/profile' ? 'My profile' : groups.flatMap(group => group.items).find(item => item.path === path)?.label ?? 'Workspace'}</b></div>
        </div>
        <div className="topbar-actions connected-actions">
          <span className="account-name">{account.full_name}</span>
          <NotificationBell key={path} inboxOnPage={path === '/alerts' && allowedPaths(account).has(path)}
            canListFactories={account.permissions.includes('factories.read')} />
          <IconButton icon={theme === 'dark' ? Sun : Moon} label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`} onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')} />
          <Button onClick={() => navigate('/profile')}>My profile</Button>
          <Button onClick={() => void logout().catch(() => notify('Sign-out could not be confirmed. Please retry.'))}>Sign out</Button>
        </div>
      </header> : <Topbar path={path} factory={factory} setFactory={setFactory} factoryNames={factoryNames} theme={theme} setTheme={setTheme} mobileOpen={mobileOpen} toggleMobile={() => setMobileOpen(open => !open)} incidents={incidents} cameras={cameras} alerts={alerts} navigate={navigate} role={role} setRole={setRole} />}
      <main className="content"><div className="content-inner">{account ? <ConnectedWorkspaceRouter
        key={`${path}${location.search}`}
        account={account}
        path={path}
        search={location.search}
        navigate={navigate}
        notify={notify}
        setFactory={setFactory}
        setFactoryNames={setFactoryNames}
        setZoneRecords={setZoneRecords}
      /> : path === '/profile' ? <ProfilePage notify={notify} /> : !rolePaths[role].has(path) ? <div className="permission-denied"><div className="auth-symbol"><ShieldAlert size={20} /></div><div className="eyebrow">ROLE PERMISSION PREVIEW</div><h1>Access is limited for {roleNames[role]}.</h1><p>This demo role does not include this workspace module. Select another role from the profile menu to preview its navigation. A backend must enforce production permissions.</p><Button variant="primary" onClick={() => navigate('/')}>Return to command center</Button></div> : <PageView key={`${path}${location.search}`} demoMode={demoMode} path={path} search={location.search} navigate={navigate} theme={theme} setTheme={setTheme} factory={factory} setFactory={setFactory} factoryNames={factoryNames} setFactoryNames={setFactoryNames} zoneRecords={zoneRecords} setZoneRecords={setZoneRecords} audit={audit} recordAudit={recordAudit} notify={notify} incidents={incidents} setIncidents={setIncidents} alerts={alerts} setAlerts={setAlerts} cameras={cameras} setCameras={setCameras} users={users} setUsers={setUsers} detections={detections} setDetections={setDetections} evidence={evidence} setEvidence={setEvidence} models={models} setModels={setModels} />}</div></main>
      <footer className="app-footer"><span><span className="footer-mark">O</span> ORAF-YOLO <span className="footer-divider">/</span> Industrial safety intelligence</span><span><i className="status-dot amber" />{account ? 'Authenticated workspace' : 'Demonstration workspace'}</span><span>Frontend integration scaffold</span></footer>
    </div>
    {toast && <Toast key={toastId} message={toast} onClose={() => setToast('')} />}
  </div>
}
