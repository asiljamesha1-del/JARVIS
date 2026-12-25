import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { BellRing, CalendarClock, Clock3, Plus, RotateCcw, Trash2 } from 'lucide-react'
import { Button, EmptyState, ErrorBanner, PageHeading, Panel, StatusBadge } from '../components/ui'
import { reminderService } from '../services/reminders'
import { taskService } from '../services/tasks'
import type { Reminder, ReminderEvent, Task } from '../types/api'
import { formatDateTime } from '../utils/date'

export default function RemindersPage() {
  const [reminders, setReminders] = useState<Reminder[]>([])
  const [history, setHistory] = useState<ReminderEvent[]>([])
  const [tasks, setTasks] = useState<Task[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [showCreate, setShowCreate] = useState(false)
  const [tab, setTab] = useState<'upcoming' | 'history'>('upcoming')

  const refresh = useCallback(async () => {
    try {
      const [scheduled, events, allTasks] = await Promise.all([
        reminderService.list(),
        reminderService.history(),
        taskService.list(),
      ])
      setReminders(scheduled)
      setHistory(events)
      setTasks(allTasks)
      setError(null)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not load reminders.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    void Promise.all([
      reminderService.list(),
      reminderService.history(),
      taskService.list(),
    ])
      .then(([scheduled, events, allTasks]) => {
        if (!active) return
        setReminders(scheduled)
        setHistory(events)
        setTasks(allTasks)
        setError(null)
      })
      .catch((reason: unknown) => {
        if (active) setError(reason instanceof Error ? reason.message : 'Could not load reminders.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => { active = false }
  }, [])

  const snooze = async (reminder: Reminder, minutes: 5 | 15 | 30 | 60) => {
    try {
      await reminderService.snooze(reminder.reminder_id, minutes)
      await refresh()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Reminder could not be snoozed.')
    }
  }

  const cancel = async (reminder: Reminder) => {
    if (!window.confirm(`Cancel the reminder for "${reminder.task_title ?? 'this task'}"?`)) return
    try {
      await reminderService.cancel(reminder.reminder_id)
      await refresh()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Reminder could not be cancelled.')
    }
  }

  const create = async (payload: { task_id: string; minutes_before?: number; reminder_time?: string }) => {
    try {
      await reminderService.create(payload)
      setShowCreate(false)
      setTab('upcoming')
      await refresh()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Reminder could not be created.')
    }
  }

  return (
    <div className="page-content">
      <PageHeading eyebrow="REMINDER ENGINE" title="Stay ahead of the moment." description="Scheduled locally and delivered by the JARVIS background reminder service." action={<Button variant="primary" onClick={() => setShowCreate(true)}><Plus size={16} /> New reminder</Button>} />
      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      <div className="task-summary-row reminder-summary">
        <span><strong>{reminders.length}</strong> scheduled</span>
        <span><strong>{reminders.filter((item) => item.notification_status === 'failed').length}</strong> delivery issues</span>
        <span><strong>{history.length}</strong> recent events</span>
      </div>
      <Panel className="reminder-list-panel">
        <div className="list-toolbar">
          <div className="filter-tabs" role="tablist" aria-label="Reminder view">
            <button role="tab" aria-selected={tab === 'upcoming'} className={tab === 'upcoming' ? 'filter-tab filter-active' : 'filter-tab'} onClick={() => setTab('upcoming')}>Upcoming</button>
            <button role="tab" aria-selected={tab === 'history'} className={tab === 'history' ? 'filter-tab filter-active' : 'filter-tab'} onClick={() => setTab('history')}>History</button>
          </div>
          <button className="icon-button" aria-label="Refresh reminders" onClick={() => void refresh()}><RotateCcw size={15} /></button>
        </div>
        {loading ? <div className="loading-line"><span className="spinner" />Loading reminders…</div> : tab === 'upcoming' ? (
          reminders.length === 0 ? <EmptyState icon={BellRing} title="No upcoming reminders" description="Create one from a task with a due date." /> :
            <div className="reminder-list">{reminders.map((reminder) => (
              <article className="reminder-row" key={reminder.reminder_id}>
                <span className="reminder-clock"><Clock3 size={18} /></span>
                <div className="reminder-main">
                  <div className="reminder-title"><h3>{reminder.task_title ?? 'Task no longer available'}</h3><StatusBadge state={reminder.notification_status === 'failed' ? 'warning' : 'online'} label={reminder.notification_status} /></div>
                  <p>{reminder.message}</p>
                  <div className="reminder-meta"><span><CalendarClock size={13} />{formatDateTime(reminder.reminder_time)}</span><span>{reminder.snooze_count ? `Snoozed ${reminder.snooze_count}×` : 'Not snoozed'}</span></div>
                </div>
                <div className="reminder-actions">
                  <label className="snooze-control"><span>Snooze</span><select aria-label={`Snooze ${reminder.task_title ?? 'reminder'}`} defaultValue="5" onChange={(event) => void snooze(reminder, Number(event.target.value) as 5 | 15 | 30 | 60)}><option value="5">5 min</option><option value="15">15 min</option><option value="30">30 min</option><option value="60">1 hour</option></select></label>
                  <button className="icon-button icon-danger" aria-label={`Cancel ${reminder.task_title ?? 'reminder'}`} title="Cancel reminder" onClick={() => void cancel(reminder)}><Trash2 size={16} /></button>
                </div>
              </article>
            ))}</div>
        ) : history.length === 0 ? <EmptyState icon={Clock3} title="No reminder activity" description="Created, delivered, snoozed, and cancelled events will appear here." /> : (
          <div className="event-list">{history.map((event) => (
            <article key={event.event_id} className="event-row">
              <span className={`event-marker event-${event.event_type}`} />
              <div><strong>{formatEvent(event.event_type)}</strong><small>{event.details || `Task ${event.task_id.slice(0, 8)}`}</small></div>
              <time>{formatDateTime(event.occurred_at)}</time>
            </article>
          ))}</div>
        )}
      </Panel>
      {showCreate && <ReminderEditor tasks={tasks} onClose={() => setShowCreate(false)} onCreate={create} />}
    </div>
  )
}

function ReminderEditor({
  tasks,
  onClose,
  onCreate,
}: {
  tasks: Task[]
  onClose: () => void
  onCreate: (payload: { task_id: string; minutes_before?: number; reminder_time?: string }) => Promise<void>
}) {
  const eligibleTasks = tasks.filter((task) => task.status !== 'completed' && task.status !== 'cancelled')
  const [taskId, setTaskId] = useState(eligibleTasks[0]?.task_id ?? '')
  const [mode, setMode] = useState<'before' | 'time'>('before')
  const [minutes, setMinutes] = useState('15')
  const [reminderTime, setReminderTime] = useState('')
  const [saving, setSaving] = useState(false)
  const selectedTask = eligibleTasks.find((task) => task.task_id === taskId)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setSaving(true)
    try {
      await onCreate(mode === 'before'
        ? { task_id: taskId, minutes_before: Number(minutes) }
        : { task_id: taskId, reminder_time: new Date(reminderTime).toISOString() })
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
      <Panel className="task-editor">
        <div className="modal-heading"><div><span className="eyebrow">NEW REMINDER</span><h2>Choose what to remember.</h2></div><button className="icon-button" onClick={onClose} aria-label="Close dialog">×</button></div>
        {eligibleTasks.length === 0 ? <EmptyState icon={BellRing} title="No active tasks available" description="Create an active task first. A due date is needed for a reminder lead time." /> : (
          <form onSubmit={(event) => void submit(event)}>
            <label className="field-label">Task<select value={taskId} onChange={(event) => setTaskId(event.target.value)}>{eligibleTasks.map((task) => <option key={task.task_id} value={task.task_id}>{task.title}{task.due_date ? ` · due ${formatDateTime(task.due_date)}` : ''}</option>)}</select></label>
            <div className="filter-tabs reminder-mode" role="tablist" aria-label="Reminder timing">
              <button type="button" className={mode === 'before' ? 'filter-tab filter-active' : 'filter-tab'} onClick={() => setMode('before')}>Before due date</button>
              <button type="button" className={mode === 'time' ? 'filter-tab filter-active' : 'filter-tab'} onClick={() => setMode('time')}>Specific time</button>
            </div>
            {mode === 'before' ? <label className="field-label">Minutes before due date<input type="number" min={1} max={525600} required value={minutes} onChange={(event) => setMinutes(event.target.value)} /><small className="muted">{selectedTask?.due_date ? `Task due ${formatDateTime(selectedTask.due_date)}` : 'This task has no due date; choose a specific time instead.'}</small></label> : <label className="field-label">Reminder date and time<input type="datetime-local" required value={reminderTime} onChange={(event) => setReminderTime(event.target.value)} /></label>}
            <div className="modal-actions"><Button type="button" onClick={onClose}>Cancel</Button><Button type="submit" variant="primary" disabled={saving || !taskId || (mode === 'before' && !selectedTask?.due_date)}>{saving ? 'Scheduling…' : 'Create reminder'}</Button></div>
          </form>
        )}
      </Panel>
    </div>
  )
}

function formatEvent(value: string): string {
  return value.replaceAll('_', ' ').replace(/\b\w/g, (letter) => letter.toUpperCase())
}
