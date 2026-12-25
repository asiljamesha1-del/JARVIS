import { createContext } from 'react'
import type { BackendInfo, VoiceStatus, WakeWordStatus } from '../types/api'
import type { WakeWordState } from '../hooks/useWakeWord'

export type ConnectionState = 'checking' | 'online' | 'offline'

export interface AppContextValue {
  apiUrl: string
  setApiUrl: (url: string) => string
  connection: ConnectionState
  backendInfo: BackendInfo | null
  voiceStatus: VoiceStatus | null
  statusError: string | null
  refreshStatus: () => Promise<void>
  theme: 'dark' | 'light'
  setTheme: (theme: 'dark' | 'light') => void
  autoPlayVoice: boolean
  setAutoPlayVoice: (enabled: boolean) => void
  wakeEnabled: boolean
  microphoneMuted: boolean
  wakeSensitivity: number
  wakeState: WakeWordState
  wakeError: string | null
  wakeModelStatus: WakeWordStatus | null
  enableWakeWord: () => Promise<boolean>
  disableWakeWord: () => Promise<void>
  setMicrophoneMute: (muted: boolean) => Promise<void>
  setWakeSensitivity: (sensitivity: number) => void
  downloadWakeModel: () => Promise<void>
  interruptResponse: () => void
  getWakeStream: () => MediaStream | null
  pauseWakeWord: () => void
  resumeWakeWord: () => void
  reconnectWakeWord: () => void
}

export const AppContext = createContext<AppContextValue | null>(null)
