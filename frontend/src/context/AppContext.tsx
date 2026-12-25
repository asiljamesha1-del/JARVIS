import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { apiRequest, getApiBaseUrl, setApiBaseUrl } from '../services/api'
import { voiceService } from '../services/voice'
import { useWakeWord } from '../hooks/useWakeWord'
import type { BackendInfo, VoiceStatus } from '../types/api'
import { AppContext } from './app-context'
import type { AppContextValue, ConnectionState } from './app-context'

function readPreference<T extends string | boolean>(key: string, fallback: T): T {
  try {
    const saved = localStorage.getItem(key)
    if (saved === null) return fallback
    if (typeof fallback === 'boolean') return (saved === 'true') as T
    return saved as T
  } catch {
    return fallback
  }
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [apiUrl, setApiUrlState] = useState(getApiBaseUrl)
  const [connection, setConnection] = useState<ConnectionState>('checking')
  const [backendInfo, setBackendInfo] = useState<BackendInfo | null>(null)
  const [voiceStatus, setVoiceStatus] = useState<VoiceStatus | null>(null)
  const [statusError, setStatusError] = useState<string | null>(null)
  const [theme, setThemeState] = useState<'dark' | 'light'>(() =>
    readPreference('jarvis.theme', 'dark'),
  )
  const [autoPlayVoice, setAutoPlayVoiceState] = useState<boolean>(() =>
    readPreference('jarvis.autoPlayVoice', false),
  )
  const wakeWord = useWakeWord()
  const reconnectWakeWord = wakeWord.reconnectWakeWord

  const refreshStatus = useCallback(async () => {
    try {
      const info = await apiRequest<BackendInfo>('/')
      setBackendInfo(info)
      setConnection(info.status === 'online' ? 'online' : 'offline')
      setStatusError(null)
    } catch (error) {
      setBackendInfo(null)
      setConnection('offline')
      setStatusError(error instanceof Error ? error.message : 'Backend unavailable.')
    }
    try {
      setVoiceStatus(await voiceService.status())
    } catch {
      setVoiceStatus(null)
    }
  }, [])

  useEffect(() => {
    const initialCheck = window.setTimeout(() => void refreshStatus(), 0)
    const timer = window.setInterval(() => void refreshStatus(), 30_000)
    return () => {
      window.clearTimeout(initialCheck)
      window.clearInterval(timer)
    }
  }, [refreshStatus, apiUrl])

  const updateApiUrl = useCallback((url: string) => {
    const normalized = setApiBaseUrl(url)
    setApiUrlState(normalized)
    reconnectWakeWord()
    return normalized
  }, [reconnectWakeWord])

  const setTheme = useCallback((next: 'dark' | 'light') => {
    setThemeState(next)
    try {
      localStorage.setItem('jarvis.theme', next)
    } catch {
      // The selected theme remains active for the current app run.
    }
  }, [])
  const setAutoPlayVoice = useCallback((enabled: boolean) => {
    setAutoPlayVoiceState(enabled)
    try {
      localStorage.setItem('jarvis.autoPlayVoice', String(enabled))
    } catch {
      // The selected playback preference remains active for the current app run.
    }
  }, [])

  const value = useMemo<AppContextValue>(
    () => ({
      apiUrl,
      setApiUrl: updateApiUrl,
      connection,
      backendInfo,
      voiceStatus,
      statusError,
      refreshStatus,
      theme,
      setTheme,
      autoPlayVoice,
      setAutoPlayVoice,
      ...wakeWord,
    }),
    [
      apiUrl,
      updateApiUrl,
      connection,
      backendInfo,
      voiceStatus,
      statusError,
      refreshStatus,
      theme,
      setTheme,
      autoPlayVoice,
      setAutoPlayVoice,
      wakeWord,
    ],
  )

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>
}
