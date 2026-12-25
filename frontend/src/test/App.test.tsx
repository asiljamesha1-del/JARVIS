import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { backendInfo, voiceStatus } from './fixtures'

const sessionId = 'c122e035-b322-49f4-a19b-473f64c0c302'
const messages = [
  { id: 1, role: 'user', content: 'Hello JARVIS', created_at: '2026-01-05T10:00:00Z' },
  { id: 2, role: 'assistant', content: 'Hello. How can I help?', created_at: '2026-01-05T10:00:02Z' },
]

function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function mockBackend() {
  const requests: { url: string; init?: RequestInit }[] = []
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    requests.push({ url, init })
    if (url.endsWith('/')) return jsonResponse(backendInfo)
    if (url.endsWith('/api/voice/status')) return jsonResponse(voiceStatus)
    if (url.endsWith('/api/tasks') || url.endsWith('/api/tasks/overdue')) return jsonResponse([])
    if (url.endsWith('/api/reminders?status=scheduled') || url.endsWith('/api/reminders/history?limit=100')) return jsonResponse([])
    if (url.endsWith('/api/sessions')) return jsonResponse([])
    if (url.endsWith('/api/chat')) return jsonResponse({ assistant: 'JARVIS', response: 'Hello. How can I help?', session_id: sessionId })
    if (url.endsWith(`/api/history/${sessionId}`)) return jsonResponse({ session_id: sessionId, messages })
    return jsonResponse({ detail: 'Not found' }, 404)
  }))
  return requests
}

describe('desktop interface', () => {
  beforeEach(() => {
    localStorage.clear()
    mockBackend()
  })

  it('starts on the live dashboard and navigates to chat', async () => {
    const user = userEvent.setup()
    render(<App />)
    expect(await screen.findByRole('heading', { name: 'Your day, in focus.' })).toBeInTheDocument()
    expect(screen.getByText('Ollama')).toBeInTheDocument()
    expect(screen.getByText('Not reported')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Chat' }))
    expect(await screen.findByRole('textbox', { name: 'Message JARVIS' })).toBeInTheDocument()
  })

  it('creates a chat session and reuses its returned session id', async () => {
    const user = userEvent.setup()
    const requests = mockBackend()
    render(<App />)
    await user.click(await screen.findByRole('button', { name: 'Chat' }))
    const input = await screen.findByRole('textbox', { name: 'Message JARVIS' })
    await user.type(input, 'Hello JARVIS')
    await user.click(screen.getByRole('button', { name: /send/i }))
    expect(await screen.findByText('Hello. How can I help?')).toBeInTheDocument()
    await waitFor(() => {
      const request = requests.find((entry) => entry.url.endsWith('/api/chat'))
      expect(request).toBeDefined()
      expect(JSON.parse(String(request?.init?.body))).toEqual({ message: 'Hello JARVIS' })
    })
    await user.type(input, 'Continue this conversation')
    await user.click(screen.getByRole('button', { name: /send/i }))
    await waitFor(() => {
      const chatRequests = requests.filter((entry) => entry.url.endsWith('/api/chat'))
      expect(JSON.parse(String(chatRequests[1]?.init?.body))).toEqual({
        message: 'Continue this conversation',
        session_id: sessionId,
      })
    })
  })

  it('renders API error details instead of an invented connected state', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => jsonResponse({ detail: 'Backend unavailable.' }, 503)))
    render(<App />)
    await waitFor(() => {
      expect(screen.getAllByRole('alert').some((alert) => alert.textContent?.includes('Backend unavailable.'))).toBe(true)
    })
  })
})
