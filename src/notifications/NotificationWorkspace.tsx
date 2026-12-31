import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { getUnreadCount, notificationPath } from '../services/notifications'
import { useNotificationQuery } from './useNotificationQuery'

type Workspace = {
  factory: string
  setFactory: (id: string) => void
  count: number | undefined
  countError: string | undefined
  revision: number
  refresh: () => void
}

const Context = createContext<Workspace | null>(null)
export const useNotificationWorkspace = () => useContext(Context)

export function NotificationWorkspace({ children }: { children: ReactNode }) {
  const [factory, setFactory] = useState('')
  const [revision, setRevision] = useState(0)
  const refresh = useCallback(() => setRevision(value => value + 1), [])
  const result = useNotificationQuery(notificationPath('/unread-count', factory), revision, getUnreadCount)

  useEffect(() => {
    function refreshWhenVisible() {
      if (document.visibilityState === 'visible') refresh()
    }
    document.addEventListener('visibilitychange', refreshWhenVisible)
    return () => document.removeEventListener('visibilitychange', refreshWhenVisible)
  }, [refresh])

  return <Context.Provider value={{
    factory, setFactory, count: result?.data, countError: result?.error, revision, refresh,
  }}>
    {children}
  </Context.Provider>
}
