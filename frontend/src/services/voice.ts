import type { VoiceCommandResponse, VoiceStatus, VoiceTranscription, WakeWordStatus } from '../types/api'
import { apiBlob, apiRequest, jsonOptions } from './api'

export const voiceService = {
  status(): Promise<VoiceStatus> {
    return apiRequest('/api/voice/status')
  },
  wakeStatus(): Promise<WakeWordStatus> {
    return apiRequest('/api/voice/wake/status')
  },
  downloadWakeModel(): Promise<{ status: string }> {
    return apiRequest('/api/voice/wake/model', { method: 'POST' })
  },
  transcribe(file: File): Promise<VoiceTranscription> {
    const form = new FormData()
    form.append('file', file, file.name || 'recording.webm')
    return apiRequest('/api/voice/transcribe', { method: 'POST', body: form })
  },
  command(
    file: File,
    sessionId: string | null,
    includeAudio: boolean,
  ): Promise<VoiceCommandResponse> {
    const form = new FormData()
    form.append('file', file, file.name || 'recording.webm')
    if (sessionId) form.append('session_id', sessionId)
    form.append('include_audio', String(includeAudio))
    return apiRequest('/api/voice/command', { method: 'POST', body: form })
  },
  speak(text: string, language?: string): Promise<Blob> {
    return apiBlob('/api/voice/speak', jsonOptions('POST', { text, language }))
  },
}
