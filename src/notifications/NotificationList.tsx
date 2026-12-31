import { useEffect, useState } from 'react'
import { Badge, Button } from '../components'
import {
  eventTypes, itemSeverity, markAllRead, markRead, notificationPath, severities, type InboxPage,
} from '../services/notifications'
import { useNotificationQuery } from './useNotificationQuery'

const pageSize = 20
const filterOptions = {
  read: ['all', 'read', 'unread'],
  severity: ['', ...severities],
  event_type: ['', ...eventTypes],
}
const filterLabels = { read: 'Read status', severity: 'Severity', event_type: 'Event type' }
const filterKeys = ['read', 'severity', 'event_type'] as const

type Props = {
  factory: string
  factories: Map<string, string>
  setFactory: (id: string) => void
  refresh: () => void
  revision: number
  count?: number
}

export function NotificationList({ factory, factories, setFactory, refresh, revision, count }: Props) {
  const [filters, setFilters] = useState({ read: 'all', severity: '', event_type: '' })
  const [offset, setOffset] = useState(0)
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState('')
  const [error, setError] = useState('')
  const path = notificationPath('', factory, {
    ...filters, limit: String(pageSize), offset: String(offset),
  })
  const result = useNotificationQuery<InboxPage>(path, revision)
  const page = result?.data

  useEffect(() => {
    if (page && offset > 0 && offset >= page.total) {
      setOffset(Math.floor(Math.max(0, page.total - 1) / pageSize) * pageSize)
    }
  }, [page, offset])

  async function read(id?: string) {
    setBusy(true)
    setError('')
    setFeedback('')
    try {
      if (id) {
        await markRead(id)
        setFeedback('Notification marked as read.')
      } else {
        const { updated } = await markAllRead(factory)
        setFeedback(`Marked ${updated} as read.`)
      }
      refresh()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not mark notifications as read.')
    } finally {
      setBusy(false)
    }
  }

  return <>
    <div className="notification-filters">
      {filterKeys.map(key => <label key={key} className="form-field">
        <span>{filterLabels[key]}</span>
        <select value={filters[key]} onChange={event => {
          setFilters({ ...filters, [key]: event.target.value })
          setOffset(0)
        }}>
          {filterOptions[key].map(value => <option key={value} value={value}>
            {(value || 'all').replaceAll('_', ' ')}
          </option>)}
        </select>
      </label>)}
    </div>
    <Button disabled={busy || count === 0} onClick={() => void read()}>
      {factory ? 'Mark all in this factory as read' : 'Mark all notifications as read'}
    </Button>
    {feedback && <p role="status">{feedback}</p>}
    {error && <p role="alert">{error}</p>}
    {!result && <p role="status">Loading notifications…</p>}
    {result?.error && <div role="alert">
      <p>{result.error}</p><Button onClick={refresh}>Retry inbox</Button>
    </div>}
    {page && <>
      {page.items.length === 0 && <p>No notifications match this view.</p>}
      <ul className="inbox-items">{page.items.map(item => {
        const severity = itemSeverity(item)
        return <li key={item.id} className={item.read_at ? '' : 'inbox-unread'}>
          <div className="inbox-meta">
            <Badge tone={item.read_at ? 'neutral' : 'info'}>{item.read_at ? 'Read' : 'Unread'}</Badge>
            {severity && <Badge tone={severity}>{severity}</Badge>}
            <span>{item.event_type.replaceAll('_', ' ')}</span>
          </div>
          <h3>{item.title}</h3><p>{item.message}</p>
          <div className="inbox-meta">
            <time dateTime={item.created_at}>{new Date(item.created_at).toLocaleString()}</time>
            <span>{factories.get(item.factory_id) ?? `Factory ${item.factory_id}`}</span>
          </div>
          <div className="inbox-actions">
            {!factory && <Button size="sm" onClick={() => setFactory(item.factory_id)}>View factory inbox</Button>}
            {!item.read_at && <Button size="sm" disabled={busy} onClick={() => void read(item.id)}>
              Mark as read
            </Button>}
          </div>
        </li>
      })}</ul>
      {page.total > page.offset && <nav className="inbox-actions" aria-label="Notification pages">
        <Button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - pageSize))}>Previous</Button>
        <span>{page.offset + 1}–{Math.min(page.total, page.offset + page.items.length)} of {page.total}</span>
        <Button disabled={offset + pageSize >= page.total} onClick={() => setOffset(offset + pageSize)}>Next</Button>
      </nav>}
    </>}
  </>
}
