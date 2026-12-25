import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Check, Copy, MessageSquareText, Plus, Send, Trash2 } from 'lucide-react'
import { ApiError } from '../services/api'
import { chatService } from '../services/chat'
import type { ConversationMessage, ConversationSession } from '../types/api'
import { Button, EmptyState, ErrorBanner, LoadingLine, Panel } from '../components/ui'
import { formatDateTime } from '../utils/date'

export default function ChatPage({
  sessionId,
  setSessionId,
}: {
  sessionId: string | null
  setSessionId: (id: string | null) => void
}) {
  const [messages, setMessages] = useState<ConversationMessage[]>([])
  const [sessions, setSessions] = useState<ConversationSession[]>([])
  const [draft, setDraft] = useState('')
  const [sending, setSending] = useState(false)
  const [loadingHistory, setLoadingHistory] = useState(Boolean(sessionId))
  const [error, setError] = useState<string | null>(null)
  const [copiedId, setCopiedId] = useState<number | null>(null)
  const bottomRef = useRef<HTMLDivElement>(null)

  const refreshSessions = useCallback(async () => {
    try {
      setSessions(await chatService.sessions())
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not load sessions.')
    }
  }, [])

  useEffect(() => {
    let active = true
    void chatService.sessions()
      .then((loadedSessions) => {
        if (active) setSessions(loadedSessions)
      })
      .catch((reason: unknown) => {
        if (active) setError(reason instanceof Error ? reason.message : 'Could not load sessions.')
      })
    return () => { active = false }
  }, [])
  useEffect(() => {
    if (!sessionId) return
    let active = true
    void chatService.history(sessionId)
      .then((history) => {
        if (active) setMessages(history.messages)
      })
      .catch((reason: unknown) => {
        if (!active) return
        setMessages([])
        setError(reason instanceof Error ? reason.message : 'Could not load conversation history.')
      })
      .finally(() => {
        if (active) setLoadingHistory(false)
      })
    return () => { active = false }
  }, [sessionId])
  useEffect(() => { bottomRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'end' }) }, [messages, sending])

  const sendMessage = async (event?: FormEvent) => {
    event?.preventDefault()
    const message = draft.trim()
    if (!message || sending) return
    setDraft('')
    setSending(true)
    setError(null)
    try {
      const response = await chatService.send(message, sessionId)
      setSessionId(response.session_id)
      const history = await chatService.history(response.session_id)
      setMessages(history.messages)
      await refreshSessions()
    } catch (reason) {
      if (reason instanceof ApiError && reason.sessionId) {
        setSessionId(reason.sessionId)
        try {
          setMessages((await chatService.history(reason.sessionId)).messages)
        } catch {
          // Keep the original API failure visible.
        }
      } else {
        setMessages((current) => [...current, {
          id: Date.now(),
          role: 'user',
          content: message,
          created_at: new Date().toISOString(),
        }])
      }
      setError(reason instanceof Error ? reason.message : 'Message could not be sent.')
    } finally {
      setSending(false)
    }
  }

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      void sendMessage()
    }
  }

  const copyMessage = async (message: ConversationMessage) => {
    try {
      await navigator.clipboard.writeText(message.content)
      setCopiedId(message.id)
      window.setTimeout(() => setCopiedId(null), 1500)
    } catch {
      setError('Clipboard access is unavailable.')
    }
  }

  const deleteSession = async () => {
    if (!sessionId || !window.confirm('Delete this conversation and all of its messages?')) return
    try {
      await chatService.deleteHistory(sessionId)
      setSessionId(null)
      setMessages([])
      await refreshSessions()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Conversation could not be deleted.')
    }
  }

  return (
    <div className="page-content chat-page">
      <div className="chat-layout">
        <Panel className="chat-sessions">
          <div className="chat-session-heading">
            <div><span className="eyebrow">MEMORY</span><h3>Conversations</h3></div>
            <Button aria-label="Start new conversation" onClick={() => { setMessages([]); setError(null); setLoadingHistory(false); setSessionId(null) }}><Plus size={16} /></Button>
          </div>
          <div className="session-list">
            {sessions.length === 0 ? <p className="muted small-pad">No saved conversations yet.</p> : sessions.map((session) => (
              <button
                key={session.session_id}
                className={`chat-session-item ${session.session_id === sessionId ? 'chat-session-active' : ''}`}
                onClick={() => { setError(null); setLoadingHistory(true); setSessionId(session.session_id) }}
              >
                <MessageSquareText size={16} />
                <span><strong>Conversation</strong><small>{formatDateTime(session.updated_at, false)}</small></span>
              </button>
            ))}
          </div>
          {sessionId && <Button variant="ghost" className="delete-chat" onClick={() => void deleteSession()}><Trash2 size={15} /> Delete conversation</Button>}
        </Panel>

        <Panel className="chat-window">
          <div className="chat-window-header">
            <div className="assistant-avatar"><span className="avatar-core"><span /></span></div>
            <div><strong>JARVIS</strong><small>Local assistant · private conversation</small></div>
            <span className="chat-header-live"><span /> SESSION {sessionId ? sessionId.slice(0, 8).toUpperCase() : 'NEW'}</span>
          </div>
          {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
          <div className="message-list" aria-live="polite">
            {loadingHistory ? <LoadingLine label="Loading conversation…" /> : messages.length === 0 ? (
              <div className="chat-empty">
                <EmptyState icon={MessageSquareText} title="A clear channel." description="Ask a question, plan a task, or explore an idea with JARVIS." />
                <div className="prompt-chips">
                  {['Help me plan my day', 'Show my pending tasks', 'What can you help me with?'].map((prompt) => (
                    <button key={prompt} onClick={() => setDraft(prompt)}>{prompt}</button>
                  ))}
                </div>
              </div>
            ) : messages.map((message) => (
              <article className={`message-row message-${message.role}`} key={message.id}>
                {message.role === 'assistant' && <div className="message-avatar"><span className="avatar-core avatar-small"><span /></span></div>}
                <div className="message-content-wrap">
                  <div className="message-meta"><strong>{message.role === 'assistant' ? 'JARVIS' : 'You'}</strong><time>{formatDateTime(message.created_at)}</time></div>
                  <div className="message-bubble">
                    {message.role === 'assistant'
                      ? <div className="markdown-body"><ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown></div>
                      : <p>{message.content}</p>}
                  </div>
                  {message.role === 'assistant' && <button className="copy-action" onClick={() => void copyMessage(message)}>{copiedId === message.id ? <Check size={13} /> : <Copy size={13} />}{copiedId === message.id ? 'Copied' : 'Copy'}</button>}
                </div>
              </article>
            ))}
            {sending && <div className="typing-indicator"><span className="message-avatar"><span className="avatar-core avatar-small"><span /></span></span><div><span /><span /><span /></div><small>JARVIS is thinking</small></div>}
            <div ref={bottomRef} />
          </div>
          <form className="composer" onSubmit={(event) => void sendMessage(event)}>
            <textarea
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Message JARVIS…"
              aria-label="Message JARVIS"
              rows={1}
              disabled={sending}
            />
            <div className="composer-bottom"><span>Enter to send · Shift + Enter for a new line</span><Button variant="primary" type="submit" disabled={!draft.trim() || sending}><Send size={16} /> Send</Button></div>
          </form>
        </Panel>
      </div>
    </div>
  )
}
