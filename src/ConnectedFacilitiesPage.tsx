import { useEffect, useState } from 'react'
import { Button, PageHeading, Panel, SelectField, TextField } from './components'
import { authenticated } from './services/auth'
import { useNotificationWorkspace } from './notifications/NotificationWorkspace'
import type { ZoneRecord } from './data'

type Item = { id: string; code: string; name: string; status: string; zone_type?: string; risk?: string | null }
type Page<T> = { items: T[] }
type Tree = Item & { buildings: Array<Item & { floors: Array<Item & { zones: Item[] }> }> }

export function ConnectedFacilitiesPage({
  notify,
  setFactoryNames,
  setWorkspaceFactory,
  setZoneRecords,
}: {
  notify: (message: string) => void
  setFactoryNames: (value: string[]) => void
  setWorkspaceFactory: (value: string) => void
  setZoneRecords: (value: ZoneRecord[]) => void
}) {
  const [tree, setTree] = useState<Tree[]>([])
  const workspace = useNotificationWorkspace()
  const [localFactory, setLocalFactory] = useState('')
  const requestedFactory = workspace?.factory ?? localFactory
  const factory = tree.find(item => item.id === requestedFactory)?.id ?? tree[0]?.id ?? ''
  const setSelectedFactoryId = workspace?.setFactory ?? setLocalFactory
  const [building, setBuilding] = useState('')
  const [floor, setFloor] = useState('')
  const [code, setCode] = useState('')
  const [name, setName] = useState('')
  const [zoneType, setZoneType] = useState('other')
  const [risk, setRisk] = useState('None')
  const [memberId, setMemberId] = useState('')
  const [members, setMembers] = useState<Array<{ id: string; user_id: string; status: string }>>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [permissions, setPermissions] = useState<string[]>([])
  const [roles, setRoles] = useState<string[]>([])
  const [search, setSearch] = useState('')
  const selected = tree.find(item => item.id === factory)
  const buildings = selected?.buildings ?? []
  const floors = buildings.find(item => item.id === building)?.floors ?? []
  const zones = floors.find(item => item.id === floor)?.zones ?? []

  async function refresh() {
    setLoading(true)
    setError('')
    try {
      const profile = await authenticated<{ permissions: string[]; roles: string[] }>('/v1/auth/me')
      setPermissions(profile.permissions)
      setRoles(profile.roles)
      const response = await authenticated<Page<Item>>('/v1/factories?limit=100')
      const result = await Promise.all(response.items.map(async item => {
        const b = await authenticated<Page<Item>>(`/v1/factories/${item.id}/buildings?limit=100`)
        const nested = await Promise.all(b.items.map(async buildingItem => {
          const f = await authenticated<Page<Item>>(`/v1/buildings/${buildingItem.id}/floors?limit=100`)
          const nestedFloors = await Promise.all(f.items.map(async floorItem => ({
            ...floorItem,
            zones: (await authenticated<Page<Item>>(`/v1/floors/${floorItem.id}/zones?limit=100`)).items,
          })))
          return { ...buildingItem, floors: nestedFloors }
        }))
        return { ...item, buildings: nested }
      }))
      setTree(result)
      setFactoryNames(result.map(item => item.name))
      setZoneRecords(result.flatMap(site => site.buildings.flatMap(buildingItem => buildingItem.floors.flatMap(floorItem => floorItem.zones.map(zone => ({
        id: zone.id,
        name: zone.name,
        factory: site.name,
        building: buildingItem.name,
        floor: floorItem.name,
        risk: zone.risk === 'critical' ? 'Critical' : zone.risk === 'high' ? 'High-risk' : zone.risk === 'medium' ? 'Restricted' : 'Normal',
        cameras: 0,
        events: 0,
        description: '',
      } satisfies ZoneRecord))))))
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Facility data could not be loaded.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { void refresh() }, [])
  useEffect(() => {
    if (loading || error) return
    const active = tree.find(item => item.id === factory) ?? tree[0]
    setWorkspaceFactory(active?.name ?? '')
  }, [tree, factory, loading, error, setWorkspaceFactory])
  useEffect(() => {
    if (!factory || !permissions.includes('factory_memberships.manage')) { setMembers([]); return }
    void authenticated<Page<{ id: string; user_id: string; status: string }>>(`/v1/factories/${factory}/members?limit=100`)
      .then(result => setMembers(result.items)).catch(() => setMembers([]))
  }, [factory, tree, permissions])

  async function create(kind: 'factory' | 'building' | 'floor' | 'zone') {
    setError('')
    const path = kind === 'factory' ? '/v1/factories' : kind === 'building' ? `/v1/factories/${factory}/buildings` : kind === 'floor' ? `/v1/buildings/${building}/floors` : `/v1/floors/${floor}/zones`
    const body = kind === 'factory' ? { code, name } : { code, name, ...(kind === 'zone' ? { zone_type: zoneType, risk: risk === 'None' ? null : risk } : {}) }
    try {
      await authenticated(path, { method: 'POST', body: JSON.stringify(body) })
      setCode(''); setName(''); await refresh(); notify(`${kind} created.`)
    } catch (cause) { setError(cause instanceof Error ? cause.message : `Could not create ${kind}.`) }
  }

  async function archive(kind: 'factory' | 'building' | 'floor' | 'zone', id: string) {
    if (!window.confirm(`Archive this ${kind}? Historical records will remain.`)) return
    const path = kind === 'factory' ? `/v1/factories/${id}` : kind === 'building' ? `/v1/buildings/${id}` : kind === 'floor' ? `/v1/floors/${id}` : `/v1/zones/${id}`
    try { await authenticated(path, { method: 'DELETE' }); await refresh(); notify(`${kind} archived.`) }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Archive failed.') }
  }

  async function rename(kind: 'factory' | 'building' | 'floor' | 'zone', item: Item) {
    const nextName = window.prompt(`Rename ${kind}`, item.name)?.trim()
    if (!nextName || nextName === item.name) return
    const path = kind === 'factory' ? `/v1/factories/${item.id}` : kind === 'building' ? `/v1/buildings/${item.id}` : kind === 'floor' ? `/v1/floors/${item.id}` : `/v1/zones/${item.id}`
    try { await authenticated(path, { method: 'PATCH', body: JSON.stringify({ name: nextName }) }); await refresh(); notify(`${kind} updated.`) }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Update failed.') }
  }

  async function assignMember() {
    try {
      await authenticated(`/v1/factories/${factory}/members`, { method: 'POST', body: JSON.stringify({ user_id: memberId.trim() }) })
      setMemberId(''); await refresh(); notify('Factory membership assigned.')
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Membership assignment failed.') }
  }

  function createForm(kind: 'factory' | 'building' | 'floor' | 'zone', disabled = false) {
    const permission = kind === 'factory' ? roles.includes('super_admin') && permissions.includes('factories.manage') : permissions.includes(`${kind === 'building' ? 'buildings' : kind === 'floor' ? 'floors' : 'zones'}.manage`)
    return <form className="dialog-form" onSubmit={event => { event.preventDefault(); void create(kind) }}>
      <TextField label={`${kind} code`} value={code} onChange={value => setCode(value.toUpperCase())} required />
      <TextField label={`${kind} name`} value={name} onChange={setName} required />
      {kind === 'zone' && <><SelectField label="Zone type" value={zoneType} options={['production', 'assembly', 'warehouse', 'packaging', 'maintenance', 'loading', 'restricted', 'other']} onChange={setZoneType} /><SelectField label="Risk classification" value={risk} options={['None', 'low', 'medium', 'high', 'critical']} onChange={setRisk} /></>}
      <Button variant="primary" type="submit" disabled={disabled || !permission}>{`Create ${kind}`}</Button>
    </form>
  }

  return <><PageHeading eyebrow="SITE DIRECTORY · CONNECTED" title="Factories & zones" description="Manage facilities and membership using the authenticated API." actions={<Button onClick={() => void refresh()}>Refresh</Button>} />
    {error && <div className="form-error" role="alert"><p>{error}</p><Button onClick={() => void refresh()}>Retry</Button></div>}
    {loading ? <Panel title="Loading facilities"><p>Loading the facility hierarchy…</p></Panel> : <>
      <Panel title="Factory directory" subtitle="Only facilities accessible to your account are listed.">
        <TextField label="Search factories" value={search} onChange={setSearch} />
        {tree.length ? <label className="field">
          <span>Selected factory</span>
          <select value={factory} onChange={event => setSelectedFactoryId(event.target.value)}>
            {tree.filter(item => `${item.code} ${item.name} ${item.status}`.toLowerCase().includes(search.toLowerCase()))
              .map(item => <option key={item.id} value={item.id}>{item.code} · {item.name} · {item.status}</option>)}
          </select>
        </label> : <p>No accessible facilities are configured.</p>}
        {createForm('factory')}
        {selected && permissions.includes('factories.manage') && <><Button onClick={() => void rename('factory', selected)}>Rename factory</Button><Button variant="danger" disabled={selected.status === 'archived'} onClick={() => void archive('factory', selected.id)}>Archive selected factory</Button></>}
      </Panel>
      {selected && <div className="facility-grid">
        <Panel title="Buildings" subtitle="Building codes are unique within the factory."><label className="field"><span>Selected building</span><select value={building} onChange={event => { setBuilding(event.target.value); setFloor('') }}><option value="">Select building</option>{buildings.map(item => <option key={item.id} value={item.id}>{item.code} · {item.name} · {item.status}</option>)}</select></label><div>{buildings.map(item => <span key={item.id}><Button onClick={() => void rename('building', item)}>Rename {item.name}</Button><Button disabled={item.status === 'archived'} onClick={() => void archive('building', item.id)}>Archive {item.name}</Button></span>)}</div>{createForm('building', !factory)} </Panel>
        <Panel title="Floors" subtitle="Floor codes are unique within the building."><label className="field"><span>Selected floor</span><select value={floor} onChange={event => setFloor(event.target.value)}><option value="">Select floor</option>{floors.map(item => <option key={item.id} value={item.id}>{item.code} · {item.name} · {item.status}</option>)}</select></label><div>{floors.map(item => <span key={item.id}><Button onClick={() => void rename('floor', item)}>Rename {item.name}</Button><Button disabled={item.status === 'archived'} onClick={() => void archive('floor', item.id)}>Archive {item.name}</Button></span>)}</div>{createForm('floor', !building)}</Panel>
        <Panel title="Zones" subtitle="Zone type, risk and operational status are stored in the hierarchy.">{createForm('zone', !floor)}{zones.map(item => <div className="settings-row" key={item.id}><span>{item.code} · {item.name} · {item.zone_type} · {item.risk ?? 'Unclassified'} · {item.status}</span><Button onClick={() => void rename('zone', item)}>Rename</Button><Button disabled={item.status === 'archived'} onClick={() => void archive('zone', item.id)}>Archive</Button></div>)}</Panel>
        {permissions.includes('factory_memberships.manage') && <Panel title="Factory memberships" subtitle="Membership scopes access; it does not assign a global role."><TextField label="Existing user UUID" value={memberId} onChange={setMemberId} /><Button variant="primary" disabled={!memberId.trim()} onClick={() => void assignMember()}>Assign member</Button>{members.map(item => <div className="settings-row" key={item.id}><span>{item.user_id} · {item.status}</span><Button disabled={item.status !== 'active'} onClick={async () => { try { await authenticated(`/v1/factories/${factory}/members/${item.user_id}`, { method: 'PATCH', body: JSON.stringify({ status: 'inactive' }) }); await refresh(); notify('Membership deactivated.') } catch (cause) { setError(cause instanceof Error ? cause.message : 'Membership update failed.') } }}>Deactivate</Button></div>)}</Panel>}
      </div>}
    </>}</>
}
