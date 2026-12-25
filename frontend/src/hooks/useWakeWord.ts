import { useCallback, useEffect, useRef, useState } from 'react'
import { voiceService } from '../services/voice'
import { WakeWordClient, type WakeWordClientStatus } from '../services/wakeWord'
import type { WakeWordStatus } from '../types/api'

export type WakeWordState =
  | 'disabled'
  | 'permission_required'
  | 'listening'
  | 'recording'
  | 'processing'
  | 'speaking'
  | 'muted'
  | 'disconnected'
  | 'error'

const SESSION_KEY = 'jarvis.voiceSession'
const WAKE_ENABLED_KEY = 'jarvis.wakeEnabled'
const MICROPHONE_MUTED_KEY = 'jarvis.microphoneMuted'
const SENSITIVITY_KEY = 'jarvis.wakeSensitivity'

function readBoolean(key: string, fallback: boolean): boolean {
  try {
    const value = localStorage.getItem(key)
    return value === null ? fallback : value === 'true'
  } catch {
    return fallback
  }
}

function readSensitivity(): number {
  try {
    const value = Number(localStorage.getItem(SENSITIVITY_KEY))
    return Number.isFinite(value) && value >= 0.3 && value <= 0.8 ? value : 0.5
  } catch {
    return 0.5
  }
}

export function useWakeWord() {
  const [wakeEnabled, setWakeEnabled] = useState(() => readBoolean(WAKE_ENABLED_KEY, false))
  const [microphoneMuted, setMicrophoneMuted] = useState(() => readBoolean(MICROPHONE_MUTED_KEY, false))
  const [wakeSensitivity, setWakeSensitivityState] = useState(readSensitivity)
  const [wakeState, setWakeState] = useState<WakeWordState>(() => {
    if (readBoolean(MICROPHONE_MUTED_KEY, false)) return 'muted'
    return readBoolean(WAKE_ENABLED_KEY, false) ? 'permission_required' : 'disabled'
  })
  const [wakeError, setWakeError] = useState<string | null>(null)
  const [wakeModelStatus, setWakeModelStatus] = useState<WakeWordStatus | null>(null)
  const clientRef = useRef<WakeWordClient | null>(null)
  const recorderRef = useRef<MediaRecorder | null>(null)
  const chunksRef = useRef<BlobPart[]>([])
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const phaseRef = useRef<WakeWordState>('disabled')
  const recordingStartedAtRef = useRef(0)
  const lastVoiceAtRef = useRef(0)
  const voiceDetectedRef = useRef(false)
  const recordingTimeoutRef = useRef<number | null>(null)
  const mountedRef = useRef(true)
  const autoStartAttemptedRef = useRef(false)
  const startPromiseRef = useRef<Promise<boolean> | null>(null)

  const cancelCommandRecording = useCallback(() => {
    if (recordingTimeoutRef.current !== null) {
      window.clearTimeout(recordingTimeoutRef.current)
      recordingTimeoutRef.current = null
    }
    const recorder = recorderRef.current
    recorderRef.current = null
    if (recorder) {
      recorder.onstop = null
      if (recorder.state === 'recording') recorder.stop()
    }
    chunksRef.current = []
  }, [])

  const setState = useCallback((state: WakeWordState) => {
    phaseRef.current = state
    if (mountedRef.current) setWakeState(state)
  }, [])

  const finishSpeaking = useCallback(() => {
    const audio = audioRef.current
    audioRef.current = null
    if (audio) {
      audio.onended = null
      audio.onerror = null
      audio.pause()
      if (audio.src.startsWith('blob:')) URL.revokeObjectURL(audio.src)
    }
    if (!wakeEnabled || microphoneMuted) {
      setState(microphoneMuted ? 'muted' : 'disabled')
      return
    }
    setState('listening')
    clientRef.current?.setPaused(false)
  }, [microphoneMuted, setState, wakeEnabled])

  const updateClientStatus = useCallback((
    status: WakeWordClientStatus,
    message?: string,
  ) => {
    if (status === 'listening') {
      setWakeError(null)
      if (phaseRef.current !== 'recording' && phaseRef.current !== 'processing' && phaseRef.current !== 'speaking') {
        setState('listening')
      }
    } else {
      setWakeError(message ?? 'Wake-word service is unavailable.')
      setState(status)
    }
  }, [setState])

  const runCommand = useCallback(async (file: File) => {
    setState('processing')
    try {
      const sessionId = localStorage.getItem(SESSION_KEY)
      const response = await voiceService.command(file, sessionId, true)
      try {
        localStorage.setItem(SESSION_KEY, response.session_id)
      } catch {
        setWakeError('Voice session continuity is unavailable for this app run.')
      }
      if (!response.audio_base64 || !response.audio_content_type) {
        setWakeError(response.tts_message ?? 'JARVIS could not create a spoken response.')
        finishSpeaking()
        return
      }
      const binary = atob(response.audio_base64)
      const bytes = new Uint8Array(binary.length)
      for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index)
      const source = URL.createObjectURL(new Blob([bytes], { type: response.audio_content_type }))
      const audio = new Audio(source)
      audioRef.current = audio
      audio.onended = finishSpeaking
      audio.onerror = () => {
        setWakeError('JARVIS response audio could not be played.')
        finishSpeaking()
      }
      setState('speaking')
      await audio.play()
    } catch (error) {
      setWakeError(error instanceof Error ? error.message : 'Voice command could not be processed.')
      finishSpeaking()
    }
  }, [finishSpeaking, setState])

  const stopRecorder = useCallback(() => {
    const recorder = recorderRef.current
    if (recorder?.state === 'recording') recorder.stop()
  }, [])

  const onAudioLevel = useCallback((level: number) => {
    if (phaseRef.current !== 'recording') return
    const now = Date.now()
    if (level >= 0.018) {
      voiceDetectedRef.current = true
      lastVoiceAtRef.current = now
      return
    }
    const silenceDuration = voiceDetectedRef.current ? 1_200 : 5_000
    const silenceStarted = voiceDetectedRef.current ? lastVoiceAtRef.current : recordingStartedAtRef.current
    if (now - silenceStarted >= silenceDuration) stopRecorder()
    if (now - recordingStartedAtRef.current >= 12_000) stopRecorder()
  }, [stopRecorder])

  const activate = useCallback((score: number) => {
    const client = clientRef.current
    const stream = client?.mediaStream
    if (!client || !stream || typeof MediaRecorder === 'undefined') {
      setWakeError('A microphone recording session is not available.')
      setState('error')
      return
    }
    client.setPaused(true)
    setWakeError(null)
    setState('recording')
    try {
      const context = new AudioContext()
      const oscillator = context.createOscillator()
      const gain = context.createGain()
      oscillator.frequency.value = 660 + Math.min(score, 1) * 160
      gain.gain.setValueAtTime(0.08, context.currentTime)
      gain.gain.exponentialRampToValueAtTime(0.001, context.currentTime + 0.16)
      oscillator.connect(gain)
      gain.connect(context.destination)
      oscillator.start()
      oscillator.stop(context.currentTime + 0.16)
      oscillator.onended = () => void context.close()
    } catch {
      setWakeError('The activation tone could not be played.')
    }

    try {
      const recorder = new MediaRecorder(stream)
      recorderRef.current = recorder
      chunksRef.current = []
      recordingStartedAtRef.current = Date.now()
      lastVoiceAtRef.current = recordingStartedAtRef.current
      voiceDetectedRef.current = false
      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) chunksRef.current.push(event.data)
      }
      recorder.onstop = () => {
        if (recordingTimeoutRef.current !== null) {
          window.clearTimeout(recordingTimeoutRef.current)
          recordingTimeoutRef.current = null
        }
        recorderRef.current = null
        const contentType = recorder.mimeType || 'audio/webm'
        const file = new File(
          [new Blob(chunksRef.current, { type: contentType })],
          'jarvis-command.webm',
          { type: contentType },
        )
        chunksRef.current = []
        if (file.size === 0) {
          setWakeError('No command audio was captured. Returning to standby.')
          finishSpeaking()
          return
        }
        void runCommand(file)
      }
      recorder.start(250)
      recordingTimeoutRef.current = window.setTimeout(stopRecorder, 12_000)
    } catch {
      setWakeError('Could not start command recording.')
      finishSpeaking()
    }
  }, [finishSpeaking, runCommand, setState, stopRecorder])

  const createClient = useCallback(() => {
    const client = new WakeWordClient(wakeSensitivity, {
      onWake: activate,
      onStatus: updateClientStatus,
      onLevel: onAudioLevel,
    })
    clientRef.current = client
    return client
  }, [activate, onAudioLevel, updateClientStatus, wakeSensitivity])

  const start = useCallback(() => {
    if (startPromiseRef.current) return startPromiseRef.current
    const operation = (async () => {
      setWakeError(null)
      try {
        const model = await voiceService.wakeStatus()
        setWakeModelStatus(model)
        if (!model.provider_installed) {
          setWakeError('Install backend dependencies from requirements.txt to enable wake word.')
          setState('error')
          return false
        }
        if (!model.model_installed) {
          setWakeError(
            model.model_validation_error
              ? `Wake-word model validation failed: ${model.model_validation_error}`
              : 'Install and validate a licensed Hey JARVIS model in Settings before enabling wake word.',
          )
          setState('error')
          return false
        }
        const client = clientRef.current ?? createClient()
        await client.start()
        return true
      } catch (error) {
        setWakeError(error instanceof Error ? error.message : 'Microphone could not be started.')
        setState('error')
        return false
      }
    })()
    startPromiseRef.current = operation
    void operation.finally(() => {
      if (startPromiseRef.current === operation) startPromiseRef.current = null
    })
    return operation
  }, [createClient, setState])

  const enableWakeWord = useCallback(async () => {
    const started = await start()
    if (!started) return false
    setWakeEnabled(true)
    try {
      localStorage.setItem(WAKE_ENABLED_KEY, 'true')
    } catch {
      setWakeError('Wake word is enabled for this app run but could not be saved.')
    }
    return true
  }, [start])

  const disableWakeWord = useCallback(async () => {
    setWakeEnabled(false)
    try {
      localStorage.setItem(WAKE_ENABLED_KEY, 'false')
    } catch {
      setWakeError('Wake-word preference could not be saved.')
    }
    await clientRef.current?.stop()
    clientRef.current = null
    cancelCommandRecording()
    finishSpeaking()
    setState('disabled')
  }, [cancelCommandRecording, finishSpeaking, setState])

  const setMicrophoneMute = useCallback(async (muted: boolean) => {
    if (muted) {
      setMicrophoneMuted(true)
      try {
        localStorage.setItem(MICROPHONE_MUTED_KEY, 'true')
      } catch {
        setWakeError('Microphone mute could not be saved.')
      }
      await clientRef.current?.stop()
      clientRef.current = null
      cancelCommandRecording()
      finishSpeaking()
      setState('muted')
      return
    }
    if (wakeEnabled) {
      const started = await start()
      if (!started) return
    }
    setMicrophoneMuted(false)
    try {
      localStorage.setItem(MICROPHONE_MUTED_KEY, 'false')
    } catch {
      setWakeError('Microphone preference could not be saved.')
    }
    if (wakeEnabled) setState('listening')
    else setState('disabled')
  }, [cancelCommandRecording, finishSpeaking, setState, start, wakeEnabled])

  const setWakeSensitivity = useCallback((sensitivity: number) => {
    setWakeSensitivityState(sensitivity)
    try {
      localStorage.setItem(SENSITIVITY_KEY, String(sensitivity))
    } catch {
      setWakeError('Wake-word sensitivity could not be saved.')
    }
    if (wakeEnabled && !microphoneMuted) clientRef.current?.setThreshold(sensitivity)
  }, [microphoneMuted, wakeEnabled])

  const downloadWakeModel = useCallback(async () => {
    await voiceService.downloadWakeModel()
    setWakeModelStatus(await voiceService.wakeStatus())
  }, [])

  const interruptResponse = useCallback(() => {
    if (phaseRef.current === 'speaking') finishSpeaking()
  }, [finishSpeaking])

  const getWakeStream = useCallback(() => clientRef.current?.mediaStream ?? null, [])
  const pauseWakeWord = useCallback(() => clientRef.current?.setPaused(true), [])
  const resumeWakeWord = useCallback(() => {
    if (wakeEnabled && !microphoneMuted) clientRef.current?.setPaused(false)
  }, [microphoneMuted, wakeEnabled])
  const reconnectWakeWord = useCallback(() => clientRef.current?.reconnect(), [])

  useEffect(() => {
    void voiceService.wakeStatus()
      .then(setWakeModelStatus)
      .catch(() => setWakeModelStatus(null))
  }, [])

  useEffect(() => {
    mountedRef.current = true
    const stopCapture = () => {
      cancelCommandRecording()
      void clientRef.current?.stop()
      clientRef.current = null
      const audio = audioRef.current
      audioRef.current = null
      if (audio) {
        audio.onended = null
        audio.onerror = null
        audio.pause()
        if (audio.src.startsWith('blob:')) URL.revokeObjectURL(audio.src)
      }
    }
    window.addEventListener('pagehide', stopCapture)
    return () => {
      window.removeEventListener('pagehide', stopCapture)
      mountedRef.current = false
      queueMicrotask(() => {
        if (mountedRef.current) return
        stopCapture()
      })
    }
  }, [cancelCommandRecording])

  useEffect(() => {
    if (autoStartAttemptedRef.current) return
    autoStartAttemptedRef.current = true
    const enabled = readBoolean(WAKE_ENABLED_KEY, false)
    const muted = readBoolean(MICROPHONE_MUTED_KEY, false)
    if (!enabled || muted) return
    void (async () => {
      try {
        const permission = await navigator.permissions?.query({ name: 'microphone' as PermissionName })
        if (!permission || permission.state !== 'granted') {
          setState('permission_required')
          return
        }
        const started = await start()
        if (started) setWakeEnabled(true)
      } catch {
        setState('permission_required')
      }
    })()
  }, [setState, start])

  return {
    wakeEnabled,
    microphoneMuted,
    wakeSensitivity,
    wakeState,
    wakeError,
    wakeModelStatus,
    enableWakeWord,
    disableWakeWord,
    setMicrophoneMute,
    setWakeSensitivity,
    downloadWakeModel,
    interruptResponse,
    getWakeStream,
    pauseWakeWord,
    resumeWakeWord,
    reconnectWakeWord,
  }
}
