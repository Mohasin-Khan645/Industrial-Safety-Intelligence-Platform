import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { Plus, RefreshCw, Search, ShieldAlert } from 'lucide-react'
import { Button, Dialog, Drawer, EmptyState, PageHeading, Panel, TextField } from './components'
import { authenticated } from './services/auth'
import { loadCameraOptions, type ApiPage, type CameraOption } from './services/workplaceOptions'

type Detection = {
  id: string
  camera_id: string
  factory_id: string
  zone_id: string
  category: string
  detected_class: string
  confidence: number
  severity: string
  observed_at: string
  provenance: 'manual' | 'test' | 'external'
  review_status: string
  tracking_identifier: string | null
}
type Profile = { permissions: string[] }
const pageSize = 25
const provenanceOptions = ['manual', 'test', 'external'] as const

export function ConnectedDetectionPage({ search, notify, navigate }: { search: string; notify: (message: string) => void; navigate: (path: string) => void }) {
  const [items, setItems] = useState<Detection[]>([])
  const [total, setTotal] = useState(0)
  const [offset, setOffset] = useState(0)
  const [cameras, setCameras] = useState<CameraOption[]>([])
  const [permissions, setPermissions] = useState<string[]>([])
  const [q, setQ] = useState(new URLSearchParams(search).get('q') ?? '')
  const [status, setStatus] = useState('all')
  const [severity, setSeverity] = useState('all')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [selected, setSelected] = useState<Detection | null>(null)
  const [creating, setCreating] = useState(false)
  const [draft, setDraft] = useState({ camera_id: '', category: 'Safety', detected_class: '', confidence: '0.5', severity: 'medium', provenance: 'manual' as Detection['provenance'] })
  const canCreate = permissions.includes('detections.manage')
  const canReview = permissions.includes('detections.review')
  const cameraNames = useMemo(() => new Map(cameras.map(camera => [camera.id, `${camera.code} · ${camera.name}`])), [cameras])

  useEffect(() => {
    const controller = new AbortController()
    Promise.all([loadCameraOptions(controller.signal), authenticated<Profile>('/v1/auth/me', { signal: controller.signal })])
      .then(([cameraRows, profile]) => {
        if (controller.signal.aborted) return
        setCameras(cameraRows)
        setPermissions(profile.permissions)
      })
      .catch(cause => {
        if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : 'Detection options could not be loaded.')
      })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError('')
    const params = new URLSearchParams({ limit: String(pageSize), offset: String(offset), q })
    if (status !== 'all') params.set('review_status', status)
    if (severity !== 'all') params.set('severity', severity)
    authenticated<ApiPage<Detection>>(`/v1/detections?${params}`, { signal: controller.signal })
      .then(page => {
        if (!controller.signal.aborted) {
          setItems(page.items)
          setTotal(page.total)
        }
      })
      .catch(cause => {
        if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : 'Detection events could not be loaded.')
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [offset, q, severity, status])

  function changeFilter(change: () => void) {
    setOffset(0)
    change()
  }

  async function refresh(requestedOffset = offset) {
    setError('')
    // Changing the request key is unnecessary; this explicit signal refreshes the current page.
    const params = new URLSearchParams({ limit: String(pageSize), offset: String(requestedOffset), q })
    if (status !== 'all') params.set('review_status', status)
    if (severity !== 'all') params.set('severity', severity)
    setLoading(true)
    try {
      const page = await authenticated<ApiPage<Detection>>(`/v1/detections?${params}`)
      setItems(page.items)
      setTotal(page.total)
      setOffset(requestedOffset)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Detection events could not be loaded.')
    } finally {
      setLoading(false)
    }
  }

  async function review(item: Detection, next: 'verified' | 'dismissed') {
    try {
      const updated = await authenticated<Detection>(`/v1/detections/${item.id}`, { method: 'PATCH', body: JSON.stringify({ review_status: next }) })
      setItems(rows => rows.map(row => row.id === updated.id ? updated : row))
      if (selected?.id === item.id) setSelected(updated)
      notify(`Detection ${next}.`)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Review could not be saved.')
    }
  }

  async function create(event: FormEvent) {
    event.preventDefault()
    setError('')
    try {
      await authenticated('/v1/detections', { method: 'POST', body: JSON.stringify({ ...draft, confidence: Number(draft.confidence), observed_at: new Date().toISOString() }) })
      setCreating(false)
      setOffset(0)
      await refresh(0)
      notify(`Detection record created with ${draft.provenance} provenance. No inference was run.`)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Detection could not be created.')
    }
  }

  return <>
    <PageHeading eyebrow="OBSERVATION RECORDS · CONNECTED" title="Detection events" description="Inspect recorded observations and their declared provenance. This workspace does not run inference." actions={<><Button icon={RefreshCw} onClick={() => void refresh()}>Refresh</Button><Button variant="primary" icon={Plus} disabled={!canCreate || cameras.length === 0} onClick={() => { setDraft(current => ({ ...current, camera_id: cameras[0]?.id ?? '' })); setCreating(true) }}>Record event</Button></>}>
      <div className="demo-note"><ShieldAlert size={15} />Manually entered, test, and externally supplied observations are labeled by provenance. No model performance is implied.</div>
    </PageHeading>
    {error && <p className="form-error" role="alert">{error} <Button size="sm" variant="quiet" onClick={() => void refresh()}>Retry</Button></p>}
    <Panel title="Detection register" subtitle={`Factory access is applied by the API. ${total} records match these filters.`}>
      <div className="table-toolbar">
        <label className="table-search"><Search size={15} /><input aria-label="Search detections" value={q} onChange={event => changeFilter(() => setQ(event.target.value))} placeholder="Search class, category or tracking ID" /></label>
        <div className="table-filters"><select aria-label="Review status" value={status} onChange={event => changeFilter(() => setStatus(event.target.value))}><option value="all">All review states</option><option value="pending">Pending</option><option value="verified">Verified</option><option value="dismissed">Dismissed</option></select><select aria-label="Severity" value={severity} onChange={event => changeFilter(() => setSeverity(event.target.value))}><option value="all">All severities</option>{['low', 'medium', 'high', 'critical'].map(item => <option key={item}>{item}</option>)}</select></div>
      </div>
      {loading ? <p role="status">Loading detection records…</p> : items.length === 0 ? <EmptyState title="No detection records" description="Change the filters or record a clearly labeled observation." /> : <div className="table-wrap"><table><thead><tr>{['Observed', 'Category / class', 'Camera', 'Confidence', 'Severity', 'Provenance', 'Review', 'Actions'].map(item => <th key={item}>{item}</th>)}</tr></thead><tbody>{items.map(item => <tr key={item.id}><td>{new Date(item.observed_at).toLocaleString()}</td><td>{item.category} / {item.detected_class}</td><td>{cameraNames.get(item.camera_id) ?? 'Camera unavailable'}</td><td>{Math.round(item.confidence * 100)}%</td><td>{item.severity}</td><td>{item.provenance}</td><td>{item.review_status}</td><td><Button size="sm" variant="quiet" onClick={() => setSelected(item)}>Inspect</Button>{canReview && item.review_status === 'pending' && <><Button size="sm" variant="quiet" onClick={() => void review(item, 'verified')}>Verify</Button><Button size="sm" variant="quiet" onClick={() => void review(item, 'dismissed')}>Dismiss</Button></>}</td></tr>)}</tbody></table></div>}
      <nav className="pagination" aria-label="Detection pages"><Button size="sm" variant="quiet" disabled={offset === 0 || loading} onClick={() => setOffset(Math.max(0, offset - pageSize))}>Previous</Button><span>{total === 0 ? '0 records' : `${offset + 1}–${Math.min(offset + items.length, total)} of ${total}`}</span><Button size="sm" variant="quiet" disabled={offset + pageSize >= total || loading} onClick={() => setOffset(offset + pageSize)}>Next</Button></nav>
    </Panel>
    <Dialog open={creating} title="Record detection observation" description="This creates a metadata record only. No camera stream is opened and no model is run." onClose={() => setCreating(false)}><form className="dialog-form" onSubmit={create}>
      <label className="form-field"><span>Camera</span><select required value={draft.camera_id} onChange={event => setDraft(current => ({ ...current, camera_id: event.target.value }))}><option value="">Select a camera</option>{cameras.map(camera => <option key={camera.id} value={camera.id}>{camera.code} · {camera.name}</option>)}</select></label>
      <TextField label="Category" value={draft.category} onChange={value => setDraft(current => ({ ...current, category: value }))} required /><TextField label="Detected class" value={draft.detected_class} onChange={value => setDraft(current => ({ ...current, detected_class: value }))} required /><TextField label="Confidence (0–1)" type="number" value={draft.confidence} onChange={value => setDraft(current => ({ ...current, confidence: value }))} required /><label className="form-field"><span>Severity</span><select value={draft.severity} onChange={event => setDraft(current => ({ ...current, severity: event.target.value }))}>{['low', 'medium', 'high', 'critical'].map(item => <option key={item}>{item}</option>)}</select></label><label className="form-field"><span>Provenance</span><select value={draft.provenance} onChange={event => setDraft(current => ({ ...current, provenance: event.target.value as Detection['provenance'] }))}>{provenanceOptions.map(value => <option key={value}>{value}</option>)}</select></label><Button variant="primary" type="submit" disabled={!canCreate}>Save observation</Button>
    </form></Dialog>
    <Drawer open={Boolean(selected)} title={selected?.detected_class ?? 'Detection'} eyebrow="DETECTION RECORD" onClose={() => setSelected(null)}>{selected && <><div className="detail-grid">{Object.entries(selected).map(([key, value]) => <div key={key}><small>{key.replaceAll('_', ' ')}</small><b>{key === 'camera_id' ? cameraNames.get(String(value)) ?? 'Camera unavailable' : String(value ?? '—')}</b></div>)}</div><Button onClick={() => navigate(`/incidents?detection=${selected.id}`)}>Open incident workspace</Button></>}</Drawer>
  </>
}
