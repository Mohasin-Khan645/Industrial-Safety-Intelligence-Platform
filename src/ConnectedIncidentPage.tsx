import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { Plus, RefreshCw, Search } from 'lucide-react'
import { Button, Dialog, Drawer, EmptyState, PageHeading, Panel, TextField } from './components'
import { authenticated } from './services/auth'
import { loadCameraOptions, loadZoneOptions, type ApiPage, type CameraOption, type ZoneOption } from './services/workplaceOptions'

type Incident = { id: string; incident_number: string; factory_id: string; zone_id: string; camera_id: string | null; title: string; description: string | null; category: string; severity: string; priority: string; status: string; occurred_at: string; assigned_user_id: string | null; resolution_description: string | null }
type Detection = { id: string; camera_id: string; category: string; detected_class: string; confidence: number; severity: string; observed_at: string; provenance: string; review_status: string }
type TimelineItem = { id: string; kind: 'event' | 'note'; action: string | null; actor_id: string | null; created_at: string; metadata: Record<string, unknown> }
type Profile = { permissions: string[] }
const stages = ['open', 'triaged', 'investigating', 'resolved', 'closed']
const pageSize = 25

export function ConnectedIncidentPage({ search, notify }: { search: string; notify: (message: string) => void }) {
  const initial = new URLSearchParams(search)
  const [items, setItems] = useState<Incident[]>([])
  const [total, setTotal] = useState(0)
  const [offset, setOffset] = useState(0)
  const [zones, setZones] = useState<ZoneOption[]>([])
  const [cameras, setCameras] = useState<CameraOption[]>([])
  const [permissions, setPermissions] = useState<string[]>([])
  const [q, setQ] = useState(initial.get('q') ?? '')
  const [status, setStatus] = useState(initial.get('status') ?? 'all')
  const [severity, setSeverity] = useState(initial.get('severity')?.toLowerCase() ?? 'all')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [selected, setSelected] = useState<Incident | null>(null)
  const [timeline, setTimeline] = useState<TimelineItem[]>([])
  const [timelineLoading, setTimelineLoading] = useState(false)
  const [timelineError, setTimelineError] = useState('')
  const [linkedDetections, setLinkedDetections] = useState<Detection[]>([])
  const [linkableDetections, setLinkableDetections] = useState<Detection[]>([])
  const [detectionChoice, setDetectionChoice] = useState('')
  const [note, setNote] = useState('')
  const [assignee, setAssignee] = useState('')
  const [creating, setCreating] = useState(false)
  const [draft, setDraft] = useState({ title: '', category: '', severity: 'medium', priority: 'normal', zone_id: '', camera_id: '', description: '' })
  const canManage = permissions.includes('incidents.manage')
  const canAssign = permissions.includes('incidents.assign')
  const zoneById = useMemo(() => new Map(zones.map(zone => [zone.id, `${zone.factory_name} · ${zone.building_name} · ${zone.floor_name} · ${zone.code} · ${zone.name}`])), [zones])
  const cameraById = useMemo(() => new Map(cameras.map(camera => [camera.id, `${camera.code} · ${camera.name}`])), [cameras])
  const eligibleCameras = cameras.filter(camera => !draft.zone_id || camera.zone_id === draft.zone_id)
  const activeDetailController = useIncidentDetailController()

  useEffect(() => {
    const controller = new AbortController()
    Promise.all([loadZoneOptions(controller.signal), loadCameraOptions(controller.signal), authenticated<Profile>('/v1/auth/me', { signal: controller.signal })])
      .then(([zoneRows, cameraRows, profile]) => {
        if (controller.signal.aborted) return
        setZones(zoneRows)
        setCameras(cameraRows)
        setPermissions(profile.permissions)
        if (zoneRows.length) setDraft(current => ({ ...current, zone_id: current.zone_id || zoneRows[0].id }))
      })
      .catch(cause => { if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : 'Incident options could not be loaded.') })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError('')
    const query = new URLSearchParams({ limit: String(pageSize), offset: String(offset), q })
    if (status !== 'all') query.set('status', status)
    if (severity !== 'all') query.set('severity', severity)
    authenticated<ApiPage<Incident>>(`/v1/incidents?${query}`, { signal: controller.signal })
      .then(page => {
        if (controller.signal.aborted) return
        setItems(page.items)
        setTotal(page.total)
      })
      .catch(cause => { if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : 'Incidents could not be loaded.') })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [offset, q, severity, status])

  function changeFilter(change: () => void) {
    setOffset(0)
    change()
  }

  async function refreshList(requestedOffset = offset) {
    setError('')
    setLoading(true)
    const query = new URLSearchParams({ limit: String(pageSize), offset: String(requestedOffset), q })
    if (status !== 'all') query.set('status', status)
    if (severity !== 'all') query.set('severity', severity)
    try {
      const page = await authenticated<ApiPage<Incident>>(`/v1/incidents?${query}`)
      setItems(page.items)
      setTotal(page.total)
      setOffset(requestedOffset)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Incidents could not be loaded.')
    } finally {
      setLoading(false)
    }
  }

  async function refreshDetails(incident: Incident, signal?: AbortSignal) {
    setTimelineLoading(true)
    setTimelineError('')
    try {
      const [freshIncident, timelineRows, linkedRows, detectionPage] = await Promise.all([
        authenticated<Incident>(`/v1/incidents/${incident.id}`, { signal }),
        authenticated<TimelineItem[]>(`/v1/incidents/${incident.id}/timeline`, { signal }),
        authenticated<Detection[]>(`/v1/incidents/${incident.id}/detections`, { signal }),
        authenticated<ApiPage<Detection>>(`/v1/detections?factory_id=${incident.factory_id}&zone_id=${incident.zone_id}&limit=100&offset=0`, { signal }),
      ])
      if (signal?.aborted) return
      setSelected(freshIncident)
      setTimeline(timelineRows)
      setLinkedDetections(linkedRows)
      setLinkableDetections(detectionPage.items)
      setAssignee(freshIncident.assigned_user_id ?? '')
    } catch (cause) {
      if (!signal?.aborted) setTimelineError(cause instanceof Error ? cause.message : 'Incident details could not be loaded.')
    } finally {
      if (!signal?.aborted) setTimelineLoading(false)
    }
  }

  function inspect(incident: Incident) {
    activeDetailController.current?.abort()
    setSelected(incident)
    setTimeline([])
    const controller = new AbortController()
    activeDetailController.current = controller
    void refreshDetails(incident, controller.signal)
  }

  async function reloadDetails(incident: Incident) {
    activeDetailController.current?.abort()
    const controller = new AbortController()
    activeDetailController.current = controller
    await refreshDetails(incident, controller.signal)
  }

  async function create(event: FormEvent) {
    event.preventDefault()
    setError('')
    try {
      await authenticated('/v1/incidents', { method: 'POST', body: JSON.stringify({ ...draft, camera_id: draft.camera_id || null, occurred_at: new Date().toISOString() }) })
      setCreating(false)
      setOffset(0)
      await refreshList(0)
      notify('Incident created and added to the server investigation timeline.')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Incident could not be created.')
    }
  }

  async function changeStatus(incident: Incident, next: string) {
    const resolution_description = next === 'resolved' ? window.prompt('Resolution details (required):')?.trim() : undefined
    if (next === 'resolved' && !resolution_description) return
    try {
      await authenticated(`/v1/incidents/${incident.id}/status`, { method: 'PATCH', body: JSON.stringify({ status: next, ...(resolution_description ? { resolution_description } : {}) }) })
      await refreshList()
      if (selected?.id === incident.id) await reloadDetails({ ...incident, status: next })
      notify(`${incident.incident_number} moved to ${next}.`)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Incident status could not be changed.')
    }
  }

  function canTransition(next: string) {
    if (next === 'resolved') return permissions.includes('incidents.resolve')
    if (next === 'closed') return permissions.includes('incidents.close')
    return canManage
  }

  async function assignIncident(event: FormEvent) {
    event.preventDefault()
    if (!selected || !canAssign) return
    const assigned_user_id = assignee.trim() || null
    try {
      await authenticated(`/v1/incidents/${selected.id}/assignment`, { method: 'PATCH', body: JSON.stringify({ assigned_user_id }) })
      await reloadDetails(selected)
      await refreshList()
      notify(assigned_user_id ? 'Incident assignment updated.' : 'Incident unassigned.')
    } catch (cause) {
      setTimelineError(cause instanceof Error ? cause.message : 'Incident assignment could not be updated.')
    }
  }

  async function addNote(event: FormEvent) {
    event.preventDefault()
    if (!selected || !note.trim()) return
    try {
      await authenticated(`/v1/incidents/${selected.id}/notes`, { method: 'POST', body: JSON.stringify({ content: note.trim() }) })
      setNote('')
      await reloadDetails(selected)
      notify('Investigation note added to the server timeline.')
    } catch (cause) {
      setTimelineError(cause instanceof Error ? cause.message : 'Note could not be saved.')
    }
  }

  async function linkDetection(event: FormEvent) {
    event.preventDefault()
    if (!selected || !detectionChoice) return
    try {
      await authenticated(`/v1/incidents/${selected.id}/detections`, { method: 'POST', body: JSON.stringify({ detection_id: detectionChoice }) })
      setDetectionChoice('')
      await reloadDetails(selected)
      notify('Detection linked to incident.')
    } catch (cause) {
      setTimelineError(cause instanceof Error ? cause.message : 'Detection could not be linked.')
    }
  }

  async function unlinkDetection(detectionId: string) {
    if (!selected) return
    try {
      await authenticated(`/v1/incidents/${selected.id}/detections/${detectionId}`, { method: 'DELETE' })
      await refreshDetails(selected)
      notify('Detection unlinked from incident.')
    } catch (cause) {
      setTimelineError(cause instanceof Error ? cause.message : 'Detection could not be unlinked.')
    }
  }

  return <>
    <PageHeading eyebrow="CASE MANAGEMENT · CONNECTED" title="Incident investigations" description="Track factory scoped incidents, lifecycle transitions, assignments and server recorded investigation notes." actions={<><Button icon={RefreshCw} onClick={() => void refreshList()}>Refresh</Button><Button variant="primary" icon={Plus} disabled={!canManage || zones.length === 0} onClick={() => setCreating(true)}>Create incident</Button></>} />
    {error && <p className="form-error" role="alert">{error} <Button size="sm" variant="quiet" onClick={() => void refreshList()}>Retry</Button></p>}
    <Panel title="Incident register" subtitle={`${total} records match these filters. Status changes and notes are recorded by the server.`}>
      <div className="table-toolbar"><label className="table-search"><Search size={15} /><input aria-label="Search incidents" value={q} onChange={event => changeFilter(() => setQ(event.target.value))} placeholder="Search case number, title or category" /></label><div className="table-filters"><select aria-label="Incident status" value={status} onChange={event => changeFilter(() => setStatus(event.target.value))}><option value="all">All statuses</option>{stages.map(item => <option key={item}>{item}</option>)}</select><select aria-label="Incident severity" value={severity} onChange={event => changeFilter(() => setSeverity(event.target.value))}><option value="all">All severities</option>{['low', 'medium', 'high', 'critical'].map(item => <option key={item}>{item}</option>)}</select></div></div>
      {loading ? <p role="status">Loading incidents…</p> : items.length === 0 ? <EmptyState title="No incidents in this scope" description="Change the filters or create an incident for an accessible zone." /> : <div className="table-wrap"><table><thead><tr>{['Case', 'Title', 'Severity', 'Priority', 'Status', 'Occurred', 'Actions'].map(item => <th key={item}>{item}</th>)}</tr></thead><tbody>{items.map(incident => { const next = incident.status === 'closed' || incident.status === 'resolved' ? 'investigating' : stages[stages.indexOf(incident.status) + 1]; return <tr key={incident.id}><td>{incident.incident_number}</td><td>{incident.title}</td><td>{incident.severity}</td><td>{incident.priority}</td><td>{incident.status}</td><td>{new Date(incident.occurred_at).toLocaleString()}</td><td><Button size="sm" variant="quiet" onClick={() => inspect(incident)}>Investigate</Button>{next && canTransition(next) && <Button size="sm" variant="quiet" onClick={() => void changeStatus(incident, next)}>{next === 'investigating' && ['closed', 'resolved'].includes(incident.status) ? 'Reopen' : next === 'resolved' ? 'Resolve' : next === 'closed' ? 'Close' : 'Advance'}</Button>}</td></tr> })}</tbody></table></div>}
      <nav className="pagination" aria-label="Incident pages"><Button size="sm" variant="quiet" disabled={offset === 0 || loading} onClick={() => setOffset(Math.max(0, offset - pageSize))}>Previous</Button><span>{total === 0 ? '0 records' : `${offset + 1}–${Math.min(offset + items.length, total)} of ${total}`}</span><Button size="sm" variant="quiet" disabled={offset + pageSize >= total || loading} onClick={() => setOffset(offset + pageSize)}>Next</Button></nav>
    </Panel>
    <Dialog open={creating} title="Create incident" description="The incident is linked to an active zone. Camera association is optional. No camera stream or model inference is started." onClose={() => setCreating(false)}><form className="dialog-form" onSubmit={create}>
      <TextField label="Title" value={draft.title} onChange={value => setDraft(current => ({ ...current, title: value }))} required /><TextField label="Category" value={draft.category} onChange={value => setDraft(current => ({ ...current, category: value }))} required />
      <label className="form-field"><span>Zone</span><select required value={draft.zone_id} onChange={event => setDraft(current => ({ ...current, zone_id: event.target.value, camera_id: '' }))}>{zones.map(zone => <option key={zone.id} value={zone.id}>{zone.factory_name} · {zone.building_name} · {zone.floor_name} · {zone.code} · {zone.name}</option>)}</select></label>
      <label className="form-field"><span>Camera (optional)</span><select value={draft.camera_id} onChange={event => setDraft(current => ({ ...current, camera_id: event.target.value }))}><option value="">No camera associated</option>{eligibleCameras.map(camera => <option key={camera.id} value={camera.id}>{camera.code} · {camera.name}</option>)}</select></label>
      <label className="form-field"><span>Severity</span><select value={draft.severity} onChange={event => setDraft(current => ({ ...current, severity: event.target.value }))}>{['low', 'medium', 'high', 'critical'].map(item => <option key={item}>{item}</option>)}</select></label><label className="form-field"><span>Priority</span><select value={draft.priority} onChange={event => setDraft(current => ({ ...current, priority: event.target.value }))}>{['low', 'normal', 'high', 'urgent'].map(item => <option key={item}>{item}</option>)}</select></label><TextField label="Description" value={draft.description} onChange={value => setDraft(current => ({ ...current, description: value }))} /><Button type="submit" variant="primary" disabled={!canManage}>Create incident</Button>
    </form></Dialog>
    <Drawer open={Boolean(selected)} title={selected?.title ?? 'Incident'} eyebrow={selected?.incident_number ?? ''} onClose={() => { activeDetailController.current?.abort(); setSelected(null) }}>{selected && <>
      {timelineError && <p className="form-error" role="alert">{timelineError} <Button size="sm" variant="quiet" onClick={() => void reloadDetails(selected)}>Retry</Button></p>}
      <div className="detail-grid">{[['Status', selected.status], ['Severity', selected.severity], ['Priority', selected.priority], ['Occurred', new Date(selected.occurred_at).toLocaleString()], ['Zone', zoneById.get(selected.zone_id) ?? 'Zone unavailable'], ['Camera', selected.camera_id ? cameraById.get(selected.camera_id) ?? 'Camera unavailable' : 'None'], ['Assignee', selected.assigned_user_id ?? 'Unassigned'], ['Description', selected.description ?? '—']].map(([key, value]) => <div key={key}><small>{key}</small><b>{value}</b></div>)}</div>
      {canAssign && <Panel title="Assignment" subtitle="Enter the user ID provided by your administrator, or clear it to unassign."><form className="dialog-form" onSubmit={assignIncident}><TextField label="Assignee user ID" value={assignee} onChange={setAssignee} /><Button variant="primary" type="submit">Save assignment</Button></form></Panel>}
      <Panel title="Linked detections" subtitle="Links are restricted to the incident factory and zone.">{linkedDetections.length ? linkedDetections.map(row => <article className="settings-row" key={row.id}><span>{row.category} · {row.detected_class} · {row.provenance}<small>{row.id} · {new Date(row.observed_at).toLocaleString()}</small></span>{canManage && <Button size="sm" variant="quiet" onClick={() => void unlinkDetection(row.id)}>Unlink</Button>}</article>) : <p>No detections linked.</p>}{canManage && <form className="dialog-form" onSubmit={linkDetection}><label className="form-field"><span>Detection</span><select value={detectionChoice} onChange={event => setDetectionChoice(event.target.value)}><option value="">Select a detection</option>{linkableDetections.filter(row => !linkedDetections.some(linked => linked.id === row.id)).map(row => <option key={row.id} value={row.id}>{row.category} · {row.detected_class} · {new Date(row.observed_at).toLocaleString()}</option>)}</select></label><Button variant="primary" type="submit" disabled={!detectionChoice}>Link detection</Button></form>}</Panel>
      <Panel title="Investigation timeline" subtitle="Chronological events and notes returned by the incident timeline endpoint.">{timelineLoading ? <p role="status">Loading investigation timeline…</p> : timeline.length === 0 ? <EmptyState title="No timeline events" description="The server has not returned any timeline events for this incident." /> : timeline.map(item => <article className="settings-row" key={`${item.kind}-${item.id}`}><span>{item.kind === 'note' ? String(item.metadata.content ?? 'Investigation note') : (item.action ?? 'Incident event').replaceAll('_', ' ')}<small>{new Date(item.created_at).toLocaleString()} · {item.actor_id ?? 'System'}</small></span></article>)}{canManage && <form className="dialog-form" onSubmit={addNote}><TextField label="Add investigation note" value={note} onChange={setNote} required /><Button variant="primary" type="submit">Add note</Button></form>}</Panel>
    </>}</Drawer>
  </>
}

function useIncidentDetailController() {
  const controller = useMemo(() => ({ current: null as AbortController | null }), [])
  useEffect(() => () => controller.current?.abort(), [controller])
  return controller
}
