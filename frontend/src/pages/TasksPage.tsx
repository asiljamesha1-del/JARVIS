import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { CalendarClock, Check, CircleAlert, CircleCheck, Clock3, Pencil, Plus, Trash2 } from 'lucide-react'
import { Button, EmptyState, ErrorBanner, PageHeading, Panel, StatusBadge } from '../components/ui'
import { taskService } from '../services/tasks'
import type { Task, TaskCreate, TaskPatch, TaskPriority, TaskStatus } from '../types/api'
import { formatDateTime } from '../utils/date'

type TaskFilter = 'all' | 'pending' | 'in_progress' | 'completed' | 'overdue'

export default function TasksPage() {
  const [tasks, setTasks] = useState<Task[]>([])
  const [overdue, setOverdue] = useState<Set<string>>(new Set())
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [filter, setFilter] = useState<TaskFilter>('all')
  const [editing, setEditing] = useState<Task | null>(null)
  const [showForm, setShowForm] = useState(false)

  const refresh = useCallback(async () => {
    try {
      const [allTasks, overdueTasks] = await Promise.all([taskService.list(), taskService.overdue()])
      setTasks(allTasks)
      setOverdue(new Set(overdueTasks.map((task) => task.task_id)))
      setError(null)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not load tasks.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    void Promise.all([taskService.list(), taskService.overdue()])
      .then(([allTasks, overdueTasks]) => {
        if (!active) return
        setTasks(allTasks)
        setOverdue(new Set(overdueTasks.map((task) => task.task_id)))
        setError(null)
      })
      .catch((reason: unknown) => {
        if (active) setError(reason instanceof Error ? reason.message : 'Could not load tasks.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => { active = false }
  }, [])

  const filtered = useMemo(() => tasks.filter((task) => {
    if (filter === 'overdue') return overdue.has(task.task_id)
    return filter === 'all' || task.status === filter
  }), [tasks, filter, overdue])

  const saveTask = async (payload: TaskCreate | TaskPatch) => {
    try {
      if (editing) await taskService.update(editing.task_id, payload as TaskPatch)
      else await taskService.create(payload as TaskCreate)
      setShowForm(false)
      setEditing(null)
      await refresh()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Task could not be saved.')
    }
  }

  const updateStatus = async (task: Task, status: TaskStatus) => {
    try {
      await taskService.update(task.task_id, { status })
      await refresh()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Task could not be updated.')
    }
  }

  const removeTask = async (task: Task) => {
    if (!window.confirm(`Permanently delete "${task.title}"? This also removes associated reminders.`)) return
    try {
      await taskService.delete(task.task_id)
      await refresh()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Task could not be deleted.')
    }
  }

  const openNew = () => { setEditing(null); setShowForm(true) }
  const openEdit = (task: Task) => { setEditing(task); setShowForm(true) }

  return (
    <div className="page-content">
      <PageHeading
        eyebrow="TASK MANAGEMENT"
        title="Make room for what matters."
        description="Tasks are stored by JARVIS and stay in sync with chat and reminders."
        action={<Button variant="primary" onClick={openNew}><Plus size={16} /> Add task</Button>}
      />
      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      <div className="task-summary-row">
        <span><strong>{tasks.filter((task) => task.status === 'pending').length}</strong> pending</span>
        <span><strong>{tasks.filter((task) => task.status === 'in_progress').length}</strong> in progress</span>
        <span className={overdue.size ? 'overdue-text' : ''}><strong>{overdue.size}</strong> overdue</span>
        <span><strong>{tasks.filter((task) => task.status === 'completed').length}</strong> completed</span>
      </div>
      <Panel className="task-list-panel">
        <div className="list-toolbar">
          <div className="filter-tabs" role="tablist" aria-label="Filter tasks">
            {(['all', 'pending', 'in_progress', 'completed', 'overdue'] as TaskFilter[]).map((value) => (
              <button key={value} role="tab" aria-selected={filter === value} className={filter === value ? 'filter-tab filter-active' : 'filter-tab'} onClick={() => setFilter(value)}>
                {value === 'in_progress' ? 'In progress' : value[0].toUpperCase() + value.slice(1).replace('_', ' ')}
              </button>
            ))}
          </div>
          <span className="muted small-text">{filtered.length} {filtered.length === 1 ? 'task' : 'tasks'}</span>
        </div>
        {loading ? <div className="loading-line"><span className="spinner" />Loading tasks…</div> : filtered.length === 0 ? (
          <EmptyState icon={CircleCheck} title={filter === 'overdue' ? 'You are all caught up.' : 'No tasks here yet.'} description={filter === 'all' ? 'Create a task or ask JARVIS in chat.' : 'Choose another filter or add a new task.'} />
        ) : <div className="task-list">{filtered.map((task) => (
          <article className={`task-row ${overdue.has(task.task_id) ? 'task-overdue' : ''}`} key={task.task_id}>
            <span className={`task-status-mark task-mark-${task.status}`} aria-hidden="true">{task.status === 'completed' ? <Check size={14} /> : <span />}</span>
            <div className="task-main">
              <div className="task-title-line"><h3>{task.title}</h3>{overdue.has(task.task_id) && <StatusBadge state="warning" label="Overdue" />}</div>
              <p>{task.description}</p>
              <div className="task-meta">
                <span className={`task-status-label task-label-${task.status}`}>{task.status.replace('_', ' ')}</span>
                {task.priority && <span className={`priority-label priority-${task.priority}`}><span />{task.priority} priority</span>}
                {task.due_date && <span className="task-due"><CalendarClock size={13} />{formatDateTime(task.due_date)}</span>}
              </div>
            </div>
            <div className="task-actions">
              {task.status !== 'completed' && task.status !== 'cancelled' && <button className="icon-button action-complete" title="Mark complete" aria-label={`Complete ${task.title}`} onClick={() => void updateStatus(task, 'completed')}><Check size={16} /></button>}
              {task.status === 'pending' && <button className="icon-button" title="Start task" aria-label={`Start ${task.title}`} onClick={() => void updateStatus(task, 'in_progress')}><Clock3 size={16} /></button>}
              {task.status !== 'completed' && task.status !== 'cancelled' && <button className="icon-button" title="Cancel task" aria-label={`Cancel ${task.title}`} onClick={() => void updateStatus(task, 'cancelled')}><CircleAlert size={16} /></button>}
              <button className="icon-button" title="Edit task" aria-label={`Edit ${task.title}`} onClick={() => openEdit(task)}><Pencil size={15} /></button>
              <button className="icon-button icon-danger" title="Delete task" aria-label={`Delete ${task.title}`} onClick={() => void removeTask(task)}><Trash2 size={15} /></button>
            </div>
          </article>
        ))}</div>}
      </Panel>
      {showForm && <TaskEditor task={editing} onClose={() => { setShowForm(false); setEditing(null) }} onSave={saveTask} />}
    </div>
  )
}

function TaskEditor({
  task,
  onClose,
  onSave,
}: {
  task: Task | null
  onClose: () => void
  onSave: (value: TaskCreate | TaskPatch) => Promise<void>
}) {
  const [title, setTitle] = useState(task?.title ?? '')
  const [description, setDescription] = useState(task?.description ?? '')
  const [dueDate, setDueDate] = useState(toLocalDateTime(task?.due_date ?? null))
  const [priority, setPriority] = useState<TaskPriority | ''>(task?.priority ?? '')
  const [autoReminder, setAutoReminder] = useState(true)
  const [saving, setSaving] = useState(false)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setSaving(true)
    try {
      const due_date = dueDate ? new Date(dueDate).toISOString() : null
      if (task) {
        await onSave({
          title: title.trim(),
          description: description.trim(),
          due_date,
          priority: priority || null,
        })
      } else {
        await onSave({
          title: title.trim(),
          description: description.trim(),
          due_date,
          ...(priority ? { priority } : {}),
          auto_reminder: autoReminder,
        })
      }
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
      <Panel className="task-editor" >
        <div className="modal-heading"><div><span className="eyebrow">{task ? 'UPDATE TASK' : 'NEW TASK'}</span><h2>{task ? 'Edit task' : 'Create a task'}</h2></div><button className="icon-button" onClick={onClose} aria-label="Close dialog">×</button></div>
        <form onSubmit={(event) => void submit(event)}>
          <label className="field-label">Title<input autoFocus required maxLength={200} value={title} onChange={(event) => setTitle(event.target.value)} placeholder="What needs to get done?" /></label>
          <label className="field-label">Description<textarea required maxLength={4000} rows={3} value={description} onChange={(event) => setDescription(event.target.value)} placeholder="Add a few useful details…" /></label>
          <div className="form-grid">
            <label className="field-label">Due date<input type="datetime-local" value={dueDate} onChange={(event) => setDueDate(event.target.value)} /></label>
            <label className="field-label">Priority<select value={priority} onChange={(event) => setPriority(event.target.value as TaskPriority | '')}><option value="">Not set</option><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option></select></label>
          </div>
          {!task && <label className="toggle-row form-toggle"><input type="checkbox" checked={autoReminder} onChange={(event) => setAutoReminder(event.target.checked)} /><span className="toggle-track" /><span>Create the default reminder when due date is set</span></label>}
          <div className="modal-actions"><Button type="button" onClick={onClose}>Cancel</Button><Button type="submit" variant="primary" disabled={saving}>{saving ? 'Saving…' : task ? 'Save changes' : 'Create task'}</Button></div>
        </form>
      </Panel>
    </div>
  )
}

function toLocalDateTime(value: string | null): string {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16)
}
