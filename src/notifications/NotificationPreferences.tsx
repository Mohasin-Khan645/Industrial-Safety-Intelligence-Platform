import { useState, type FormEvent } from 'react'
import { Button } from '../components'
import {
  notificationPath, savePreference, severities, type Preference, type PreferenceInput,
} from '../services/notifications'
import { useNotificationQuery } from './useNotificationQuery'

function PreferenceForm({ initial }: { initial: PreferenceInput }) {
  const [draft, setDraft] = useState(initial)
  const [saving, setSaving] = useState(false)
  const [feedback, setFeedback] = useState('')
  const [error, setError] = useState('')

  async function save(event: FormEvent) {
    event.preventDefault()
    setError('')
    setFeedback('')
    setSaving(true)
    try {
      const saved = await savePreference(draft)
      setDraft({
        factory_id: saved.factory_id,
        in_app_enabled: saved.in_app_enabled,
        minimum_severity: saved.minimum_severity,
      })
      setFeedback('Preferences saved.')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not save preferences.')
    } finally {
      setSaving(false)
    }
  }

  return <form onSubmit={save}>
    <fieldset className="notification-fields" disabled={saving} onChange={() => setFeedback('')}>
      <legend>In-app preferences</legend>
      <label>
        <input type="checkbox" checked={draft.in_app_enabled}
          onChange={event => setDraft({ ...draft, in_app_enabled: event.target.checked })} />
        Receive in-app notifications for this factory
      </label>
      <label className="form-field"><span>Minimum severity</span>
        <select value={draft.minimum_severity} onChange={event => {
          const minimum = severities.find(value => value === event.target.value)
          if (minimum) setDraft({ ...draft, minimum_severity: minimum })
        }}>
          {severities.map(value => <option key={value}>{value}</option>)}
        </select>
      </label>
      <Button type="submit">{saving ? 'Saving…' : 'Save preferences'}</Button>
    </fieldset>
    {feedback && <p role="status">{feedback}</p>}
    {error && <p role="alert">{error}</p>}
  </form>
}

export function NotificationPreferences({ factory }: { factory: string }) {
  const [attempt, setAttempt] = useState(0)
  const result = useNotificationQuery<Preference[]>(notificationPath('/preferences', factory), attempt)
  if (!result) return <p role="status">Loading preferences…</p>
  if (result.error !== undefined) return <div role="alert">
    <p>{result.error}</p>
    <Button onClick={() => setAttempt(value => value + 1)}>Retry preferences</Button>
  </div>
  const saved = result.data.find(item => item.factory_id === factory)
  return <PreferenceForm initial={{
    factory_id: factory,
    in_app_enabled: saved?.in_app_enabled ?? true,
    minimum_severity: saved?.minimum_severity ?? 'low',
  }} />
}
