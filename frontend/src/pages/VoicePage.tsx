import { useEffect, useRef, useState } from 'react'
import { AudioLines, CircleAlert, Headphones, Mic, MicOff, Upload, Volume2 } from 'lucide-react'
import { Button, ErrorBanner, PageHeading, Panel, StatusBadge } from '../components/ui'
import { useAppContext } from '../context/useAppContext'
import { ApiError } from '../services/api'
import { voiceService } from '../services/voice'
import type { VoiceCommandResponse, VoiceTranscription } from '../types/api'

const VOICE_SESSION_KEY = 'jarvis.voiceSession'

export default function VoicePage() {
  const {
    voiceStatus,
    autoPlayVoice,
    wakeEnabled,
    microphoneMuted,
    getWakeStream,
    pauseWakeWord,
    resumeWakeWord,
  } = useAppContext()
  const [recording, setRecording] = useState(false)
  const [seconds, setSeconds] = useState(0)
  const [busy, setBusy] = useState(false)
  const [file, setFile] = useState<File | null>(null)
  const [transcription, setTranscription] = useState<VoiceTranscription | null>(null)
  const [command, setCommand] = useState<VoiceCommandResponse | null>(null)
  const [audioUrl, setAudioUrl] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [includeAudio, setIncludeAudio] = useState(true)
  const [sessionId, setSessionId] = useState<string | null>(() => {
    try {
      return localStorage.getItem(VOICE_SESSION_KEY)
    } catch {
      return null
    }
  })
  const recorderRef = useRef<MediaRecorder | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const chunksRef = useRef<BlobPart[]>([])
  const audioRef = useRef<HTMLAudioElement>(null)
  const sharedStreamRef = useRef<MediaStream | null>(null)
  const resumeWakeRef = useRef(resumeWakeWord)

  useEffect(() => {
    resumeWakeRef.current = resumeWakeWord
  }, [resumeWakeWord])

  useEffect(() => {
    if (!recording) return
    const timer = window.setInterval(() => setSeconds((value) => value + 1), 1000)
    return () => window.clearInterval(timer)
  }, [recording])

  useEffect(() => {
    return () => {
      const recorder = recorderRef.current
      if (recorder?.state === 'recording') recorder.stop()
      if (sharedStreamRef.current) {
        if (recorder?.state !== 'recording') resumeWakeRef.current()
        sharedStreamRef.current = null
      } else {
        recorder?.stream.getTracks().forEach((track) => track.stop())
      }
    }
  }, [])

  useEffect(() => {
    return () => {
      if (audioUrl) URL.revokeObjectURL(audioUrl)
    }
  }, [audioUrl])

  useEffect(() => {
    if (audioUrl && autoPlayVoice) {
      void audioRef.current?.play().catch(() => setNotice('Audio is ready. Press play to listen.'))
    }
  }, [audioUrl, autoPlayVoice])

  const rememberSession = (id: string) => {
    setSessionId(id)
    try {
      localStorage.setItem(VOICE_SESSION_KEY, id)
    } catch {
      setNotice('The voice session will continue until the app is closed.')
    }
  }

  const setAssistantAudio = (response: VoiceCommandResponse) => {
    if (!response.audio_base64 || !response.audio_content_type) {
      setAudioUrl(null)
      return
    }
    const binary = atob(response.audio_base64)
    const bytes = new Uint8Array(binary.length)
    for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index)
    const nextUrl = URL.createObjectURL(new Blob([bytes], { type: response.audio_content_type }))
    setAudioUrl((previous) => {
      if (previous) URL.revokeObjectURL(previous)
      return nextUrl
    })
  }

  const runTranscription = async (input: File) => {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      setTranscription(await voiceService.transcribe(input))
      setCommand(null)
      setAudioUrl(null)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Audio could not be transcribed.')
    } finally {
      setBusy(false)
    }
  }

  const runCommand = async (input: File) => {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const response = await voiceService.command(input, sessionId, includeAudio)
      setCommand(response)
      setTranscription(response.transcription)
      rememberSession(response.session_id)
      setAssistantAudio(response)
      if (response.tts_status === 'unavailable' && response.tts_message) setNotice(response.tts_message)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Voice command could not be processed.')
      if (reason instanceof ApiError && reason.sessionId) rememberSession(reason.sessionId)
    } finally {
      setBusy(false)
    }
  }

  const startRecording = async () => {
    setError(null)
    setNotice(null)
    setSeconds(0)
    if (microphoneMuted) {
      setError('The global microphone mute is enabled. Unmute it in Settings before recording.')
      return
    }
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      setError('Microphone recording is not supported in this environment. Try an audio upload.')
      return
    }
    try {
      let sharedStream: MediaStream | null = null
      if (wakeEnabled) {
        pauseWakeWord()
        sharedStream = getWakeStream()
        if (!sharedStream) {
          resumeWakeWord()
          throw new Error('Wake-word microphone is not available. Check its status in Settings.')
        }
      }
      const stream = sharedStream ?? await navigator.mediaDevices.getUserMedia({ audio: true })
      sharedStreamRef.current = sharedStream
      streamRef.current = stream
      const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
        ? 'audio/webm;codecs=opus'
        : 'audio/webm'
      const recorder = new MediaRecorder(stream, { mimeType })
      chunksRef.current = []
      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) chunksRef.current.push(event.data)
      }
      recorder.onstop = () => {
        if (!sharedStream) stream.getTracks().forEach((track) => track.stop())
        streamRef.current = null
        const recordingFile = new File(
          [new Blob(chunksRef.current, { type: recorder.mimeType || 'audio/webm' })],
          'jarvis-recording.webm',
          { type: recorder.mimeType || 'audio/webm' },
        )
        setFile(recordingFile)
        setRecording(false)
        void runCommand(recordingFile).finally(() => {
          if (sharedStream) {
            sharedStreamRef.current = null
            resumeWakeWord()
          }
        })
      }
      recorderRef.current = recorder
      recorder.start()
      setRecording(true)
    } catch (reason) {
      if (sharedStreamRef.current) {
        sharedStreamRef.current = null
        resumeWakeWord()
      }
      const denied = reason instanceof DOMException && reason.name === 'NotAllowedError'
      setError(denied
        ? 'Microphone permission was denied. Allow microphone access in Windows privacy settings or upload an audio file.'
        : 'Could not start microphone recording. Check that a microphone is connected and available.')
    }
  }

  const stopRecording = () => {
    if (recorderRef.current?.state === 'recording') recorderRef.current.stop()
    setRecording(false)
  }

  const onFileSelected = (input: File | undefined) => {
    if (!input) return
    setFile(input)
    setTranscription(null)
    setCommand(null)
    setAudioUrl(null)
    setError(null)
  }

  return (
    <div className="page-content">
      <PageHeading eyebrow="LOCAL SPEECH · NO CLOUD TRANSCRIPTION" title="Talk naturally." description="Record or upload a voice command. Always-on wake-word listening is optional and controlled from Settings." />
      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {notice && <div className="notice-banner"><CircleAlert size={16} />{notice}<button className="icon-button" onClick={() => setNotice(null)} aria-label="Dismiss message">×</button></div>}

      <div className="voice-layout">
        <Panel className="voice-console">
          <div className="voice-engine-row">
            <div className="voice-engine-title"><span className="engine-icon"><AudioLines size={18} /></span><span><strong>Voice console</strong><small>Speak to JARVIS</small></span></div>
            <StatusBadge state={voiceStatus?.stt.available ? 'online' : voiceStatus ? 'warning' : 'unknown'} label={voiceStatus?.stt.available ? 'STT available' : voiceStatus ? 'STT unavailable' : 'Checking'} />
          </div>
          <div className={`voice-orb-wrap ${recording ? 'is-recording' : ''}`}>
            <div className="voice-wave voice-wave-left"><span /><span /><span /><span /><span /></div>
            <button
              className={`voice-orb ${recording ? 'voice-orb-recording' : ''}`}
              onClick={() => recording ? stopRecording() : void startRecording()}
              disabled={busy}
              aria-label={recording ? 'Stop recording' : 'Start microphone recording'}
            >
              <span className="voice-orb-ring" />
              {recording ? <MicOff size={28} /> : <Mic size={28} />}
            </button>
            <div className="voice-wave voice-wave-right"><span /><span /><span /><span /><span /></div>
          </div>
          <div className="voice-instruction">
            <strong>{recording ? 'Listening…' : busy ? 'Processing your voice…' : 'Ready when you are'}</strong>
            <span>{recording ? `Recording · ${formatElapsed(seconds)} · press the button to stop` : 'Press the microphone to begin a private session'}</span>
          </div>
          <div className="voice-options">
            <label className="toggle-row"><input type="checkbox" checked={includeAudio} onChange={(event) => setIncludeAudio(event.target.checked)} /><span className="toggle-track" /><span>Speak the response</span></label>
            <span className="voice-session-label">{sessionId ? `Session ${sessionId.slice(0, 8)}` : 'New voice session'}</span>
          </div>
          {busy && <div className="processing-line"><span className="spinner" />Local speech recognition can take a moment on CPU.</div>}
          <div className="upload-zone">
            <Upload size={19} />
            <strong>Or upload a recording</strong>
            <span>WAV · MP3 · FLAC · M4A · OGG · WebM</span>
            <label className="button button-secondary file-picker">Choose audio file<input type="file" accept="audio/*,.wav,.mp3,.flac,.m4a,.ogg,.webm" onChange={(event) => onFileSelected(event.target.files?.[0])} /></label>
            {file && <div className="selected-file">{file.name}<span>{(file.size / 1024 / 1024).toFixed(1)} MB</span></div>}
            {file && <div className="file-actions"><Button disabled={busy} onClick={() => void runTranscription(file)}>Transcribe only</Button><Button variant="primary" disabled={busy} onClick={() => void runCommand(file)}>Send to JARVIS</Button></div>}
          </div>
        </Panel>

        <div className="voice-side">
          <Panel className="voice-result-panel">
            <div className="panel-heading"><div><span className="eyebrow">TRANSCRIPTION</span><h3>What I heard</h3></div><Mic size={17} className="muted-icon" /></div>
            {transcription ? (
              <div className="transcript-result">
                <p>{transcription.text}</p>
                <div className="transcript-meta"><span>{transcription.language_name}</span>{transcription.confidence !== null && <span>{Math.round(transcription.confidence * 100)}% confidence</span>}</div>
              </div>
            ) : <div className="quiet-state"><Headphones size={20} /><span>Your transcription will appear here.</span></div>}
          </Panel>

          <Panel className="voice-result-panel assistant-audio-panel">
            <div className="panel-heading"><div><span className="eyebrow">ASSISTANT</span><h3>JARVIS response</h3></div><Volume2 size={17} className="muted-icon" /></div>
            {command ? <div className="assistant-voice-response">
              <p>{command.response}</p>
              {audioUrl && <div className="audio-player"><audio ref={audioRef} src={audioUrl} controls onPlay={pauseWakeWord} onPause={resumeWakeWord} onEnded={resumeWakeWord} /><span>{command.tts_language?.toUpperCase()} · WAV</span></div>}
              {!audioUrl && command.tts_status === 'unavailable' && <div className="inline-warning"><CircleAlert size={14} />{command.tts_message ?? 'Speech output is unavailable.'}</div>}
              <small>Session {command.session_id.slice(0, 8)}</small>
            </div> : <div className="quiet-state"><AudioLines size={20} /><span>Run a voice command to see the response.</span></div>}
          </Panel>

          <Panel className="voice-language-panel">
            <span className="eyebrow">LOCAL ENGINES</span>
            <div className="engine-line"><span>Speech recognition</span><strong>{voiceStatus?.stt.model ?? 'Unknown model'} · {voiceStatus?.stt.active_device ?? voiceStatus?.stt.requested_device ?? 'status unavailable'}</strong></div>
            <div className="engine-line"><span>Speech synthesis</span><strong>{voiceStatus?.tts.provider ?? 'Status unavailable'}</strong></div>
            <div className="language-tags">{Object.values(voiceStatus?.supported_languages ?? {}).map((language) => <span key={language}>{language}</span>)}</div>
          </Panel>
        </div>
      </div>
    </div>
  )
}

function formatElapsed(seconds: number): string {
  return `${Math.floor(seconds / 60).toString().padStart(2, '0')}:${(seconds % 60).toString().padStart(2, '0')}`
}
