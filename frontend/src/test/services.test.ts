import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, apiRequest, normalizeApiUrl, setApiBaseUrl } from '../services/api'
import { chatService } from '../services/chat'
import { reminderService } from '../services/reminders'
import { taskService } from '../services/tasks'
import { voiceService } from '../services/voice'

function jsonResponse(value: unknown, status = 200): Response {
  return new Response(JSON.stringify(value), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('backend API client', () => {
  beforeEach(() => {
    localStorage.clear()
    setApiBaseUrl('http://127.0.0.1:8000')
  })

  it('rejects non-loopback backend URLs before sending data', () => {
    expect(() => normalizeApiUrl('https://example.com')).toThrow(/localhost or loopback/)
    expect(normalizeApiUrl('http://localhost:9000/')).toBe('http://localhost:9000')
  })

  it('preserves session continuity and reads history from backend routes', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse({ assistant: 'JARVIS', response: 'Hi', session_id: 'session-id' }))
      .mockResolvedValueOnce(jsonResponse({ session_id: 'session-id', messages: [] }))
    vi.stubGlobal('fetch', fetchMock)
    const result = await chatService.send('Continue', 'session-id')
    await chatService.history(result.session_id)
    const firstRequest = fetchMock.mock.calls[0]
    expect(JSON.parse(String(firstRequest?.[1]?.body))).toEqual({
      message: 'Continue',
      session_id: 'session-id',
    })
    const secondRequest = fetchMock.mock.calls[1]
    expect(String(secondRequest?.[0])).toContain('/api/history/session-id')
  })

  it('uses existing task CRUD and reminder snooze APIs', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse({ task_id: 'task-id' }))
      .mockResolvedValueOnce(jsonResponse({ task_id: 'task-id', status: 'completed' }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(jsonResponse({ reminder_id: 'reminder-id' }))
      .mockResolvedValueOnce(jsonResponse({ reminder_id: 'reminder-id' }))
      .mockResolvedValueOnce(jsonResponse({ reminder_id: 'reminder-id' }))
    vi.stubGlobal('fetch', fetchMock)
    await taskService.create({ title: 'Review', description: 'Read the draft' })
    await taskService.update('task-id', { status: 'completed' })
    await taskService.delete('task-id')
    await reminderService.create({ task_id: 'task-id', minutes_before: 15 })
    await reminderService.snooze('reminder-id', 15)
    await reminderService.cancel('reminder-id')
    expect(String(fetchMock.mock.calls[0]?.[0])).toContain('/api/tasks')
    expect(fetchMock.mock.calls[1]?.[1]?.method).toBe('PATCH')
    expect(JSON.parse(String(fetchMock.mock.calls[1]?.[1]?.body))).toEqual({ status: 'completed' })
    expect(fetchMock.mock.calls[2]?.[1]?.method).toBe('DELETE')
    expect(String(fetchMock.mock.calls[2]?.[0])).toContain('/api/tasks/task-id')
    expect(String(fetchMock.mock.calls[3]?.[0])).toContain('/api/reminders')
    expect(String(fetchMock.mock.calls[4]?.[0])).toContain('/api/reminders/reminder-id/snooze')
    expect(JSON.parse(String(fetchMock.mock.calls[4]?.[1]?.body))).toEqual({ minutes: 15 })
    expect(String(fetchMock.mock.calls[5]?.[0])).toContain('/api/reminders/reminder-id/cancel')
  })

  it('uses the speak API response as playable audio', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('wav bytes', {
      status: 200,
      headers: { 'Content-Type': 'audio/wav' },
    })))
    const result = await voiceService.speak('Hello', 'en')
    expect(result.type).toBe('audio/wav')
    await expect(result.text()).resolves.toBe('wav bytes')
  })

  it('uploads voice commands as multipart form data and sends session ids', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({
      transcription: { text: 'hello', language: 'en', language_name: 'English', confidence: 1, duration_seconds: 1 },
      assistant: 'JARVIS',
      response: 'Hi',
      session_id: 'voice-session',
      tts_status: 'not_requested',
      tts_message: null,
      tts_language: null,
      audio_base64: null,
      audio_content_type: null,
    })))
    const file = new File(['sample'], 'sample.wav', { type: 'audio/wav' })
    await voiceService.command(file, 'voice-session', false)
    const request = vi.mocked(fetch).mock.calls[0]
    expect(String(request?.[0])).toContain('/api/voice/command')
    const body = request?.[1]?.body
    expect(body).toBeInstanceOf(FormData)
    if (body instanceof FormData) {
      expect(body.get('session_id')).toBe('voice-session')
    }
  })

  it('returns sanitized backend errors with session metadata available', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({
      detail: { message: 'AI service is unavailable.', session_id: 'preserved-session' },
    }, 503)))
    try {
      await apiRequest('/api/chat', { method: 'POST' })
      throw new Error('Expected request to fail.')
    } catch (reason) {
      expect(reason).toBeInstanceOf(ApiError)
      expect(reason).toMatchObject({ message: 'AI service is unavailable.', sessionId: 'preserved-session' })
    }
  })
})
