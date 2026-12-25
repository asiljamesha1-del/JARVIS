import { useCallback, useEffect, useState } from 'react'
import { ArrowUpRight, Clock3, MessageSquareText, Trash2 } from 'lucide-react'
import { Button, EmptyState, ErrorBanner, PageHeading, Panel } from '../components/ui'
import { chatService } from '../services/chat'
import type { ConversationSession } from '../types/api'
import { formatDateTime } from '../utils/date'

export default function HistoryPage({ openSession }: { openSession: (id: string) => void }) {
  const [sessions, setSessions] = useState<ConversationSession[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    try {
      setSessions(await chatService.sessions())
      setError(null)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Conversation history is unavailable.')
    } finally {
      setLoading(false)
    }
  }, [])
  useEffect(() => {
    let active = true
    void chatService.sessions()
      .then((loadedSessions) => {
        if (!active) return
        setSessions(loadedSessions)
        setError(null)
      })
      .catch((reason: unknown) => {
        if (active) setError(reason instanceof Error ? reason.message : 'Conversation history is unavailable.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => { active = false }
  }, [])

  const remove = async (session: ConversationSession) => {
    if (!window.confirm('Delete this conversation and all saved messages?')) return
    try {
      await chatService.deleteHistory(session.session_id)
      await refresh()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Conversation could not be deleted.')
    }
  }

  return (
    <div className="page-content">
      <PageHeading eyebrow="PERSISTENT MEMORY" title="Every thread, in one place." description="Conversation history is loaded directly from your local JARVIS database." />
      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      <Panel className="history-panel">
        <div className="panel-heading"><div><span className="eyebrow">SAVED SESSIONS</span><h3>{sessions.length} conversations</h3></div><Clock3 size={17} className="muted-icon" /></div>
        {loading ? <div className="loading-line"><span className="spinner" />Loading conversation history…</div> : sessions.length === 0 ? (
          <EmptyState icon={MessageSquareText} title="No conversation history" description="Start a conversation and it will be saved here automatically." />
        ) : <div className="history-list">{sessions.map((session) => (
          <article className="history-row" key={session.session_id}>
            <span className="history-icon"><MessageSquareText size={17} /></span>
            <div className="history-main"><strong>Conversation</strong><small>Session {session.session_id}</small></div>
            <div className="history-date"><span>Last active</span><strong>{formatDateTime(session.updated_at)}</strong></div>
            <Button variant="ghost" onClick={() => openSession(session.session_id)}>Open <ArrowUpRight size={14} /></Button>
            <button className="icon-button icon-danger" aria-label={`Delete conversation ${session.session_id}`} onClick={() => void remove(session)}><Trash2 size={15} /></button>
          </article>
        ))}</div>}
      </Panel>
    </div>
  )
}
