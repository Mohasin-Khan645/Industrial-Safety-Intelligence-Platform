import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import styles from './styles.css?raw'
import { MemoryRouter } from 'react-router-dom'
import App from './App'
import { cameras as demoCameras } from './data'

function mount(path: string) {
  localStorage.clear()
  localStorage.setItem('oraf.demoRole', JSON.stringify('ADMIN'))
  return render(<MemoryRouter initialEntries={[path]}><App mode="demo" /></MemoryRouter>)
}

describe('Desktop and tablet sidebar', () => {
  it('renders the expanded sidebar with branding, sections, workspace and profile', () => {
    mount('/')
    expect(screen.getByRole('button', { name: 'Collapse sidebar' }).getAttribute('aria-expanded')).toBe('true')
    expect(document.querySelector('.brand-copy strong')?.textContent).toBe('ORAF·YOLO')
    expect(screen.getByText('OPERATIONS')).toBeTruthy()
    expect(screen.getByText('FACILITIES')).toBeTruthy()
    expect(screen.getByText('Operations workspace')).toBeTruthy()
    expect(screen.getByText('Maya Patel')).toBeTruthy()
  })

  it('collapses and reopens from controls that stay available in both states', async () => {
    const user = userEvent.setup()
    // The original regression hid a working button in CSS.
    render(<style>{styles}</style>)
    mount('/')
    await user.click(screen.getByRole('button', { name: 'Collapse sidebar' }))
    const expand = screen.getByRole('button', { name: 'Expand sidebar' })
    expect(getComputedStyle(expand).display).not.toBe('none')
    expect(getComputedStyle(expand).visibility).toBe('visible')
    expect(getComputedStyle(document.querySelector('.workspace-switch > span')!).display).toBe('none')
    expect(getComputedStyle(screen.getByText('OPERATIONS')).display).toBe('none')
    expect(expand.querySelector('.lucide-panel-left-open')).toBeTruthy()
    expect(expand.getAttribute('aria-expanded')).toBe('false')
    expect(expand.title).toBe('Expand sidebar')
    await user.click(expand)
    expect(screen.getByRole('button', { name: 'Collapse sidebar' }).getAttribute('aria-expanded')).toBe('true')
    expect(getComputedStyle(document.querySelector('.workspace-switch > span')!).display).toBe('flex')
    expect(getComputedStyle(screen.getByText('OPERATIONS')).display).not.toBe('none')
    expect(expand.querySelector('.lucide-panel-left-close')).toBeTruthy()
  })

  it('keeps the current route and unread badge when navigating with compact icons', async () => {
    const user = userEvent.setup()
    mount('/')
    await user.click(screen.getByRole('button', { name: 'Collapse sidebar' }))
    const monitoring = screen.getByRole('button', { name: 'Live monitoring' })
    const alerts = screen.getByRole('button', { name: 'Alerts' })
    expect(alerts.getAttribute('aria-description')).toBe('2 unread')
    expect(within(alerts).getByText('2')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Command center' }).getAttribute('aria-current')).toBe('page')
    await user.click(monitoring)
    expect(screen.getByRole('heading', { name: 'Live monitoring' })).toBeTruthy()
    expect(monitoring.getAttribute('aria-current')).toBe('page')
    await user.click(screen.getByRole('button', { name: 'Expand sidebar' }))
    expect(monitoring.getAttribute('aria-current')).toBe('page')
    expect(screen.getByRole('heading', { name: 'Live monitoring' })).toBeTruthy()
  })

  it('shows the compact icon tooltip on keyboard focus', async () => {
    const user = userEvent.setup()
    mount('/monitoring')
    await user.click(screen.getByRole('button', { name: 'Collapse sidebar' }))
    await user.tab()
    expect(document.activeElement).toBe(screen.getByLabelText('Workspace facility'))
    await user.tab()
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Command center' }))
    // jsdom caches computed styles across focus changes. Apply the CSS to the focused DOM.
    render(<style>{styles}</style>)
    expect(screen.getByRole('tooltip').textContent).toBe('Command center')
  })

  it('keeps the workspace selector in sync with the top bar in both modes', async () => {
    const user = userEvent.setup()
    mount('/monitoring')
    const workspace = screen.getByLabelText<HTMLSelectElement>('Workspace facility')
    const topbar = screen.getByLabelText<HTMLSelectElement>('Select facility')
    await user.selectOptions(workspace, 'Foundry Complex')
    expect(topbar.value).toBe('Foundry Complex')
    await user.click(screen.getByRole('button', { name: 'Collapse sidebar' }))
    await user.selectOptions(topbar, 'North Assembly')
    expect(workspace.value).toBe('North Assembly')
    await user.selectOptions(workspace, 'All facilities')
    expect(topbar.value).toBe('All facilities')
  })

  it('restores the saved collapsed preference after the app remounts', async () => {
    const user = userEvent.setup()
    localStorage.setItem('oraf.demoRole', JSON.stringify('ADMIN'))
    const firstRender = render(<MemoryRouter initialEntries={['/monitoring']}><App mode="demo" /></MemoryRouter>)
    await user.click(screen.getByRole('button', { name: 'Collapse sidebar' }))
    expect(localStorage.getItem('oraf.sidebar')).toBe('collapsed')
    firstRender.unmount()
    render(<MemoryRouter initialEntries={['/monitoring']}><App mode="demo" /></MemoryRouter>)
    expect(screen.getByRole('button', { name: 'Expand sidebar' })).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Live monitoring' })).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Expand sidebar' }))
    expect(localStorage.getItem('oraf.sidebar')).toBe('expanded')
  })

  it('supports keyboard activation for both sidebar directions', async () => {
    const user = userEvent.setup()
    mount('/')
    const collapse = screen.getByRole('button', { name: 'Collapse sidebar' })
    collapse.focus()
    await user.keyboard('{Enter}')
    const expand = screen.getByRole('button', { name: 'Expand sidebar' })
    expect(expand.getAttribute('aria-expanded')).toBe('false')
    expect(document.activeElement).toBe(expand)
    await user.keyboard(' ')
    expect(screen.getByRole('button', { name: 'Collapse sidebar' }).getAttribute('aria-expanded')).toBe('true')
  })
})

describe('Mobile navigation drawer', () => {
  beforeEach(() => { vi.stubGlobal('innerWidth', 390) })
  afterEach(() => { vi.unstubAllGlobals() })

  it('opens a full drawer independently of compact mode and keeps keyboard focus inside', async () => {
    const user = userEvent.setup()
    localStorage.setItem('oraf.sidebar', 'collapsed')
    render(<MemoryRouter initialEntries={['/monitoring']}><App mode="demo" /></MemoryRouter>)
    const menu = screen.getByRole('button', { name: 'Open navigation' })
    await user.click(menu)
    const drawer = screen.getByRole('dialog', { name: 'Primary navigation' })
    expect(drawer.classList.contains('sidebar-collapsed')).toBe(false)
    expect(menu.closest('.main-column')?.hasAttribute('inert')).toBe(true)
    const close = within(drawer).getByRole('button', { name: 'Close navigation' })
    expect(document.activeElement).toBe(close)
    await user.tab({ shift: true })
    expect(document.activeElement).toBe(within(drawer).getByRole('button', { name: 'Maya Patel profile' }))
    await user.tab()
    expect(document.activeElement).toBe(close)
    await user.click(close)
    expect(document.activeElement).toBe(menu)
    expect(menu.closest('.main-column')?.hasAttribute('inert')).toBe(false)
    expect(localStorage.getItem('oraf.sidebar')).toBe('collapsed')
  })

  it('opens the mobile navigation drawer and closes it from the backdrop and after navigation', async () => {
    const user = userEvent.setup()
    mount('/')
    const menu = screen.getByRole('button', { name: 'Open navigation' })
    expect(menu.getAttribute('aria-expanded')).toBe('false')
    await user.click(menu)
    expect(screen.getByRole('dialog', { name: 'Primary navigation' }).getAttribute('aria-modal')).toBe('true')
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Close navigation' }))
    await user.click(screen.getByRole('button', { name: 'Dismiss navigation backdrop' }))
    expect(screen.queryByRole('dialog', { name: 'Primary navigation' })).toBeNull()
    expect(document.activeElement).toBe(menu)

    await user.click(screen.getByRole('button', { name: 'Open navigation' }))
    const drawer = screen.getByRole('dialog', { name: 'Primary navigation' })
    await user.click(within(drawer).getByRole('button', { name: 'Live monitoring' }))
    expect(screen.getByRole('heading', { name: 'Live monitoring' })).toBeTruthy()
    expect(screen.queryByRole('dialog', { name: 'Primary navigation' })).toBeNull()
  })

  it('dismisses the mobile navigation drawer with Escape', async () => {
    const user = userEvent.setup()
    mount('/')
    await user.click(screen.getByRole('button', { name: 'Open navigation' }))
    expect(screen.getByRole('dialog', { name: 'Primary navigation' })).toBeTruthy()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog', { name: 'Primary navigation' })).toBeNull()
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Open navigation' }))
    expect(document.body.style.overflow).toBe('')
  })

  it('closes a mobile drawer when the viewport returns to tablet width', async () => {
    const user = userEvent.setup()
    mount('/')
    await user.click(screen.getByRole('button', { name: 'Open navigation' }))
    expect(screen.getByRole('dialog', { name: 'Primary navigation' })).toBeTruthy()
    vi.stubGlobal('innerWidth', 768)
    fireEvent(window, new Event('resize'))
    expect(screen.queryByRole('dialog', { name: 'Primary navigation' })).toBeNull()
    expect(document.body.style.overflow).toBe('')
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Collapse sidebar' }))
  })
})

describe('ORAF-YOLO primary interactions', () => {
  it('creates an incident, records investigation notes and shares status with the audit trail', async () => {
    const user = userEvent.setup()
    mount('/incidents')
    await user.click(screen.getByRole('button', { name: 'Create incident' }))
    const dialog = screen.getByRole('dialog', { name: 'Create incident' })
    await user.type(within(dialog).getByLabelText(/Incident title/), 'Demo spill response')
    await user.selectOptions(within(dialog).getByLabelText('Severity'), 'Critical')
    await user.click(within(dialog).getByRole('button', { name: 'Create incident' }))
    expect(screen.getByText('Demo spill response')).toBeTruthy()

    await user.click(screen.getByText('Demo spill response'))
    const drawer = screen.getByRole('dialog', { name: 'Demo spill response' })
    await user.selectOptions(within(drawer).getByLabelText('Status'), 'Resolved')
    await user.type(within(drawer).getByLabelText('Add investigation note'), 'Area inspected by shift lead')
    await user.click(within(drawer).getByRole('button', { name: 'Add note' }))
    expect(within(drawer).getByText('Area inspected by shift lead')).toBeTruthy()

    await user.click(screen.getByRole('button', { name: 'Audit logs' }))
    expect(screen.getByText('Incident created', { selector: 'span' })).toBeTruthy()
    expect(screen.getByText('Incident status changed', { selector: 'span' })).toBeTruthy()
    expect(screen.getByText('Investigation note added', { selector: 'span' })).toBeTruthy()
  })

  it('acknowledges an alert and updates the unread count everywhere', async () => {
    const user = userEvent.setup()
    mount('/alerts')
    expect(screen.getByText('2 unread alerts')).toBeTruthy()
    const firstAlert = screen.getByText('ALT-0912').closest('tr')
    expect(firstAlert).toBeTruthy()
    await user.click(within(firstAlert as HTMLElement).getByRole('button', { name: 'Acknowledge' }))
    expect(screen.getByText('1 unread alerts')).toBeTruthy()
    expect(within(firstAlert as HTMLElement).getByText('Acknowledged')).toBeTruthy()
    await user.click(within(firstAlert as HTMLElement).getByRole('button', { name: 'Escalate' }))
    expect(within(firstAlert as HTMLElement).getByText('Escalated')).toBeTruthy()
    const persistedAlerts = JSON.parse(localStorage.getItem('oraf.alerts') ?? '[]') as Array<{ id: string; status: string }>
    expect(persistedAlerts.find(alert => alert.id === 'ALT-0912')?.status).toBe('Escalated')
  })

  it('creates camera metadata and shows the camera in monitoring search', async () => {
    const user = userEvent.setup()
    mount('/cameras')
    await user.click(screen.getByRole('button', { name: 'Register camera' }))
    const dialog = screen.getByRole('dialog', { name: 'Register camera' })
    await user.type(within(dialog).getByLabelText(/Camera name/), 'Demo camera 13')
    await user.type(within(dialog).getByLabelText('Location'), 'Demo building north wall')
    await user.selectOptions(within(dialog).getByLabelText('Factory'), 'North Assembly')
    await user.selectOptions(within(dialog).getByLabelText('Zone'), 'Assembly Line 2')
    await user.click(within(dialog).getByRole('button', { name: 'Register camera' }))
    expect(screen.getAllByText('Demo camera 13').length).toBeGreaterThan(0)

    await user.click(screen.getByRole('button', { name: 'Live monitoring' }))
    await user.type(screen.getByPlaceholderText('Find camera or zone'), 'Demo camera 13')
    expect(screen.getAllByText('Demo camera 13').length).toBeGreaterThan(0)
  }, 15000)

  it('adds a factory and zone to the shared user factory selector', async () => {
    const user = userEvent.setup()
    mount('/facilities')
    await user.click(screen.getByRole('button', { name: 'Add factory' }))
    let dialog = screen.getByRole('dialog', { name: 'Add factory' })
    await user.type(within(dialog).getByLabelText(/Factory name/), 'Demo Plant')
    await user.click(within(dialog).getByRole('button', { name: 'Add factory' }))
    expect(screen.getAllByRole('option', { name: 'Demo Plant' }).length).toBeGreaterThan(1)

    await user.click(screen.getByRole('button', { name: 'Create zone' }))
    dialog = screen.getByRole('dialog', { name: 'Create zone' })
    await user.type(within(dialog).getByLabelText(/Zone name/), 'Demo Zone')
    await user.selectOptions(within(dialog).getByLabelText('Factory'), 'Demo Plant')
    await user.click(within(dialog).getByRole('button', { name: 'Create zone' }))
    expect(screen.getAllByText('Demo Zone').length).toBeGreaterThan(1)

    await user.click(screen.getByRole('button', { name: 'Cameras' }))
    await user.click(screen.getByRole('button', { name: 'Register camera' }))
    dialog = screen.getByRole('dialog', { name: 'Register camera' })
    await user.type(within(dialog).getByLabelText(/Camera name/), 'Demo Plant camera')
    await user.selectOptions(within(dialog).getByLabelText('Factory'), 'Demo Plant')
    await user.selectOptions(within(dialog).getByLabelText('Zone'), 'Demo Zone')
    await user.click(within(dialog).getByRole('button', { name: 'Register camera' }))
    expect(screen.getByText('Demo Plant camera')).toBeTruthy()

    await user.click(screen.getByRole('button', { name: 'Users & permissions' }))
    await user.click(screen.getByRole('button', { name: 'Add user' }))
    dialog = screen.getByRole('dialog', { name: 'Add user' })
    expect(within(dialog).getByRole('option', { name: 'Demo Plant' })).toBeTruthy()
  }, 15000)

  it('persists model activation and local settings configuration', async () => {
    const user = userEvent.setup()
    mount('/models')
    const modelRow = screen.getByText('0.2.1-demo').closest('tr')
    expect(modelRow).toBeTruthy()
    await user.click(within(modelRow as HTMLElement).getByRole('button', { name: 'Select' }))
    await user.click(screen.getByRole('button', { name: 'Activate selected record' }))
    const dialog = screen.getByRole('dialog', { name: 'Activate model record?' })
    await user.click(within(dialog).getByRole('button', { name: 'Confirm activation' }))
    expect(within(modelRow as HTMLElement).getByText('Active')).toBeTruthy()
    fireEvent.change(screen.getByRole('slider', { name: 'Confidence threshold' }), { target: { value: '70' } })
    await user.click(screen.getByRole('button', { name: 'Save configuration' }))
    const modelConfig = JSON.parse(localStorage.getItem('oraf.modelConfig') ?? '{}') as { confidence?: number; iou?: number; imageSize?: string }
    expect(modelConfig).toMatchObject({ confidence: 70, iou: 45, imageSize: '640' })

    await user.click(screen.getByRole('button', { name: 'Audit logs' }))
    expect(screen.getByText('Model record activated', { selector: 'span' })).toBeTruthy()

    await user.click(screen.getByRole('button', { name: 'Settings' }))
    await user.clear(screen.getByLabelText('Workspace name'))
    await user.type(screen.getByLabelText('Workspace name'), 'Demo Safety Workspace')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))
    const settings = JSON.parse(localStorage.getItem('oraf.settings') ?? '{}') as { org?: string }
    expect(settings.org).toBe('Demo Safety Workspace')
    await user.click(screen.getByRole('button', { name: 'Theme' }))
    await user.selectOptions(screen.getByLabelText('Workspace theme'), 'light')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))
    expect(localStorage.getItem('oraf.theme')).toBe(JSON.stringify('light'))
  })

  it('persists evidence metadata and detection review across modules', async () => {
    const user = userEvent.setup()
    mount('/evidence')
    await user.click(screen.getByRole('button', { name: 'Add evidence' }))
    const evidenceInput = screen.getByLabelText('Choose evidence file') as HTMLInputElement
    await user.upload(evidenceInput, new File(['sample demo data'], 'demo-frame.png', { type: 'image/png' }))
    await user.click(screen.getByRole('button', { name: 'Save metadata' }))
    expect(screen.getByText('demo-frame.png')).toBeTruthy()
    const evidence = JSON.parse(localStorage.getItem('oraf.evidence') ?? '[]') as Array<{ file: string }>
    expect(evidence.some(item => item.file === 'demo-frame.png')).toBe(true)

    await user.click(screen.getByRole('button', { name: 'Detection intelligence' }))
    const firstVerify = screen.getAllByRole('button', { name: 'Verify' })[0]
    await user.click(firstVerify)
    const verifiedRow = screen.getByText('DET-4821').closest('tr')
    expect(verifiedRow).toBeTruthy()
    expect(within(verifiedRow as HTMLElement).getByText('Verified', { selector: 'span' })).toBeTruthy()
    const detections = JSON.parse(localStorage.getItem('oraf.detections') ?? '[]') as Array<{ id: string; verification: string }>
    expect(detections.find(item => item.id === 'DET-4821')?.verification).toBe('Verified')
  })

  it('closes dialogs with Escape and persists theme choice', async () => {
    const user = userEvent.setup()
    mount('/incidents')
    await user.click(screen.getByRole('button', { name: 'Create incident' }))
    const dialog = screen.getByRole('dialog', { name: 'Create incident' })
    const close = within(dialog).getByRole('button', { name: 'Close dialog' })
    expect(document.activeElement).toBe(close)
    await user.tab({ shift: true })
    const lastControl = within(dialog).getByRole('button', { name: 'Create incident' })
    expect(document.activeElement).toBe(lastControl)
    await user.tab()
    expect(document.activeElement).toBe(close)
    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Create incident' })).toBeNull())
    await user.click(screen.getByRole('button', { name: 'Switch to light theme' }))
    expect(document.documentElement.dataset.theme).toBe('light')
    expect(localStorage.getItem('oraf.theme')).toBe(JSON.stringify('light'))
  })

  it('applies dashboard period, category and facility filters to shared detection counts', async () => {
    const user = userEvent.setup()
    mount('/')
    const eventMetric = screen.getByText('Detection events').closest('.metric') as HTMLElement
    expect(eventMetric.textContent).toContain('3')
    await user.selectOptions(screen.getByLabelText('Date range'), '7 days')
    expect(eventMetric.textContent).toContain('5')
    await user.selectOptions(screen.getByLabelText('Category'), 'PPE compliance · demo')
    expect(eventMetric.textContent).toContain('2')
    await user.selectOptions(screen.getByLabelText('Select facility'), 'Foundry Complex')
    expect(eventMetric.textContent).toContain('1')
  })

  it('shows a newly created incident in the dashboard open metric', async () => {
    const user = userEvent.setup()
    mount('/incidents')
    await user.click(screen.getByRole('button', { name: 'Create incident' }))
    const dialog = screen.getByRole('dialog', { name: 'Create incident' })
    await user.type(within(dialog).getByLabelText(/Incident title/), 'Dashboard consistency incident')
    await user.click(within(dialog).getByRole('button', { name: 'Create incident' }))
    await user.click(screen.getByRole('button', { name: 'Command center' }))
    const openMetric = Array.from(document.querySelectorAll<HTMLElement>('.metric')).find(metric => metric.textContent?.includes('Open incidents')) as HTMLElement
    expect(openMetric.textContent).toContain('3')
  })

  it('opens the severity filtered incident queue from the dashboard donut legend', async () => {
    const user = userEvent.setup()
    mount('/')
    await user.click(screen.getByRole('button', { name: /Critical.*1.*50%/ }))
    expect(screen.getByRole('heading', { name: 'Incident management' })).toBeTruthy()
    expect(screen.getByLabelText('Filter severity')).toHaveProperty('value', 'Critical')
    expect(screen.getByText('INC-2407')).toBeTruthy()
    expect(screen.queryByText('INC-2408')).toBeNull()
  })

  it('opens the matching incident queue from a focused keyboard accessible donut segment', async () => {
    const user = userEvent.setup()
    mount('/')
    const segment = screen.getByRole('button', { name: /Critical: 1 of 2, 50 percent/ })
    segment.focus()
    expect(document.activeElement).toBe(segment)
    await user.keyboard('{Enter}')
    expect(screen.getByRole('heading', { name: 'Incident management' })).toBeTruthy()
    expect(screen.getByLabelText('Filter severity')).toHaveProperty('value', 'Critical')
  })

  it('keeps severity scope totals, status counts and percentages synchronized', async () => {
    const user = userEvent.setup()
    mount('/')
    await user.selectOptions(screen.getByLabelText('Date range'), '30 days')
    const metrics = document.querySelector('.severity-metrics') as HTMLElement
    expect(metrics.textContent).toContain('Total5')
    expect(metrics.textContent).toContain('Open3')
    expect(metrics.textContent).toContain('Resolved1')
    expect(metrics.textContent).toContain('False positive1')

    await user.selectOptions(screen.getByLabelText('Incident reporting scope'), 'Open incidents')
    expect(metrics.textContent).toContain('Total3')
    expect(metrics.textContent).toContain('Open3')
    expect(metrics.textContent).toContain('Resolved0')
    expect(metrics.textContent).toContain('False positive0')

    await user.selectOptions(screen.getByLabelText('Incident reporting scope'), 'Resolved incidents')
    expect(metrics.textContent).toContain('Total1')
    expect(metrics.textContent).toContain('Resolved1')
    expect(screen.getByRole('button', { name: /High.*1.*100%/ })).toBeTruthy()
  })

  it('keeps a zero-incident dashboard severity scope valid and explicit', async () => {
    const user = userEvent.setup()
    mount('/')
    await user.selectOptions(screen.getByLabelText('Incident severity'), 'Low')
    const metrics = document.querySelector('.severity-metrics') as HTMLElement
    expect(metrics.textContent).toContain('Total0')
    expect(metrics.textContent).toContain('Open0')
    expect(screen.getByText('No incidents in this scope')).toBeTruthy()
    expect(document.querySelector('.severity-donut')).toBeNull()
  })

  it('shows distinct local industrial stills in each selected monitoring layout', async () => {
    const user = userEvent.setup()
    mount('/monitoring')
    expect(document.querySelectorAll('.monitor-grid .preview-image')).toHaveLength(4)
    expect(screen.getAllByText(/DEMO STILL.*NOT LIVE/)).toHaveLength(4)
    const fourImageSources = Array.from(document.querySelectorAll<HTMLImageElement>('.monitor-grid .preview-image')).map(image => image.src)
    expect(new Set(fourImageSources).size).toBe(4)

    await user.click(screen.getByRole('button', { name: '1 camera layout' }))
    expect(document.querySelectorAll('.monitor-grid .preview-image')).toHaveLength(1)
    await user.click(screen.getByRole('button', { name: '9 camera layout' }))
    expect(document.querySelectorAll('.monitor-grid .preview-image')).toHaveLength(9)
    await user.click(screen.getByRole('button', { name: '16 camera layout' }))
    expect(document.querySelectorAll('.monitor-grid .preview-image')).toHaveLength(12)
    expect(screen.getAllByText('Unassigned camera slot')).toHaveLength(4)
  })

  it('filters monitoring records, opens camera detail and expands its illustrative detections', async () => {
    const user = userEvent.setup()
    mount('/monitoring')
    expect(screen.getAllByLabelText('Illustrative detection overlay').length).toBeGreaterThan(0)
    await user.click(screen.getByRole('button', { name: 'Hide overlays' }))
    expect(screen.queryByLabelText('Illustrative detection overlay')).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Show overlays' }))

    await user.selectOptions(screen.getByLabelText('Filter monitoring zone'), 'Loading Bay')
    expect(document.querySelectorAll('.monitor-grid .camera-preview')).toHaveLength(2)
    await user.type(screen.getByLabelText('Find camera or zone'), 'Dispatch')
    expect(document.querySelectorAll('.monitor-grid .camera-preview')).toHaveLength(1)
    await user.clear(screen.getByLabelText('Find camera or zone'))
    await user.selectOptions(screen.getByLabelText('Filter monitoring zone'), 'All zones')

    await user.click(screen.getAllByRole('button', { name: 'Camera details' })[0])
    const drawer = screen.getByRole('dialog', { name: 'Assembly East' })
    expect(within(drawer).getAllByText('disconnected').length).toBeGreaterThan(0)
    expect(within(drawer).getByText('demonstration')).toBeTruthy()
    expect(within(drawer).getAllByText(/PPE compliance/).length).toBeGreaterThan(0)
    await user.click(within(drawer).getByRole('button', { name: 'Expand camera' }))
    expect(screen.getByRole('region', { name: 'Expanded camera Assembly East' })).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Detection records' })).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Return to camera grid' }))
    expect(screen.getByRole('button', { name: '4 camera layout' })).toBeTruthy()
  })

  it('shows a designed fallback for cameras without a resolvable local preview image', () => {
    localStorage.clear()
    localStorage.setItem('oraf.demoRole', JSON.stringify('ADMIN'))
    localStorage.setItem('oraf.cameras', JSON.stringify([
      { ...demoCameras[0], previewAsset: 'missing-preview-asset', previewType: 'demonstration' },
      ...demoCameras.slice(1),
    ]))
    render(<MemoryRouter initialEntries={['/monitoring']}><App mode="demo" /></MemoryRouter>)
    expect(screen.getByText('Preview unavailable')).toBeTruthy()
    expect(screen.getByText('No local demonstration image is assigned to this camera.')).toBeTruthy()
  })

  it('shows maintenance camera hardware separately from its disconnected stream', async () => {
    const user = userEvent.setup()
    mount('/monitoring')
    await user.selectOptions(screen.getByLabelText('Filter monitoring state'), 'Maintenance')
    expect(screen.getAllByText('Press cell A')).toHaveLength(2)
    expect(document.querySelector('.camera-tile.maintenance .preview-hardware-maintenance')).toBeTruthy()
    expect(screen.getByText('Stream unavailable')).toBeTruthy()
    expect(screen.getByText(/DEMO STILL.*NOT LIVE/)).toBeTruthy()
  })

  it('disables a camera consistently in inventory and monitoring', async () => {
    const user = userEvent.setup()
    mount('/cameras')
    await user.type(screen.getByPlaceholderText('Search this workspace'), 'Assembly East')
    const cameraRow = screen.getByText('Assembly East').closest('tr') as HTMLElement
    await user.click(within(cameraRow).getByText('Assembly East'))
    await user.click(screen.getByRole('button', { name: 'Disable camera' }))
    await user.click(screen.getByRole('button', { name: 'Live monitoring' }))
    await user.selectOptions(screen.getByLabelText('Filter monitoring state'), 'Disabled')
    await user.type(screen.getByLabelText('Find camera or zone'), 'Assembly East')
    expect(document.querySelector('.camera-tile.disabled .preview-hardware-disabled')).toBeTruthy()
    expect(screen.getByText('Stream unavailable')).toBeTruthy()
    expect(screen.getByText('Disabled', { selector: '.badge' })).toBeTruthy()
  })

  it('edits camera metadata and confirms deletion before removing it', async () => {
    const user = userEvent.setup()
    mount('/cameras')
    await user.type(screen.getByPlaceholderText('Search this workspace'), 'Assembly East')
    await user.click(screen.getByText('Assembly East'))
    await user.click(screen.getByRole('button', { name: 'Edit camera' }))
    const editDialog = screen.getByRole('dialog', { name: 'Edit camera' })
    const nameField = within(editDialog).getByLabelText(/Camera name/)
    await user.clear(nameField)
    await user.type(nameField, 'Assembly East Edited')
    await user.click(within(editDialog).getByRole('button', { name: 'Save camera' }))
    expect(screen.getByText('Assembly East Edited')).toBeTruthy()
    await user.click(screen.getByText('Assembly East Edited'))
    await user.click(screen.getByRole('button', { name: 'Delete' }))
    const confirm = screen.getByRole('dialog', { name: 'Delete camera?' })
    expect(within(confirm).getByText('Assembly East Edited')).toBeTruthy()
    await user.click(within(confirm).getByRole('button', { name: 'Delete camera' }))
    const persisted = JSON.parse(localStorage.getItem('oraf.cameras') ?? '[]') as Array<{ id: string; name: string }>
    expect(persisted.some(item => item.id === 'CAM-001')).toBe(false)
    expect(screen.queryByText('Assembly East Edited')).toBeNull()
  }, 15000)

  it('filters detection events by confidence and period', async () => {
    const user = userEvent.setup()
    mount('/detections')
    await user.selectOptions(screen.getByLabelText('Confidence'), '90% and above')
    await user.selectOptions(screen.getByLabelText('Period'), 'Today')
    expect(screen.getByText('DET-4821')).toBeTruthy()
    expect(screen.queryByText('DET-4818')).toBeNull()
    expect(screen.queryByText('DET-4814')).toBeNull()
    expect(screen.getByText('1 records')).toBeTruthy()
  })

  it('links local evidence metadata to the related incident', async () => {
    const user = userEvent.setup()
    mount('/evidence')
    await user.click(screen.getByRole('button', { name: 'Add evidence' }))
    await user.upload(screen.getByLabelText('Choose evidence file'), new File(['metadata only'], 'linked-photo.png', { type: 'image/png' }))
    await user.selectOptions(screen.getByLabelText('Related incident'), 'INC-2407')
    await user.selectOptions(screen.getByLabelText('Related camera'), 'CAM-003')
    await user.click(screen.getByRole('button', { name: 'Save metadata' }))
    await user.click(screen.getByRole('button', { name: 'Incidents' }))
    await user.click(screen.getByText('INC-2407'))
    const drawer = screen.getByRole('dialog', { name: 'Loading bay access check' })
    expect(within(drawer).getByText('linked-photo.png')).toBeTruthy()
    const persisted = JSON.parse(localStorage.getItem('oraf.evidence') ?? '[]') as Array<{ file: string; incident: string; camera: string }>
    expect(persisted.find(item => item.file === 'linked-photo.png')).toMatchObject({ incident: 'INC-2407', camera: 'CAM-003' })
  })

  it('routes global search results to the matching camera module', async () => {
    const user = userEvent.setup()
    mount('/')
    await user.click(screen.getByRole('button', { name: /Search anything/ }))
    await user.type(screen.getByPlaceholderText('Search incidents, cameras, modules…'), 'CAM-001')
    await user.click(screen.getByRole('button', { name: /Assembly East/ }))
    expect(screen.getByRole('heading', { name: 'Camera management' })).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Open navigation' }))
    await user.click(screen.getByRole('button', { name: 'Command center' }))
    expect(screen.getByRole('heading', { name: 'Command center' })).toBeTruthy()
  })

  it('creates a user, changes role and status, and writes each action to audit', async () => {
    const user = userEvent.setup()
    mount('/users')
    await user.click(screen.getByRole('button', { name: 'Add user' }))
    const dialog = screen.getByRole('dialog', { name: 'Add user' })
    await user.type(within(dialog).getByLabelText(/Full name/), 'Demo User')
    await user.type(within(dialog).getByLabelText(/Email address/), 'demo.user@example.org')
    await user.selectOptions(within(dialog).getByLabelText('Role'), 'Supervisor')
    await user.click(within(dialog).getByRole('button', { name: 'Add user' }))
    const userRow = screen.getByText('Demo User').closest('tr')
    expect(userRow).toBeTruthy()
    await user.selectOptions(within(userRow as HTMLElement).getByLabelText('Role for Demo User'), 'Viewer')
    await user.click(within(userRow as HTMLElement).getByRole('button', { name: 'Deactivate' }))
    const deactivateDialog = screen.getByRole('dialog', { name: 'Deactivate user?' })
    await user.click(within(deactivateDialog).getByRole('button', { name: 'Deactivate user' }))
    expect(within(userRow as HTMLElement).getByText('Inactive')).toBeTruthy()

    await user.click(screen.getByRole('button', { name: 'Audit logs' }))
    expect(screen.getByText('User created', { selector: 'span' })).toBeTruthy()
    expect(screen.getByText('User role changed', { selector: 'span' })).toBeTruthy()
    expect(screen.getByText('User inactive', { selector: 'span' })).toBeTruthy()
  })

  it('changes role-based navigation visibility from the profile menu', async () => {
    const user = userEvent.setup()
    mount('/')
    await user.click(screen.getByRole('button', { name: 'Account menu' }))
    await user.click(screen.getByRole('button', { name: 'Operator' }))
    expect(screen.queryByRole('button', { name: 'Incidents' })).toBeNull()
    expect(screen.getByRole('button', { name: /Alerts/ })).toBeTruthy()
  })

  it('validates reset password length and confirmation before reporting success', async () => {
    const user = userEvent.setup()
    mount('/reset-password')
    await user.type(screen.getByLabelText('New password'), 'secure-pass-1')
    await user.type(screen.getByLabelText(/Confirm new password/), 'secure-pass-2')
    await user.click(screen.getByRole('button', { name: 'Update password' }))
    await waitFor(() => expect(screen.getByText('Passwords do not match.')).toBeTruthy(), { timeout: 1500 })
  })
})
