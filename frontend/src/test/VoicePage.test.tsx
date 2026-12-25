import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../context/AppContext'
import VoicePage from '../pages/VoicePage'
import { backendInfo, voiceStatus } from './fixtures'

describe('voice recording permissions', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      const payload = url.endsWith('/api/voice/status') ? voiceStatus : backendInfo
      return new Response(JSON.stringify(payload), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
      })
    }))
    Object.defineProperty(globalThis, 'MediaRecorder', {
      configurable: true,
      value: class TestMediaRecorder {
        static isTypeSupported() { return false }
      },
    })
  })

  it('requests microphone access only after the user starts recording and explains denial', async () => {
    const user = userEvent.setup()
    const getUserMedia = vi.fn().mockRejectedValue(new DOMException('Denied', 'NotAllowedError'))
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia },
    })
    render(<AppProvider><VoicePage /></AppProvider>)
    expect(getUserMedia).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: 'Start microphone recording' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Microphone permission was denied')
    expect(getUserMedia).toHaveBeenCalledTimes(1)
  })
})
