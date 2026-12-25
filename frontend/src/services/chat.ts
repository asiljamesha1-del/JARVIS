import type {
  ChatResponse,
  ConversationHistory,
  ConversationSession,
} from '../types/api'
import { apiRequest, jsonOptions } from './api'

export const chatService = {
  send(message: string, sessionId: string | null): Promise<ChatResponse> {
    return apiRequest('/api/chat', jsonOptions('POST', {
      message,
      ...(sessionId ? { session_id: sessionId } : {}),
    }))
  },
  sessions(): Promise<ConversationSession[]> {
    return apiRequest('/api/sessions')
  },
  history(sessionId: string): Promise<ConversationHistory> {
    return apiRequest(`/api/history/${encodeURIComponent(sessionId)}`)
  },
  deleteHistory(sessionId: string): Promise<{ session_id: string; deleted: boolean }> {
    return apiRequest(
      `/api/history/${encodeURIComponent(sessionId)}`,
      { method: 'DELETE' },
    )
  },
}
