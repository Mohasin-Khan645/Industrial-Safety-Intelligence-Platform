import { authenticated } from './auth'

export type ApiPage<T> = {
  items: T[]
  total: number
  limit: number
  offset: number
}

export type CameraOption = {
  id: string
  code: string
  name: string
  factory_id: string
  zone_id: string
}

export type ZoneOption = {
  id: string
  code: string
  name: string
  factory_id: string
  factory_name: string
  building_name: string
  floor_name: string
  status: string
}

type NamedRecord = { id: string; code: string; name: string; status?: string }

export async function allPages<T>(path: string, signal?: AbortSignal): Promise<T[]> {
  const items: T[] = []
  let offset = 0
  let total = 0

  do {
    const separator = path.includes('?') ? '&' : '?'
    const page = await authenticated<ApiPage<T>>(
      `${path}${separator}limit=100&offset=${offset}`,
      { signal },
    )
    items.push(...page.items)
    total = page.total
    offset += page.limit
  } while (offset < total && !signal?.aborted)

  return items
}

export async function loadCameraOptions(signal?: AbortSignal): Promise<CameraOption[]> {
  return allPages<CameraOption>('/v1/cameras', signal)
}

export async function loadZoneOptions(signal?: AbortSignal): Promise<ZoneOption[]> {
  const factories = await allPages<NamedRecord>('/v1/factories', signal)
  const factoryTrees = await Promise.all(factories.map(async (factory) => {
    const buildings = await allPages<NamedRecord>(`/v1/factories/${factory.id}/buildings`, signal)
    const buildingTrees = await Promise.all(buildings.map(async (building) => {
      const floors = await allPages<NamedRecord>(`/v1/buildings/${building.id}/floors`, signal)
      const floorZones = await Promise.all(floors.map(async (floor) => {
        const zones = await allPages<ZoneOption>(`/v1/floors/${floor.id}/zones`, signal)
        return zones
          .filter((zone) => zone.status === 'active')
          .map((zone) => ({
            ...zone,
            factory_id: factory.id,
            factory_name: factory.name,
            building_name: building.name,
            floor_name: floor.name,
          }))
      }))
      return floorZones.flat()
    }))
    return buildingTrees.flat()
  }))

  return factoryTrees.flat()
}
