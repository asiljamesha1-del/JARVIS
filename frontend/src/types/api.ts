export type TaskStatus = 'pending' | 'in_progress' | 'completed' | 'cancelled'
export type TaskPriority = 'low' | 'medium' | 'high'
export type ReminderStatus = 'scheduled' | 'delivered' | 'cancelled'

export interface ChatResponse {
  assistant: string
  response: string
  session_id: string
}

export interface ConversationMessage {
  id: number
  role: 'user' | 'assistant'
  content: string
  created_at: string
}

export interface ConversationHistory {
  session_id: string
  messages: ConversationMessage[]
}

export interface ConversationSession {
  session_id: string
  created_at: string
  updated_at: string
}

export interface Task {
  task_id: string
  title: string
  description: string
  status: TaskStatus
  priority: TaskPriority | null
  due_date: string | null
  created_at: string
  updated_at: string
}

export interface TaskCreate {
  title: string
  description: string
  due_date?: string | null
  priority?: TaskPriority
  auto_reminder?: boolean
}

export interface TaskPatch {
  title?: string
  description?: string
  due_date?: string | null
  priority?: TaskPriority | null
  status?: TaskStatus
}

export interface Reminder {
  reminder_id: string
  task_id: string
  task_title: string | null
  reminder_time: string
  message: string
  status: ReminderStatus
  notification_status: string
  created_at: string
  snooze_count: number
  last_notification_at: string | null
}

export interface ReminderEvent {
  event_id: number
  reminder_id: string
  task_id: string
  event_type: string
  occurred_at: string
  details: string | null
}

export interface ReminderCreate {
  task_id: string
  reminder_time?: string
  minutes_before?: number
  message?: string
}

export interface VoiceLanguageStatus {
  voice: string
  configured: boolean
  available: boolean
  loaded: boolean
}

export interface VoiceStatus {
  max_audio_seconds: number
  max_upload_mb: number
  supported_languages: Record<string, string>
  stt: {
    provider: string
    available: boolean
    engine_installed: boolean
    model: string
    model_loaded: boolean
    requested_device: string
    active_device: string | null
    compute_type: string
    supported_languages: string[]
  }
  tts: {
    provider: string
    available: boolean
    engine_installed: boolean
    languages: Record<string, VoiceLanguageStatus>
    supported_languages: string[]
  }
}

export interface WakeWordStatus {
  provider_installed: boolean
  model_installed: boolean
  model_loaded: boolean
  missing_files: string[]
  model_validation_error: string | null
  license: string
}

export interface VoiceTranscription {
  text: string
  language: string
  language_name: string
  confidence: number | null
  duration_seconds: number | null
}

export interface VoiceCommandResponse {
  transcription: VoiceTranscription
  assistant: string
  response: string
  session_id: string
  tts_status: string
  tts_message: string | null
  tts_language: string | null
  audio_base64: string | null
  audio_content_type: string | null
}

export interface BackendInfo {
  assistant: string
  status: string
}
