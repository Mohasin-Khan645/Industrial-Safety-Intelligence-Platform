import { useEffect, useState, type FormEvent } from 'react'
import { Plus, RefreshCw, ShieldCheck, Video } from 'lucide-react'
import { Badge, Button, Dialog, Drawer, EmptyState, PageHeading, Panel, SelectField, TextField } from './components'
import { authenticated } from './services/auth'

type Page<T> = { items: T[]; total: number; limit: number; offset: number }
type CameraItem = {
  id: string
  code: string
  name: string
  description: string | null
  camera_type: 'fixed' | 'dome' | 'bullet' | 'ptz' | 'thermal' | 'other'
  manufacturer: string | null
  model_name: string | null
  serial_number: string | null
  factory_id: string
  zone_id: string
  connection_protocol: string | null
  operational_status: 'active' | 'inactive' | 'maintenance' | 'archived'
  connectivity_status: 'online' | 'offline' | 'unknown'
  enabled: boolean
  installed_at: string | null
  last_connectivity_check_at: string | null
}
type ZoneOption = { id: string; factory_id: string; label: string }
type CameraDraft = { code: string; name: string; zone_id: string; camera_type: CameraItem['camera_type']; description: string; manufacturer: string; model_name: string; serial_number: string }
const emptyDraft: CameraDraft = { code: '', name: '', zone_id: '', camera_type: 'fixed', description: '', manufacturer: '', model_name: '', serial_number: '' }
const cameraTypes = ['fixed', 'dome', 'bullet', 'ptz', 'thermal', 'other']

export function ConnectedCameraPage({ notify }: { notify: (message: string) => void }) {
  const [cameras, setCameras] = useState<CameraItem[]>([])
  const [zones, setZones] = useState<ZoneOption[]>([])
  const [selected, setSelected] = useState<CameraItem | null>(null)
  const [permissions, setPermissions] = useState<string[]>([])
  const [total, setTotal] = useState(0)
  const [offset, setOffset] = useState(0)
  const [q, setQ] = useState('')
  const [typeFilter, setTypeFilter] = useState('all')
  const [factoryFilter, setFactoryFilter] = useState('all')
  const [zoneFilter, setZoneFilter] = useState('all')
  const [operationalFilter, setOperationalFilter] = useState('all')
  const [connectivityFilter, setConnectivityFilter] = useState('all')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [cameraOpen, setCameraOpen] = useState(false)
  const [connectionOpen, setConnectionOpen] = useState(false)
  const [editing, setEditing] = useState<CameraItem | null>(null)
  const [draft, setDraft] = useState<CameraDraft>(emptyDraft)
  const [connection, setConnection] = useState({ protocol: 'rtsp', hostname: '', port: '554', stream_path: '', source_ref: '', auth_config_ref: '', timeout_seconds: '5', credentials: '' })
  const canManage = permissions.includes('cameras.manage')
  const canConfigure = permissions.includes('cameras.configure')

  async function loadZones() {
    const allPages = async <T,>(path: string) => {
      const items: T[] = []
      let offset = 0
      let total = 0
      do {
        const result = await authenticated<Page<T>>(`${path}?limit=100&offset=${offset}`)
        items.push(...result.items)
        total = result.total
        offset += result.limit
      } while (offset < total)
      return items
    }
    const factories = await allPages<{ id: string; code: string; name: string; status: string }>(
      '/v1/factories',
    )
    const all: ZoneOption[] = []
    for (const factory of factories.filter(item => item.status === 'active')) {
      const buildings = await allPages<{ id: string; code: string; name: string; status: string }>(
        `/v1/factories/${factory.id}/buildings`,
      )
      for (const building of buildings.filter(item => item.status === 'active')) {
        const floors = await allPages<{ id: string; code: string; name: string; status: string }>(
          `/v1/buildings/${building.id}/floors`,
        )
        for (const floor of floors.filter(item => item.status === 'active')) {
          const result = await allPages<{ id: string; code: string; name: string; status: string }>(
            `/v1/floors/${floor.id}/zones`,
          )
          all.push(
            ...result
              .filter(zone => zone.status === 'active')
              .map(zone => ({
                id: zone.id,
                factory_id: factory.id,
                label: `${factory.name} / ${building.name} / ${floor.name} / ${zone.code} · ${zone.name}`,
              })),
          )
        }
      }
    }
    setZones(all)
  }

  async function load(nextOffset = offset) {
    setLoading(true)
    setError('')
    try {
      const params = new URLSearchParams({ limit: '25', offset: String(nextOffset), q })
      if (typeFilter !== 'all') params.set('camera_type', typeFilter)
      if (factoryFilter !== 'all') params.set('factory_id', factoryFilter)
      if (zoneFilter !== 'all') params.set('zone_id', zoneFilter)
      if (operationalFilter !== 'all') params.set('operational_status', operationalFilter)
      if (connectivityFilter !== 'all') params.set('connectivity_status', connectivityFilter)
      const [profile, result] = await Promise.all([
        authenticated<{ permissions: string[] }>('/v1/auth/me'),
        authenticated<Page<CameraItem>>(`/v1/cameras?${params.toString()}`),
      ])
      setPermissions(profile.permissions)
      setCameras(result.items)
      setTotal(result.total)
      setOffset(nextOffset)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Camera inventory could not be loaded.')
    } finally { setLoading(false) }
  }

  useEffect(() => { void loadZones().catch(cause => setError(cause instanceof Error ? cause.message : 'Facility options could not be loaded.')) }, [])
  useEffect(() => { void load(0) }, [q, typeFilter, factoryFilter, zoneFilter, operationalFilter, connectivityFilter])

  const openCreate = () => {
    setEditing(null)
    setDraft({ ...emptyDraft, zone_id: zones[0]?.id ?? '' })
    setError('')
    setCameraOpen(true)
  }
  const openEdit = (camera: CameraItem) => {
    setEditing(camera)
    setDraft({ code: camera.code, name: camera.name, zone_id: camera.zone_id, camera_type: camera.camera_type, description: camera.description ?? '', manufacturer: camera.manufacturer ?? '', model_name: camera.model_name ?? '', serial_number: camera.serial_number ?? '' })
    setCameraOpen(true)
    setSelected(null)
  }
  const closeConnection = () => {
    setConnectionOpen(false)
    setConnection(current => ({ ...current, credentials: '' }))
  }

  async function saveCamera(event: FormEvent) {
    event.preventDefault()
    setSaving(true)
    setError('')
    const payload = { ...draft, code: draft.code.trim().toUpperCase(), name: draft.name.trim(), description: draft.description || null, manufacturer: draft.manufacturer || null, model_name: draft.model_name || null, serial_number: draft.serial_number || null }
    try {
      const path = editing ? `/v1/cameras/${editing.id}` : '/v1/cameras'
      const result = await authenticated<CameraItem>(path, { method: editing ? 'PATCH' : 'POST', body: JSON.stringify(payload) })
      setCameraOpen(false)
      setDraft(emptyDraft)
      await load(offset)
      notify(editing ? `${result.code} updated.` : `${result.code} registered. Connectivity remains unknown until a real probe runs.`)
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Camera could not be saved.') }
    finally { setSaving(false) }
  }

  async function setEnabled(camera: CameraItem) {
    try {
      const updated = await authenticated<CameraItem>(`/v1/cameras/${camera.id}/enabled`, { method: 'PATCH', body: JSON.stringify({ enabled: !camera.enabled }) })
      setSelected(updated)
      await load(offset)
      notify(`${updated.code} ${updated.enabled ? 'enabled' : 'disabled'}. Connectivity was not changed.`)
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Camera setting could not be changed.') }
  }

  async function setOperational(camera: CameraItem) {
    const operational_status = camera.operational_status === 'maintenance' ? 'active' : 'maintenance'
    try {
      const updated = await authenticated<CameraItem>(`/v1/cameras/${camera.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ operational_status }),
      })
      setSelected(updated)
      await load(offset)
      notify(`${updated.code} marked ${operational_status}. Connectivity was not changed.`)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Operational status could not be changed.')
    }
  }

  async function archive(camera: CameraItem) {
    if (!window.confirm(`Archive ${camera.code}? It will be disabled and retained for history.`)) return
    try { await authenticated(`/v1/cameras/${camera.id}`, { method: 'DELETE' }); setSelected(null); await load(offset); notify(`${camera.code} archived.`) }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Camera could not be archived.') }
  }

  async function saveConnection(event: FormEvent) {
    event.preventDefault()
    if (!selected) return
    setSaving(true)
    setError('')
    const payload = { protocol: connection.protocol, hostname: connection.hostname.trim(), port: connection.port ? Number(connection.port) : null, stream_path: connection.stream_path || null, source_ref: connection.source_ref || null, auth_config_ref: connection.auth_config_ref || null, timeout_seconds: Number(connection.timeout_seconds), ...(connection.credentials ? { credentials: connection.credentials } : {}) }
    try {
      await authenticated(`/v1/cameras/${selected.id}/connection`, { method: 'PATCH', body: JSON.stringify(payload) })
      setConnection(current => ({ ...current, credentials: '' }))
      closeConnection()
      setSelected(null)
      notify('Connection metadata saved. No stream probe was run.')
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Connection settings could not be saved.') }
    finally { setSaving(false) }
  }

  async function openConnection() {
    if (!selected) return
    setError('')
    try {
      const result = await authenticated<{
        protocol: string
        hostname: string
        port: number | null
        stream_path: string | null
        source_ref: string | null
        auth_config_ref: string | null
        timeout_seconds: number
      }>(`/v1/cameras/${selected.id}/connection`)
      setConnection({
        protocol: result.protocol,
        hostname: result.hostname,
        port: result.port === null ? '' : String(result.port),
        stream_path: result.stream_path ?? '',
        source_ref: result.source_ref ?? '',
        auth_config_ref: result.auth_config_ref ?? '',
        timeout_seconds: String(result.timeout_seconds),
        credentials: '',
      })
    } catch (cause) {
      if (!(cause instanceof Error) || !('status' in cause) || cause.status !== 404) {
        setError(cause instanceof Error ? cause.message : 'Connection settings could not be loaded.')
        return
      }
      setConnection({ protocol: selected.connection_protocol ?? 'rtsp', hostname: '', port: '554', stream_path: '', source_ref: '', auth_config_ref: '', timeout_seconds: '5', credentials: '' })
    }
    setConnectionOpen(true)
  }

  return <>
    <PageHeading eyebrow="DEVICE INVENTORY · CONNECTED" title="Camera management" description="Manage registered camera metadata. Stream connectivity is unknown until a trusted worker reports a real probe." actions={<><Button icon={RefreshCw} onClick={() => void load(0)}>Refresh</Button><Button variant="primary" icon={Plus} disabled={!canManage} onClick={openCreate}>Register camera</Button></>}>
      <div className="demo-note"><span className="status-dot amber" />No live preview or camera connection probe is implemented in B5.</div>
    </PageHeading>
    {error && <p className="form-error" role="alert">{error}</p>}
    <Panel title="Camera inventory" subtitle={`${total} camera records · disabled and connectivity states are independent`}>
      <div className="table-toolbar"><label className="table-search"><input aria-label="Search cameras" value={q} onChange={event => setQ(event.target.value)} placeholder="Search name, code or serial" /></label><div className="table-filters">
        <select aria-label="Filter camera type" value={typeFilter} onChange={event => setTypeFilter(event.target.value)}><option value="all">All camera types</option>{cameraTypes.map(type => <option key={type}>{type}</option>)}</select>
        <select aria-label="Filter factory" value={factoryFilter} onChange={event => setFactoryFilter(event.target.value)}><option value="all">All factories</option>{[...new Map(zones.map(zone => [zone.factory_id, zone.label.split(' / ')[0]])).entries()].map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select>
        <select aria-label="Filter zone" value={zoneFilter} onChange={event => setZoneFilter(event.target.value)}><option value="all">All zones</option>{zones.map(zone => <option key={zone.id} value={zone.id}>{zone.label}</option>)}</select>
        <select aria-label="Filter operational status" value={operationalFilter} onChange={event => setOperationalFilter(event.target.value)}><option value="all">All operational states</option>{['active', 'inactive', 'maintenance', 'archived'].map(value => <option key={value}>{value}</option>)}</select>
        <select aria-label="Filter connectivity" value={connectivityFilter} onChange={event => setConnectivityFilter(event.target.value)}><option value="all">All connectivity states</option>{['unknown', 'online', 'offline'].map(value => <option key={value}>{value}</option>)}</select>
      </div></div>
      {loading ? <p>Loading camera inventory…</p> : cameras.length === 0 ? <EmptyState title="No cameras found" description="Register an authorized camera or adjust the inventory filters." /> : <table className="data-table"><thead><tr>{['Code', 'Name', 'Type', 'Zone', 'Operational', 'Connectivity', 'Configuration', 'Last probe', ''].map(item => <th key={item}>{item}</th>)}</tr></thead><tbody>{cameras.map(camera => <tr key={camera.id} onClick={() => setSelected(camera)}><td>{camera.code}</td><td>{camera.name}</td><td>{camera.camera_type}</td><td>{zones.find(zone => zone.id === camera.zone_id)?.label ?? 'Unknown zone'}</td><td>{camera.operational_status}</td><td>{camera.connectivity_status}</td><td>{camera.enabled ? 'Enabled' : 'Disabled'}</td><td>{camera.last_connectivity_check_at ? new Date(camera.last_connectivity_check_at).toLocaleString() : 'Not checked'}</td><td><Button size="sm" onClick={event => { event.stopPropagation(); setSelected(camera) }}>Details</Button></td></tr>)}</tbody></table>}
      <div className="form-actions"><Button disabled={offset === 0 || loading} onClick={() => void load(Math.max(0, offset - 25))}>Previous</Button><span>{total ? `${offset + 1}–${Math.min(total, offset + cameras.length)} of ${total}` : '0 cameras'}</span><Button disabled={offset + cameras.length >= total || loading} onClick={() => void load(offset + 25)}>Next</Button></div>
    </Panel>
    <Dialog open={cameraOpen} title={editing ? 'Edit camera' : 'Register camera'} description="Camera metadata and zone assignment. New cameras start with unknown connectivity." onClose={() => { setCameraOpen(false); setDraft(emptyDraft); setError('') }}>
      <form className="dialog-form" onSubmit={saveCamera}>
        <TextField label="Camera code" value={draft.code} onChange={value => setDraft(current => ({ ...current, code: value.toUpperCase() }))} required />
        <TextField label="Camera name" value={draft.name} onChange={value => setDraft(current => ({ ...current, name: value }))} required />
        <SelectField label="Camera type" value={draft.camera_type} options={cameraTypes} onChange={value => setDraft(current => ({ ...current, camera_type: value as CameraItem['camera_type'] }))} />
        <label className="field"><span>Factory and zone</span><select required value={draft.zone_id} onChange={event => setDraft(current => ({ ...current, zone_id: event.target.value }))}><option value="">Select a zone</option>{zones.map(zone => <option key={zone.id} value={zone.id}>{zone.label}</option>)}</select></label>
        <TextField label="Manufacturer" value={draft.manufacturer} onChange={value => setDraft(current => ({ ...current, manufacturer: value }))} />
        <TextField label="Model" value={draft.model_name} onChange={value => setDraft(current => ({ ...current, model_name: value }))} />
        <TextField label="Serial number" value={draft.serial_number} onChange={value => setDraft(current => ({ ...current, serial_number: value }))} />
        <TextField label="Description" value={draft.description} onChange={value => setDraft(current => ({ ...current, description: value }))} />
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="form-actions"><Button onClick={() => { setCameraOpen(false); setDraft(emptyDraft) }}>Cancel</Button><Button variant="primary" type="submit" disabled={saving || !draft.zone_id}>{saving ? 'Saving…' : editing ? 'Save camera' : 'Register camera'}</Button></div>
      </form>
    </Dialog>
    <Drawer open={Boolean(selected)} title={selected?.name ?? ''} eyebrow={selected?.code} onClose={() => setSelected(null)}>
      {selected && <><div className="drawer-status"><Badge tone={selected.enabled ? 'success' : 'neutral'} dot>{selected.enabled ? 'Enabled' : 'Disabled'}</Badge><Badge tone="neutral" dot>{selected.connectivity_status}</Badge></div>
        <div className="detail-grid">{[['Code', selected.code], ['Camera type', selected.camera_type], ['Factory and zone', zones.find(zone => zone.id === selected.zone_id)?.label ?? 'Unknown zone'], ['Operational status', selected.operational_status], ['Connectivity', selected.connectivity_status], ['Protocol', selected.connection_protocol ?? 'Not configured'], ['Last connectivity check', selected.last_connectivity_check_at ?? 'Not checked'], ['Manufacturer', selected.manufacturer ?? 'Not provided'], ['Model', selected.model_name ?? 'Not provided'], ['Serial', selected.serial_number ?? 'Not provided']].map(([label, value]) => <div key={label}><small>{label}</small><b>{value}</b></div>)}</div>
        <div className="detail-placeholder"><Video size={18} /><span>Live stream unavailable</span><small>Camera registration does not verify connectivity or provide footage.</small></div>
        {canManage && <div className="drawer-actions"><Button onClick={() => void setEnabled(selected)} disabled={selected.operational_status === 'archived'}>{selected.enabled ? 'Disable' : 'Enable'}</Button><Button onClick={() => void setOperational(selected)} disabled={selected.operational_status === 'archived'}>{selected.operational_status === 'maintenance' ? 'End maintenance' : 'Mark maintenance'}</Button><Button onClick={() => openEdit(selected)} disabled={selected.operational_status === 'archived'}>Edit</Button><Button variant="danger" onClick={() => void archive(selected)} disabled={selected.operational_status === 'archived'}>Archive</Button></div>}
        {canConfigure && <Button onClick={() => void openConnection()}><ShieldCheck size={14} />Configure connection</Button>}
      </>}
    </Drawer>
    <Dialog open={connectionOpen} title="Configure camera connection" description="Credentials are encrypted on the server and never returned. Saving does not probe or open the stream." onClose={closeConnection}>
      <form className="dialog-form" onSubmit={saveConnection}>
        <SelectField label="Protocol" value={connection.protocol} options={['rtsp', 'onvif', 'http_snapshot', 'custom']} onChange={value => setConnection(current => ({ ...current, protocol: value }))} />
        <TextField label="Hostname or IP" value={connection.hostname} onChange={value => setConnection(current => ({ ...current, hostname: value }))} required />
        <TextField label="Port" type="number" value={connection.port} onChange={value => setConnection(current => ({ ...current, port: value }))} />
        <TextField label="Stream path (no URL)" value={connection.stream_path} onChange={value => setConnection(current => ({ ...current, stream_path: value }))} />
        <TextField label="Source reference" value={connection.source_ref} onChange={value => setConnection(current => ({ ...current, source_ref: value }))} />
        <TextField label="Credential reference" value={connection.auth_config_ref} onChange={value => setConnection(current => ({ ...current, auth_config_ref: value }))} />
        <TextField label="Replace credentials (optional)" type="password" value={connection.credentials} onChange={value => setConnection(current => ({ ...current, credentials: value }))} />
        <TextField label="Timeout seconds" type="number" value={connection.timeout_seconds} onChange={value => setConnection(current => ({ ...current, timeout_seconds: value }))} />
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="form-actions"><Button onClick={closeConnection}>Cancel</Button><Button variant="primary" type="submit" disabled={saving}>{saving ? 'Saving…' : 'Save connection'}</Button></div>
      </form>
    </Dialog>
  </>
}
