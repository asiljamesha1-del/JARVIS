import { useEffect, useState } from 'react'
import {
  ArrowUpRight,
  Activity,
  AudioLines,
  BellRing,
  CheckCircle2,
  CheckSquare2,
  Clock3,
  MessageSquareText,
  Sparkles,
} from 'lucide-react'
import type { PageId } from '../components/Sidebar'
import { EmptyState, ErrorBanner, MetricCard, PageHeading, Panel, StatusBadge } from '../components/ui'
import { chatService } from '../services/chat'
import { reminderService } from '../services/reminders'
import { taskService } from '../services/tasks'
import { useAppContext } from '../context/useAppContext'
import type { ConversationSession, Reminder, Task } from '../types/api'
import { formatDateTime } from '../utils/date'

export default function DashboardPage({
  navigate,
  selectSession,
}: {
  navigate: (page: PageId) => void
  selectSession: (id: string) => void
}) {
  const { connection, voiceStatus, statusError } = useAppContext()
  const [tasks, setTasks] = useState<Task[]>([])
  const [overdue, setOverdue] = useState<Task[]>([])
  const [reminders, setReminders] = useState<Reminder[]>([])
  const [sessions, setSessions] = useState<ConversationSession[]>([])
  const [error, setError] = useState<string | null>(null)
  const [now, setNow] = useState(() => new Date())

  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 30_000)
    return () => window.clearInterval(timer)
  }, [])

  useEffect(() => {
    let active = true
    void Promise.all([
      taskService.list(),
      taskService.overdue(),
      reminderService.list(),
      chatService.sessions(),
    ]).then(([taskData, overdueData, reminderData, sessionData]) => {
      if (!active) return
      setTasks(taskData)
      setOverdue(overdueData)
      setReminders(reminderData)
      setSessions(sessionData)
      setError(null)
    }).catch((reason: unknown) => {
      if (active) setError(reason instanceof Error ? reason.message : 'Dashboard data is unavailable.')
    })
    return () => { active = false }
  }, [])

  const pending = tasks.filter((task) => task.status === 'pending').length
  const inProgress = tasks.filter((task) => task.status === 'in_progress').length
  const greeting = now.getHours() < 12 ? 'Good morning' : now.getHours() < 18 ? 'Good afternoon' : 'Good evening'

  return (
    <div className="page-content">
      <PageHeading eyebrow="PERSONAL COMMAND CENTER" title="Your day, in focus." description="A clear view of your conversations, priorities, and local assistant services." />
      {statusError && <ErrorBanner message={statusError} />}
      {error && <ErrorBanner message={error} />}

      <section className="welcome-panel">
        <div className="welcome-copy">
          <div className="welcome-label"><Sparkles size={14} /> YOUR LOCAL ASSISTANT</div>
          <h2>{greeting}.</h2>
          <p>JARVIS is ready when you are. What would you like to work on?</p>
          <div className="welcome-actions">
            <button className="button button-primary" onClick={() => navigate('chat')}><MessageSquareText size={17} /> Start a conversation</button>
            <button className="button button-glass" onClick={() => navigate('voice')}><AudioLines size={17} /> Voice assistant</button>
          </div>
        </div>
        <div className="welcome-visual" aria-hidden="true">
          <div className="orbit orbit-one" /><div className="orbit orbit-two" /><div className="orbit orbit-three" />
          <div className="core-glow"><div className="core-symbol"><Sparkles size={31} /></div></div>
          <span className="orbit-dot dot-a" /><span className="orbit-dot dot-b" /><span className="orbit-dot dot-c" />
        </div>
        <div className="welcome-date">
          <span>{new Intl.DateTimeFormat(undefined, { weekday: 'long' }).format(now)}</span>
          <strong>{new Intl.DateTimeFormat(undefined, { month: 'long', day: 'numeric' }).format(now)}</strong>
          <small>{new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit' }).format(now)}</small>
        </div>
      </section>

      <div className="metrics-grid">
        <MetricCard label="Pending tasks" value={pending} detail={overdue.length ? `${overdue.length} overdue` : 'Everything in view'} icon={CheckSquare2} tone="cyan" />
        <MetricCard label="In progress" value={inProgress} detail="Active right now" icon={Activity} tone="blue" />
        <MetricCard label="Upcoming reminders" value={reminders.length} detail="Scheduled locally" icon={BellRing} tone="violet" />
        <MetricCard label="Conversations" value={sessions.length} detail="Saved in memory" icon={MessageSquareText} tone="green" />
      </div>

      <div className="dashboard-grid">
        <Panel className="service-panel">
          <div className="panel-heading">
            <div><span className="eyebrow">SYSTEM STATUS</span><h3>Local services</h3></div>
            <span className="panel-live"><span /> LIVE</span>
          </div>
          <div className="service-row">
            <span className="service-icon"><Activity size={17} /></span>
            <div className="service-copy"><strong>FastAPI backend</strong><small>Conversation, tasks & reminders</small></div>
            <StatusBadge state={connection} label={connection === 'online' ? 'Online' : connection === 'checking' ? 'Checking' : 'Offline'} />
          </div>
          <div className="service-row">
            <span className="service-icon service-blue"><Sparkles size={17} /></span>
            <div className="service-copy"><strong>Ollama</strong><small>Runtime status is not exposed by the API</small></div>
            <StatusBadge state="unknown" label="Not reported" />
          </div>
          <div className="service-row">
            <span className="service-icon service-violet"><AudioLines size={17} /></span>
            <div className="service-copy"><strong>Voice engines</strong><small>{voiceStatus ? `${voiceStatus.stt.model} · ${voiceStatus.tts.provider}` : 'Status unavailable'}</small></div>
            <StatusBadge state={voiceStatus?.stt.available && voiceStatus.tts.available ? 'online' : voiceStatus ? 'warning' : 'unknown'} label={voiceStatus?.stt.available && voiceStatus.tts.available ? 'Available' : voiceStatus ? 'Check setup' : 'Unknown'} />
          </div>
          <button className="text-link" onClick={() => navigate('settings')}>View system settings <ArrowUpRight size={14} /></button>
        </Panel>

        <Panel className="reminder-panel">
          <div className="panel-heading">
            <div><span className="eyebrow">NEXT UP</span><h3>Upcoming reminders</h3></div>
            <button className="icon-button" aria-label="Open reminders" onClick={() => navigate('reminders')}><ArrowUpRight size={17} /></button>
          </div>
          {reminders.length === 0 ? (
            <EmptyState icon={BellRing} title="Nothing scheduled" description="Your upcoming reminders will appear here." />
          ) : reminders.slice(0, 4).map((reminder) => (
            <div className="compact-row" key={reminder.reminder_id}>
              <span className="timeline-dot" />
              <div><strong>{reminder.task_title ?? 'Untitled task'}</strong><small>{formatDateTime(reminder.reminder_time)}</small></div>
              <span className="compact-time">{relativeTime(reminder.reminder_time)}</span>
            </div>
          ))}
          <button className="text-link" onClick={() => navigate('reminders')}>Manage reminders <ArrowUpRight size={14} /></button>
        </Panel>

        <Panel className="recent-panel">
          <div className="panel-heading">
            <div><span className="eyebrow">YOUR MEMORY</span><h3>Recent conversations</h3></div>
            <button className="icon-button" aria-label="Open history" onClick={() => navigate('history')}><ArrowUpRight size={17} /></button>
          </div>
          {sessions.length === 0 ? (
            <EmptyState icon={MessageSquareText} title="A fresh start" description="Your saved conversations will show up here." />
          ) : sessions.slice(0, 4).map((session) => (
            <button className="session-row" key={session.session_id} onClick={() => selectSession(session.session_id)}>
              <span className="session-avatar"><MessageSquareText size={16} /></span>
              <span className="session-copy"><strong>Conversation</strong><small>{formatDateTime(session.updated_at)}</small></span>
              <span className="session-id">{session.session_id.slice(0, 8)}</span>
            </button>
          ))}
          <button className="text-link" onClick={() => navigate('history')}>Browse conversation history <ArrowUpRight size={14} /></button>
        </Panel>

        <Panel className="quick-panel">
          <div className="panel-heading"><div><span className="eyebrow">SHORTCUTS</span><h3>Quick actions</h3></div><Clock3 size={17} className="muted-icon" /></div>
          <div className="quick-actions">
            <button onClick={() => navigate('tasks')}><span className="quick-action-icon"><CheckCircle2 size={17} /></span><span><strong>Create a task</strong><small>Plan your next step</small></span><ArrowUpRight size={15} /></button>
            <button onClick={() => navigate('reminders')}><span className="quick-action-icon quick-action-violet"><BellRing size={17} /></span><span><strong>Set a reminder</strong><small>Keep a deadline close</small></span><ArrowUpRight size={15} /></button>
            <button onClick={() => navigate('voice')}><span className="quick-action-icon quick-action-blue"><AudioLines size={17} /></span><span><strong>Speak to JARVIS</strong><small>Use your microphone</small></span><ArrowUpRight size={15} /></button>
          </div>
        </Panel>
      </div>
    </div>
  )
}

function relativeTime(value: string): string {
  const date = new Date(value)
  const delta = date.getTime() - Date.now()
  if (!Number.isFinite(delta)) return ''
  const hours = Math.round(delta / 3_600_000)
  if (hours < 1) return 'Soon'
  if (hours < 24) return `In ${hours}h`
  return `In ${Math.ceil(hours / 24)}d`
}
