import { useState } from 'react'
import { createPortal } from 'react-dom'
import { Bell } from 'lucide-react'
import { Button, Drawer, IconButton } from '../components'
import { allPages } from '../services/workplaceOptions'
import { NotificationList } from './NotificationList'
import { NotificationPreferences } from './NotificationPreferences'
import { useNotificationQuery } from './useNotificationQuery'
import { useNotificationWorkspace } from './NotificationWorkspace'
import './inbox.css'

type Factory = { id: string; name: string }

export function NotificationInbox({ canListFactories }: { canListFactories: boolean }) {
  const workspace = useNotificationWorkspace()
  const [preferences, setPreferences] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const directory = useNotificationQuery(
    canListFactories ? '/v1/factories' : null, attempt, allPages<Factory>,
  )
  if (!workspace) return null
  const { factory, setFactory, count, countError, refresh, revision } = workspace
  const factories = new Map(directory?.data?.map(item => [item.id, item.name]))
  if (factory && !factories.has(factory)) factories.set(factory, `Factory ${factory}`)

  return <section className="connected-inbox" id="notification-inbox" aria-label="Inbox controls" tabIndex={-1}>
    <label className="form-field"><span>Notification factory</span>
      <select value={factory} onChange={event => setFactory(event.target.value)}>
        <option value="">All accessible factories</option>
        {Array.from(factories, ([id, name]) => <option key={id} value={id}>{name}</option>)}
      </select>
    </label>
    {canListFactories && !directory && <p role="status">Loading factories…</p>}
    {directory?.error && <div role="alert"><p>{directory.error}</p>
      <Button onClick={() => setAttempt(value => value + 1)}>Retry factory list</Button>
    </div>}
    <div className="inbox-actions">
      <Button aria-pressed={!preferences} onClick={() => setPreferences(false)}>Inbox</Button>
      <Button aria-pressed={preferences} onClick={() => setPreferences(true)}>Preferences</Button>
      {count !== undefined && <span>{count} unread</span>}
    </div>
    {countError && <div role="alert"><p>Unread count unavailable. {countError}</p>
      <Button onClick={refresh}>Retry unread count</Button>
    </div>}
    {preferences && !factory && <p>Select a factory to edit its in-app preferences.</p>}
    {preferences && factory && <NotificationPreferences key={factory} factory={factory} />}
    {!preferences && <NotificationList key={factory} factory={factory} factories={factories}
      setFactory={setFactory} refresh={refresh} revision={revision} count={count} />}
  </section>
}

export function NotificationBell({ inboxOnPage, canListFactories }: {
  inboxOnPage: boolean
  canListFactories: boolean
}) {
  const workspace = useNotificationWorkspace()
  const [open, setOpen] = useState(false)
  if (!workspace) return null
  const { count, countError, refresh } = workspace
  const description = countError ? ', unread count unavailable' : count === undefined ? '' : `, ${count} unread`
  return <>
    <div className="popover-anchor">
      <IconButton icon={Bell} label={'Notifications' + description}
        aria-haspopup={inboxOnPage ? undefined : 'dialog'}
        aria-expanded={inboxOnPage ? undefined : open}
        onClick={() => {
          refresh()
          if (inboxOnPage) document.getElementById('notification-inbox')?.focus()
          else setOpen(true)
        }} />
      {count !== undefined && count > 0 && <i aria-hidden="true" className="notification-count">{count}</i>}
    </div>
    {open && !inboxOnPage && createPortal(<Drawer title="Notification inbox" open onClose={() => setOpen(false)}>
      <NotificationInbox canListFactories={canListFactories} />
    </Drawer>, document.body)}
  </>
}
