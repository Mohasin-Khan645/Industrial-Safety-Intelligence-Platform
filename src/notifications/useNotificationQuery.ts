import { useEffect, useState } from 'react'
import { authenticated } from '../services/auth'

type Result<T> = { data: T; error?: undefined } | { data?: undefined; error: string }
type Loader<T> = (path: string, signal: AbortSignal) => Promise<T>

function get<T>(path: string, signal: AbortSignal) {
  return authenticated<T>(path, { signal })
}

export function useNotificationQuery<T>(path: string | null, revision: number, load: Loader<T> = get) {
  const [snapshot, setSnapshot] = useState<{
    path: string
    revision: number
    result: Result<T>
  }>()

  useEffect(() => {
    if (!path) return
    const controller = new AbortController()
    async function request(url: string) {
      if (controller.signal.aborted) return
      let result: Result<T>
      try {
        result = { data: await load(url, controller.signal) }
      } catch (error) {
        result = { error: error instanceof Error ? error.message : 'The request failed.' }
      }
      if (!controller.signal.aborted) setSnapshot({ path: url, revision, result })
    }
    queueMicrotask(() => void request(path))
    return () => controller.abort()
  }, [path, revision, load])

  return snapshot && snapshot.path === path && snapshot.revision === revision
    ? snapshot.result
    : undefined
}
