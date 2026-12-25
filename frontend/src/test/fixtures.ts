import type { BackendInfo, VoiceStatus } from '../types/api'

export const backendInfo: BackendInfo = { assistant: 'JARVIS', status: 'online' }

export const voiceStatus: VoiceStatus = {
  max_audio_seconds: 300,
  max_upload_mb: 20,
  supported_languages: { en: 'English', ta: 'Tamil', hi: 'Hindi', ur: 'Urdu' },
  stt: {
    provider: 'faster-whisper',
    available: true,
    engine_installed: true,
    model: 'small',
    model_loaded: false,
    requested_device: 'auto',
    active_device: null,
    compute_type: 'auto',
    supported_languages: ['en', 'ta', 'hi', 'ur'],
  },
  tts: {
    provider: 'piper',
    available: true,
    engine_installed: true,
    languages: {
      en: { voice: 'en_US-joe-medium', configured: true, available: true, loaded: false },
      ta: { voice: 'ta_IN-google-medium', configured: true, available: true, loaded: false },
      hi: { voice: 'hi_IN-rohan-medium', configured: true, available: true, loaded: false },
      ur: { voice: 'ur_PK-fasih-medium', configured: true, available: true, loaded: false },
    },
    supported_languages: ['en', 'ta', 'hi', 'ur'],
  },
}
