import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { WakeWordClient } from '../services/wakeWord'

class FakeTrack extends EventTarget {
  readyState: MediaStreamTrackState = 'live'
  stopped = false

  stop() {
    this.stopped = true
    this.readyState = 'ended'
    this.dispatchEvent(new Event('ended'))
  }
}

class FakeAudioContext {
  state = 'running'
  audioWorklet = { addModule: vi.fn().mockResolvedValue(undefined) }
  createMediaStreamSource() {
    return { connect: vi.fn(), disconnect: vi.fn() }
  }
  close() {
    this.state = 'closed'
    return Promise.resolve()
  }
}

class FakeAudioWorkletNode {
  static current: FakeAudioWorkletNode
  port: { onmessage: ((event: MessageEvent<ArrayBuffer>) => void) | null }
  connect = vi.fn()
  disconnect = vi.fn()

  constructor() {
    this.port = { onmessage: null }
    FakeAudioWorkletNode.current = this
  }
}

class FakeWebSocket {
  static readonly OPEN = 1
  static instances: FakeWebSocket[] = []
  readyState = 0
  binaryType = 'blob'
  sent: ArrayBuffer[] = []
  onopen: ((event: Event) => void) | null = null
  onmessage: ((event: MessageEvent<string>) => void) | null = null
  onerror: ((event: Event) => void) | null = null
  onclose: ((event: CloseEvent) => void) | null = null
  readonly url: string | URL

  constructor(url: string | URL) {
    this.url = url
    FakeWebSocket.instances.push(this)
    queueMicrotask(() => {
      this.readyState = FakeWebSocket.OPEN
      this.onopen?.(new Event('open'))
    })
  }

  send(data: ArrayBuffer) {
    this.sent.push(data)
  }

  close() {
    this.readyState = 3
    queueMicrotask(() => this.onclose?.(new CloseEvent('close')))
  }
}

describe('wake-word microphone client', () => {
  let track: FakeTrack
  let getUserMedia: ReturnType<typeof vi.fn>
  let onWake: (score: number) => void
  let onStatus: (status: 'listening' | 'disconnected' | 'error', message?: string) => void
  let onLevel: (level: number) => void

  beforeEach(() => {
    FakeWebSocket.instances = []
    track = new FakeTrack()
    const stream = {
      getAudioTracks: () => [track],
      getTracks: () => [track],
    } as unknown as MediaStream
    getUserMedia = vi.fn().mockResolvedValue(stream)
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: {
        getUserMedia,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      },
    })
    vi.stubGlobal('AudioContext', FakeAudioContext)
    vi.stubGlobal('AudioWorkletNode', FakeAudioWorkletNode)
    vi.stubGlobal('WebSocket', FakeWebSocket)
    onWake = vi.fn()
    onStatus = vi.fn()
    onLevel = vi.fn()
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('does not request the microphone before start and uses one stream', async () => {
    const client = new WakeWordClient(0.5, { onWake, onStatus, onLevel })

    expect(getUserMedia).not.toHaveBeenCalled()
    await client.start()
    await client.start()

    expect(getUserMedia).toHaveBeenCalledTimes(1)
    expect(onStatus).toHaveBeenCalledWith('listening')
    await client.stop()
    expect(track.stopped).toBe(true)
  })

  it('sends one 80 ms PCM frame and handles a detector activation', async () => {
    const client = new WakeWordClient(0.5, { onWake, onStatus, onLevel })
    await client.start()
    const socket = FakeWebSocket.instances[0]
    const samples = new Float32Array(1_280).fill(0.25)
    FakeAudioWorkletNode.current.port.onmessage?.(
      new MessageEvent('message', { data: samples.buffer }),
    )

    expect(socket.sent).toHaveLength(1)
    expect(socket.sent[0].byteLength).toBe(2_560)
    expect(onLevel).toHaveBeenCalled()

    socket.onmessage?.(
      new MessageEvent('message', {
        data: JSON.stringify({ type: 'wake_detected', score: 0.81 }),
      }),
    )
    expect(onWake).toHaveBeenCalledWith(0.81)
    FakeAudioWorkletNode.current.port.onmessage?.(
      new MessageEvent('message', { data: samples.buffer }),
    )
    expect(socket.sent).toHaveLength(1)
    await client.stop()
  })

  it('updates sensitivity without opening a second microphone stream', async () => {
    const client = new WakeWordClient(0.5, { onWake, onStatus, onLevel })
    await client.start()

    client.setThreshold(0.7)

    expect(getUserMedia).toHaveBeenCalledTimes(1)
    expect(FakeWebSocket.instances).toHaveLength(2)
    expect(String(FakeWebSocket.instances[1].url)).toContain('threshold=0.7')
    await client.stop()
  })

  it('does not treat a non-detection service event as an activation', async () => {
    const client = new WakeWordClient(0.5, { onWake, onStatus, onLevel })
    await client.start()
    FakeWebSocket.instances[0].onmessage?.(
      new MessageEvent('message', {
        data: JSON.stringify({ type: 'error', message: 'Model is unavailable.' }),
      }),
    )

    expect(onWake).not.toHaveBeenCalled()
    expect(onStatus).toHaveBeenCalledWith('error', 'Model is unavailable.')
    await client.stop()
  })

  it('surfaces microphone permission denial and opens no detector socket', async () => {
    getUserMedia.mockRejectedValue(new DOMException('Denied', 'NotAllowedError'))
    const client = new WakeWordClient(0.5, { onWake, onStatus, onLevel })

    await expect(client.start()).rejects.toThrow('Microphone permission was denied')

    expect(FakeWebSocket.instances).toHaveLength(0)
    expect(onStatus).toHaveBeenCalledWith(
      'error',
      'Microphone permission was denied. Allow microphone access in Windows privacy settings.',
    )
  })
})
