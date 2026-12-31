import { authenticated } from './auth'
import type { ApiPage } from './workplaceOptions'

const root = '/v1/notifications'
export const severities = ['low', 'medium', 'high', 'critical'] as const
export const eventTypes = ['created', 'assignment_changed', 'acknowledged', 'escalated', 'resolved', 'closed'] as const
export type Severity = typeof severities[number]

export type InboxItem = {
  id: string
  factory_id: string
  alert_id: string
  event_id: string
  event_type: string
  title: string
  message: string
  metadata_json: Record<string, unknown> | null
  created_at: string
  read_at: string | null
}

export type InboxPage = ApiPage<InboxItem>
export type PreferenceInput = {
  factory_id: string
  in_app_enabled: boolean
  minimum_severity: Severity
}
export type Preference = PreferenceInput & {
  id: string
  user_id: string
  created_at: string
  updated_at: string
}

export function notificationPath(suffix: string, factory: string, filters?: Record<string, string>) {
  const query = new URLSearchParams()
  if (factory) query.set('factory_id', factory)
  for (const [name, value] of Object.entries(filters ?? {})) {
    if (value) query.set(name, value)
  }
  return root + suffix + (query.size ? '?' + query.toString() : '')
}

export async function getUnreadCount(path: string, signal: AbortSignal) {
  const { count } = await authenticated<{ count: number }>(path, { signal })
  if (!Number.isSafeInteger(count) || count < 0) throw new Error('Invalid unread count.')
  return count
}

export function markRead(id: string) {
  return authenticated<InboxItem>(root + '/' + encodeURIComponent(id) + '/read', { method: 'PATCH' })
}

export function markAllRead(factory: string) {
  return authenticated<{ updated: number }>(notificationPath('/read-all', factory), { method: 'POST' })
}

export function savePreference(input: PreferenceInput) {
  return authenticated<Preference>(root + '/preferences', {
    method: 'PUT',
    body: JSON.stringify(input),
  })
}

export function itemSeverity(item: InboxItem) {
  return severities.find(value => value === item.metadata_json?.severity)
}
