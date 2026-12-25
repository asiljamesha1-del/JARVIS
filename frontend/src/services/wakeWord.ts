import { getApiBaseUrl } from './api'

export type WakeWordClientStatus = 'listening' | 'disconnected' | 'error'

interface WakeWordClientOptions {
  onWake: (score: number) => void
  onStatus: (status: WakeWordClientStatus, message?: string) => void
  onLevel: (level: number) => void
}

interface WakeWordServerEvent {
  type: 'listening' | 'wake_detected' | 'error'
  score?: number
  message?: string
}

function parseWakeWordEvent(data: string): WakeWordServerEvent | null {
  let value: unknown
  try {
    value = JSON.parse(data) as unknown
  } catch {
    return null
  }
  if (typeof value !== 'object' || value === null || !('type' in value)) return null
  const record = value as Record<string, unknown>
  if (record.type === 'listening') return { type: 'listening' }
  if (record.type === 'wake_detected' && typeof record.score === 'number' && Number.isFinite(record.score)) {
    return { type: 'wake_detected', score: record.score }
  }
  if (record.type === 'error' && typeof record.message === 'string') {
    return { type: 'error', message: record.message }
  }
  return null
}

export class WakeWordClient {
  private threshold: number
  private readonly options: WakeWordClientOptions
  private stream: MediaStream | null = null
  private context: AudioContext | null = null
  private processor: AudioWorkletNode | null = null
  private source: MediaStreamAudioSourceNode | null = null
  private socket: WebSocket | null = null
  private retryTimer: number | null = null
  private retryCount = 0
  private paused = false
  private stopped = true
  private deviceChangeHandler: (() => void) | null = null
  private trackEndedHandler: (() => void) | null = null

  constructor(
    threshold: number,
    options: WakeWordClientOptions,
  ) {
    this.threshold = threshold
    this.options = options
  }

  get mediaStream(): MediaStream | null {
    return this.stream
  }

  async start(): Promise<void> {
    if (!this.stopped && this.stream) {
      this.paused = false
      this.connect()
      return
    }
    this.stopped = false
    await this.openMicrophone()
  }

  async stop(): Promise<void> {
    this.stopped = true
    this.paused = true
    this.clearRetry()
    this.socket?.close()
    this.socket = null
    if (this.deviceChangeHandler) {
      navigator.mediaDevices?.removeEventListener('devicechange', this.deviceChangeHandler)
      this.deviceChangeHandler = null
    }
    await this.releaseMicrophone()
  }

  setPaused(paused: boolean): void {
    if (this.paused === paused || this.stopped) return
    this.paused = paused
    if (paused) {
      this.socket?.close()
      this.socket = null
    } else {
      this.connect()
    }
  }

  setThreshold(threshold: number): void {
    if (this.threshold === threshold) return
    this.threshold = threshold
    if (!this.stopped && !this.paused) {
      this.socket?.close()
      this.socket = null
      this.clearRetry()
      this.connect()
    }
  }

  reconnect(): void {
    if (this.stopped || this.paused) return
    this.socket?.close()
    this.socket = null
    this.clearRetry()
    this.connect()
  }

  private async openMicrophone(): Promise<void> {
    if (!navigator.mediaDevices?.getUserMedia || typeof AudioWorkletNode === 'undefined') {
      const message = 'This environment does not support background microphone capture.'
      this.options.onStatus('error', message)
      throw new Error(message)
    }
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          sampleRate: 16_000,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      })
      const context = new AudioContext({ sampleRate: 16_000 })
      this.context = context
      await context.audioWorklet.addModule(new URL('/wake-capture-processor.js', window.location.href))
      const source = context.createMediaStreamSource(this.stream)
      const processor = new AudioWorkletNode(context, 'jarvis-wake-capture')
      this.source = source
      this.processor = processor
      processor.port.onmessage = (event: MessageEvent<ArrayBuffer>) => this.onAudioFrame(event.data)
      source.connect(processor)
      processor.connect(context.destination)
      this.trackEndedHandler = () => this.handleDisconnect()
      this.stream.getAudioTracks().forEach((track) => track.addEventListener('ended', this.trackEndedHandler!, { once: true }))
      this.deviceChangeHandler = () => {
        if (this.stream?.getAudioTracks().every((track) => track.readyState === 'ended')) this.handleDisconnect()
      }
      navigator.mediaDevices.addEventListener('devicechange', this.deviceChangeHandler)
      this.retryCount = 0
      if (!this.paused) this.connect()
    } catch (error) {
      await this.releaseMicrophone()
      const message = error instanceof DOMException && error.name === 'NotAllowedError'
        ? 'Microphone permission was denied. Allow microphone access in Windows privacy settings.'
        : 'Could not start the microphone. Check its connection and permission.'
      this.options.onStatus('error', message)
      throw new Error(message, { cause: error })
    }
  }

  private onAudioFrame(buffer: ArrayBuffer): void {
    const floatSamples = new Float32Array(buffer)
    let sum = 0
    for (const sample of floatSamples) sum += sample * sample
    this.options.onLevel(Math.sqrt(sum / floatSamples.length))
    if (this.paused || this.socket?.readyState !== WebSocket.OPEN) return
    const pcm = new Int16Array(floatSamples.length)
    for (let index = 0; index < floatSamples.length; index += 1) {
      const sample = Math.max(-1, Math.min(1, floatSamples[index]))
      pcm[index] = sample < 0 ? sample * 0x8000 : sample * 0x7fff
    }
    this.socket.send(pcm.buffer)
  }

  private connect(): void {
    if (this.stopped || this.paused || this.socket) return
    const api = new URL(getApiBaseUrl())
    api.protocol = api.protocol === 'https:' ? 'wss:' : 'ws:'
    api.pathname = `${api.pathname.replace(/\/+$/, '')}/api/voice/wake/listen`
    api.search = new URLSearchParams({ threshold: String(this.threshold) }).toString()
    const socket = new WebSocket(api)
    socket.binaryType = 'arraybuffer'
    this.socket = socket
    socket.onopen = () => {
      this.retryCount = 0
      this.options.onStatus('listening')
    }
    socket.onmessage = (event: MessageEvent<string>) => {
      const message = parseWakeWordEvent(event.data)
      if (!message) {
        this.options.onStatus('error', 'Wake-word service sent an invalid response.')
        void this.stop()
        return
      }
      if (message.type === 'wake_detected') {
        this.paused = true
        this.options.onWake(message.score ?? 0)
      } else if (message.type === 'error') {
        this.paused = true
        this.options.onStatus('error', message.message)
        void this.stop()
      }
    }
    socket.onerror = () => {
      this.options.onStatus('disconnected', 'Wake-word service connection failed.')
    }
    socket.onclose = () => {
      if (this.socket === socket) this.socket = null
      if (!this.stopped && !this.paused) this.scheduleReconnect()
    }
  }

  private handleDisconnect(): void {
    if (this.stopped) return
    this.options.onStatus('disconnected', 'Microphone disconnected. Waiting to reconnect…')
    this.socket?.close()
    this.socket = null
    this.retryCount = 0
    this.scheduleReconnect()
  }

  private scheduleReconnect(): void {
    if (this.stopped || this.paused || this.retryTimer !== null) return
    const delay = Math.min(1_000 * 2 ** this.retryCount, 8_000)
    this.retryCount += 1
    this.retryTimer = window.setTimeout(() => {
      this.retryTimer = null
      if (!this.stream || this.stream.getAudioTracks().every((track) => track.readyState === 'ended')) {
        void this.reopenMicrophone()
      } else {
        this.connect()
      }
    }, delay)
  }

  private async reopenMicrophone(): Promise<void> {
    await this.releaseMicrophone()
    try {
      await this.openMicrophone()
    } catch (error) {
      if (
        error instanceof Error &&
        error.cause instanceof DOMException &&
        error.cause.name === 'NotAllowedError'
      ) return
      this.scheduleReconnect()
    }
  }

  private async releaseMicrophone(): Promise<void> {
    if (this.deviceChangeHandler) {
      navigator.mediaDevices?.removeEventListener('devicechange', this.deviceChangeHandler)
      this.deviceChangeHandler = null
    }
    this.processor?.disconnect()
    this.source?.disconnect()
    this.processor = null
    this.source = null
    if (this.context && this.context.state !== 'closed') await this.context.close()
    this.context = null
    this.stream?.getTracks().forEach((track) => {
      if (this.trackEndedHandler) track.removeEventListener('ended', this.trackEndedHandler)
      track.stop()
    })
    this.stream = null
  }

  private clearRetry(): void {
    if (this.retryTimer !== null) window.clearTimeout(this.retryTimer)
    this.retryTimer = null
  }
}
