import { useEffect, useState } from 'react'
import { Activity, CircleHelp, Mic, MicOff, Square } from 'lucide-react'
import { AppProvider } from './context/AppContext'
import { useAppContext } from './context/useAppContext'
import { Sidebar, type PageId } from './components/Sidebar'
import { StatusBadge } from './components/ui'
import DashboardPage from './pages/DashboardPage'
import ChatPage from './pages/ChatPage'
import VoicePage from './pages/VoicePage'
import TasksPage from './pages/TasksPage'
import RemindersPage from './pages/RemindersPage'
import HistoryPage from './pages/HistoryPage'
import SettingsPage from './pages/SettingsPage'
import './App.css'

const titles: Record<PageId, { title: string; section: string }> = {
  dashboard: { title: 'Overview', section: 'COMMAND CENTER' },
  chat: { title: 'Conversation', section: 'JARVIS CHAT' },
  voice: { title: 'Voice assistant', section: 'LOCAL VOICE' },
  tasks: { title: 'Your tasks', section: 'PRODUCTIVITY' },
  reminders: { title: 'Reminders', section: 'SCHEDULE' },
  history: { title: 'Conversation history', section: 'MEMORY' },
  settings: { title: 'Preferences', section: 'CONFIGURATION' },
}

function DesktopApp() {
  const [page, setPage] = useState<PageId>('dashboard')
  const [collapsed, setCollapsed] = useState(false)
  const [sessionId, setSessionId] = useState<string | null>(() => {
    try {
      return localStorage.getItem('jarvis.activeSession')
    } catch {
      return null
    }
  })
  const {
    connection,
    theme,
    backendInfo,
    voiceStatus,
    wakeEnabled,
    microphoneMuted,
    wakeState,
    interruptResponse,
  } = useAppContext()

  useEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])

  const updateSession = (id: string | null) => {
    setSessionId(id)
    try {
      if (id) localStorage.setItem('jarvis.activeSession', id)
      else localStorage.removeItem('jarvis.activeSession')
    } catch {
      // Session selection remains available for the current app run.
    }
  }

  return (
    <div className="app-shell">
      <Sidebar
        page={page}
        collapsed={collapsed}
        connection={connection}
        onNavigate={setPage}
        onToggle={() => setCollapsed((value) => !value)}
      />
      <main className="main-area">
        <header className="topbar">
          <div className="topbar-left">
            <span className="topbar-kicker">{titles[page].section}</span>
            <span className="topbar-divider">/</span>
            <span className="topbar-title">{titles[page].title}</span>
          </div>
          <div className="topbar-right">
            <span className="system-model"><span className="model-indicator" />{backendInfo?.assistant ?? 'JARVIS'} <span>LOCAL</span></span>
            <StatusBadge state={connection} label={connection === 'online' ? 'Connected' : connection === 'checking' ? 'Connecting' : 'Offline'} />
            <span className="topbar-separator" />
            <span className="topbar-voice" title={voiceStatus ? 'Voice provider status loaded' : 'Voice status unavailable'}>
              {voiceStatus ? <Activity size={15} /> : <CircleHelp size={15} />}
              {voiceStatus?.stt.available && voiceStatus.tts.available ? 'VOICE READY' : 'VOICE STATUS'}
            </span>
            <span className="topbar-voice" aria-label={`Microphone ${microphoneMuted ? 'muted' : wakeState}`}>
              {microphoneMuted ? <MicOff size={15} /> : <Mic size={15} />}
              {microphoneMuted ? 'MIC MUTED' : wakeEnabled ? wakeState.toUpperCase() : 'MIC OFF'}
            </span>
            {wakeState === 'speaking' && (
              <button className="button button-ghost" onClick={interruptResponse} aria-label="Interrupt JARVIS response">
                <Square size={13} />Interrupt
              </button>
            )}
          </div>
        </header>
        <div className="page-scroll">
          {page === 'dashboard' && <DashboardPage navigate={setPage} selectSession={(id) => { updateSession(id); setPage('chat') }} />}
          {page === 'chat' && <ChatPage sessionId={sessionId} setSessionId={updateSession} />}
          {page === 'voice' && <VoicePage />}
          {page === 'tasks' && <TasksPage />}
          {page === 'reminders' && <RemindersPage />}
          {page === 'history' && <HistoryPage openSession={(id) => { updateSession(id); setPage('chat') }} />}
          {page === 'settings' && <SettingsPage />}
        </div>
      </main>
    </div>
  )
}

function App() {
  return (
    <AppProvider>
      <DesktopApp />
    </AppProvider>
  )
}

export default App
