import { createHash, randomUUID } from 'node:crypto'
import { createRequire } from 'node:module'
import { describe, expect, it, vi } from 'vitest'

const require = createRequire(import.meta.url)
const { spawn } = require('node:child_process')
const { PassThrough, Writable } = require('node:stream')
const { EventEmitter } = require('node:events')
const fs = require('node:fs')
const net = require('node:net')
const os = require('node:os')
const path = require('node:path')
const { BackendManager } = require('./backendManager.cjs')
const {
  handleWorkspaceAuthorization,
  isTrustedWorkspaceSender,
  parseWorkspaceAuthorizationRequest,
} = require('./workspaceIpc.cjs')

const projectRoot = path.resolve(__dirname, '..', '..')

function createSender(url) {
  const mainFrame = { url }
  const sender = { mainFrame }
  return {
    mainWebContents: sender,
    event: { sender, senderFrame: mainFrame },
  }
}

function createMultipartAudio(content, filename) {
  const boundary = `----jarvis-test-${randomUUID()}`
  const prefix = Buffer.from(
    `--${boundary}\r\n` +
      `Content-Disposition: form-data; name="file"; filename="${filename}"\r\n` +
      'Content-Type: audio/wav\r\n\r\n',
  )
  const suffix = Buffer.from(`\r\n--${boundary}--\r\n`)
  return {
    body: Buffer.concat([prefix, content, suffix]),
    contentType: `multipart/form-data; boundary=${boundary}`,
  }
}

class FakeBackendChild extends EventEmitter {
  constructor(port) {
    super()
    this.exitCode = null
    this.signalCode = null
    this.buffer = ''
    this.stdout = new PassThrough()
    this.stderr = new PassThrough()
    this.stdin = new Writable({
      write: (chunk, _encoding, callback) => {
        this.buffer += chunk.toString('utf8')
        let newline
        while ((newline = this.buffer.indexOf('\n')) >= 0) {
          const frame = JSON.parse(this.buffer.slice(0, newline))
          this.buffer = this.buffer.slice(newline + 1)
          if (frame.type === 'bootstrap') {
            this.stdout.write(`${JSON.stringify({
              type: 'ready',
              protocol: 1,
              nonce: frame.nonce,
              port,
            })}\n`)
          } else if (frame.type === 'grant') {
            this.stdout.write(`${JSON.stringify({
              type: 'grant_ack',
              id: frame.id,
            })}\n`)
          } else if (frame.type === 'revoke') {
            this.stdout.write(`${JSON.stringify({
              type: 'revoke_ack',
              id: frame.id,
            })}\n`)
          } else if (frame.type === 'shutdown') {
            this.stdout.write(`${JSON.stringify({
              type: 'shutdown_ack',
              id: frame.id,
            })}\n`)
            this._exit(0)
          }
        }
        callback()
      },
      final: (callback) => {
        if (this.exitCode === null) this._exit(0)
        callback()
      },
    })
  }

  kill() {
    this._exit(1)
    return true
  }

  _exit(code) {
    if (this.exitCode !== null) return
    this.exitCode = code
    setImmediate(() => this.emit('exit', code, null))
  }
}

describe('workspace Electron IPC validation', () => {
  it('accepts only the current trusted main frame and exact request shape', async () => {
    const trusted = createSender('http://127.0.0.1:5173/')
    expect(
      isTrustedWorkspaceSender(trusted.event, trusted.mainWebContents, true),
    ).toBe(true)

    const untrusted = createSender('https://attacker.example/')
    expect(
      isTrustedWorkspaceSender(untrusted.event, untrusted.mainWebContents, true),
    ).toBe(false)
    expect(
      isTrustedWorkspaceSender(
        { ...trusted.event, senderFrame: { url: trusted.event.senderFrame.url } },
        trusted.mainWebContents,
        true,
      ),
    ).toBe(false)
    expect(() => parseWorkspaceAuthorizationRequest({
      workspaceId: randomUUID(),
      operation: 'workspace:read',
      token: 'renderer-supplied-secret',
    })).toThrow()
    expect(() => parseWorkspaceAuthorizationRequest({
      workspaceId: randomUUID(),
      operation: 'workspace:unknown',
    })).toThrow()
  })

  it('does not call the backend for an untrusted renderer', async () => {
    const trusted = createSender('http://127.0.0.1:5173/')
    const authorizeWorkspaceOperation = vi.fn()
    await expect(handleWorkspaceAuthorization({
      event: { ...trusted.event, senderFrame: { url: 'https://attacker.example/' } },
      mainWebContents: trusted.mainWebContents,
      isDevelopment: true,
      backendManager: { authorizeWorkspaceOperation },
    }, {
      workspaceId: randomUUID(),
      operation: 'workspace:read',
    })).rejects.toThrow('Untrusted')
    expect(authorizeWorkspaceOperation).not.toHaveBeenCalled()
  })

  it('recognizes the packaged custom origin without URL.origin assumptions', () => {
    const packaged = createSender('jarvis://app/index.html')
    expect(
      isTrustedWorkspaceSender(packaged.event, packaged.mainWebContents, false),
    ).toBe(true)
    const foreignHost = createSender('jarvis://other/index.html')
    expect(
      isTrustedWorkspaceSender(foreignHost.event, foreignHost.mainWebContents, false),
    ).toBe(false)
  })
})

describe('Electron-managed backend lifecycle', () => {
  it('fails closed when the packaged backend executable is absent', async () => {
    const manager = new BackendManager({
      projectRoot,
      resourcesPath: path.join(projectRoot, 'frontend', 'release', 'win-unpacked', 'resources'),
      isPackaged: true,
      spawnProcess: () => {
        throw new Error('Packaged backend must not spawn when absent.')
      },
    })
    expect(await manager.start()).toBe(false)
    expect(manager.state).toBe('unavailable')
    expect(manager.unavailableReason).toBe('packaged_backend_missing')
  })

  it('uses only Electron userData for packaged mutable backend paths', async () => {
    const temporaryDirectory = fs.mkdtempSync(
      path.join(os.tmpdir(), 'jarvis-packaged-user-data-'),
    )
    const resourcesPath = path.join(temporaryDirectory, 'resources')
    const backendDirectory = path.join(resourcesPath, 'backend')
    fs.mkdirSync(backendDirectory, { recursive: true })
    fs.writeFileSync(path.join(backendDirectory, 'jarvis-backend.exe'), '')
    let childEnvironment
    const manager = new BackendManager({
      resourcesPath,
      isPackaged: true,
      userDataPath: path.join(temporaryDirectory, 'user-data'),
      environment: {
        JARVIS_DATABASE_PATH: path.join(temporaryDirectory, 'dev.sqlite3'),
        JARVIS_STT_MODEL_CACHE_DIR: path.join(temporaryDirectory, 'dev-models'),
        JARVIS_TTS_VOICE_DIR: path.join(temporaryDirectory, 'dev-voices'),
        JARVIS_WAKE_WORD_MODEL_DIR: path.join(temporaryDirectory, 'dev-wake'),
        JARVIS_STT_LOCAL_FILES_ONLY: 'false',
      },
      port: 18341,
      spawnProcess: (_executable, _args, options) => {
        childEnvironment = options.env
        return new FakeBackendChild(18341)
      },
      request: async () => ({
        status: 200,
        json: async () => ({ assistant: 'JARVIS', status: 'online' }),
      }),
      startupTimeoutMs: 1000,
      shutdownTimeoutMs: 100,
    })

    try {
      expect(await manager.start()).toBe(true)
      expect(childEnvironment.JARVIS_DATABASE_PATH).toBe(
        path.join(temporaryDirectory, 'user-data', 'data', 'jarvis.sqlite3'),
      )
      expect(childEnvironment.JARVIS_STT_MODEL_CACHE_DIR).toBe(
        path.join(temporaryDirectory, 'user-data', 'models', 'whisper'),
      )
      expect(childEnvironment.JARVIS_TTS_VOICE_DIR).toBe(
        path.join(temporaryDirectory, 'user-data', 'voices', 'piper'),
      )
      expect(childEnvironment.JARVIS_WAKE_WORD_MODEL_DIR).toBe(
        path.join(
          temporaryDirectory,
          'user-data',
          'models',
          'openwakeword',
        ),
      )
      expect(childEnvironment.JARVIS_STT_LOCAL_FILES_ONLY).toBe('true')
      expect(childEnvironment.HF_HUB_OFFLINE).toBe('1')
      expect(fs.existsSync(path.join(
        temporaryDirectory,
        'user-data',
        'data',
        'jarvis.sqlite3',
      ))).toBe(false)
    } finally {
      await manager.stop()
      fs.rmSync(temporaryDirectory, { recursive: true, force: true })
    }
  })

  it('requires an absolute Electron userData path for a packaged backend', async () => {
    const temporaryDirectory = fs.mkdtempSync(
      path.join(os.tmpdir(), 'jarvis-packaged-user-data-required-'),
    )
    const backendDirectory = path.join(temporaryDirectory, 'backend')
    fs.mkdirSync(backendDirectory)
    fs.writeFileSync(path.join(backendDirectory, 'jarvis-backend.exe'), '')
    const manager = new BackendManager({
      resourcesPath: temporaryDirectory,
      isPackaged: true,
      userDataPath: 'relative-data',
      spawnProcess: () => {
        throw new Error('Backend must not spawn without an absolute userData path.')
      },
    })

    expect(await manager.start()).toBe(false)
    expect(manager.unavailableReason).toBe('packaged_user_data_unavailable')
    fs.rmSync(temporaryDirectory, { recursive: true, force: true })
  })

  it('rejects a child that does not pass the HTTP health check', async () => {
    const manager = new BackendManager({
      projectRoot,
      pythonExecutable: path.join(projectRoot, '.venv', 'Scripts', 'python.exe'),
      port: 18343,
      spawnProcess: (_executable, _args, _options) => new FakeBackendChild(18343),
      request: async () => ({ status: 503, json: async () => ({}) }),
      startupTimeoutMs: 1000,
      shutdownTimeoutMs: 100,
    })
    expect(await manager.start()).toBe(false)
    expect(manager.state).toBe('unavailable')
    expect(manager.unavailableReason).toBe('backend_health_check_failed')
  })

  it('restarts after a child crash and discards approvals from the old process', async () => {
    const workspaceId = randomUUID()
    const approvedWorkspaceIds = new Set([workspaceId])
    const children = []
    const manager = new BackendManager({
      projectRoot,
      pythonExecutable: path.join(projectRoot, '.venv', 'Scripts', 'python.exe'),
      isPackaged: false,
      port: 18342,
      approvedWorkspaceIds,
      spawnProcess: (_executable, _args, _options) => {
        const child = new FakeBackendChild(18342)
        children.push(child)
        return child
      },
      request: async (url) => (
        url.endsWith('/')
          ? { status: 200, json: async () => ({ assistant: 'JARVIS', status: 'online' }) }
          : { status: 204 }
      ),
      startupTimeoutMs: 1000,
      shutdownTimeoutMs: 100,
    })

    expect(await manager.start()).toBe(true)
    expect(await manager.authorizeWorkspaceOperation(
      workspaceId,
      'workspace:read',
    )).toEqual({ authorized: true })

    children[0].kill()
    await new Promise((resolve) => setImmediate(resolve))
    expect(manager.state).toBe('stopped')
    expect(approvedWorkspaceIds.size).toBe(0)

    approvedWorkspaceIds.add(workspaceId)
    expect(await manager.start()).toBe(true)
    expect(children).toHaveLength(2)
    expect(await manager.authorizeWorkspaceOperation(
      workspaceId,
      'workspace:read',
    )).toEqual({ authorized: true })
    await manager.stop()
    expect(manager.state).toBe('stopped')
    expect(manager.tokensInFlight.size).toBe(0)
  })

  it('starts a development FastAPI child and authenticates one one-use grant', async () => {
    const pythonExecutable = path.join(projectRoot, '.venv', 'Scripts', 'python.exe')
    if (!fs.existsSync(pythonExecutable)) {
      throw new Error('The repository development Python environment is unavailable.')
    }
    const temporaryDirectory = fs.mkdtempSync(
      path.join(os.tmpdir(), 'jarvis-desktop-bootstrap-'),
    )
    const databasePath = path.join(temporaryDirectory, 'bootstrap.sqlite3')
    const port = await new Promise((resolve, reject) => {
      const server = net.createServer()
      server.once('error', reject)
      server.listen(0, '127.0.0.1', () => {
        const address = server.address()
        server.close((error) => {
          if (error) reject(error)
          else resolve(address.port)
        }, 30000)
      })
    })
    const workspaceId = randomUUID()
    const approvedWorkspaceIds = new Set([workspaceId])
    let observedToken
    let childArguments
    let childEnvironment
    const manager = new BackendManager({
      projectRoot,
      pythonExecutable,
      environment: {
        ...process.env,
        JARVIS_DATABASE_PATH: databasePath,
        JARVIS_AUTO_REMINDERS_ENABLED: 'false',
        JARVIS_REMINDER_POLL_SECONDS: '3600',
      },
      port,
      approvedWorkspaceIds,
      spawnProcess: (executable, args, options) => {
        childArguments = [executable, ...args]
        childEnvironment = options.env
        return spawn(executable, args, options)
      },
      request: async (url, options) => {
        if (options.headers?.Authorization) {
          observedToken = options.headers.Authorization
        }
        return fetch(url, options)
      },
      startupTimeoutMs: 30000,
    })

    try {
      expect(await manager.start()).toBe(true)
      expect(await manager.authorizeWorkspaceOperation(
        workspaceId,
        'workspace:read',
      )).toEqual({ authorized: true })
      expect(observedToken).toMatch(/^Bearer [A-Za-z0-9_-]+$/)
      expect(JSON.stringify(childArguments)).not.toContain(observedToken.slice(7))
      expect(JSON.stringify(childEnvironment)).not.toContain(observedToken.slice(7))
      const capabilityDigest = createHash('sha256')
        .update(observedToken.slice(7))
        .digest('hex')
      expect(JSON.stringify(childArguments)).not.toContain(capabilityDigest)
      expect(JSON.stringify(childEnvironment)).not.toContain(capabilityDigest)
      expect(manager.buffer).not.toContain(observedToken.slice(7))

      const replay = await fetch(
        `${manager.baseUrl}/api/desktop/workspaces/${workspaceId}/authorization-check/workspace%3Aread`,
        {
          method: 'POST',
          headers: {
            Authorization: observedToken,
            Origin: 'http://127.0.0.1:5173',
          },
        },
      )
      expect(replay.status).toBe(403)
      expect(fs.readFileSync(databasePath).includes(
        Buffer.from(observedToken.slice(7)),
      )).toBe(false)
      expect(fs.readFileSync(databasePath).includes(
        Buffer.from(capabilityDigest),
      )).toBe(false)
    } finally {
      await manager.stop()
      fs.rmSync(temporaryDirectory, { recursive: true, force: true })
    }
  })

  it.skipIf(!fs.existsSync(path.join(
    projectRoot,
    'packaging',
    'dist',
    'backend',
    'jarvis-backend.exe',
  )))('starts the packaged backend with isolated persistent userData', async () => {
    const temporaryDirectory = fs.mkdtempSync(
      path.join(os.tmpdir(), 'jarvis-packaged-bootstrap-'),
    )
    const userDataPath = path.join(temporaryDirectory, 'user-data')
    const port = await new Promise((resolve, reject) => {
      const server = net.createServer()
      server.once('error', reject)
      server.listen(0, '127.0.0.1', () => {
        const address = server.address()
        server.close((error) => {
          if (error) reject(error)
          else resolve(address.port)
        }, 30000)
      })
    })
    const workspaceId = randomUUID()
    const approvedWorkspaceIds = new Set([workspaceId])
    let observedToken
    let childEnvironment
    let managedChild
    let backendStderr = ''
    const manager = new BackendManager({
      resourcesPath: path.join(projectRoot, 'packaging', 'dist'),
      isPackaged: true,
      userDataPath,
      environment: {
        ...process.env,
        JARVIS_AUTO_REMINDERS_ENABLED: 'false',
        JARVIS_REMINDER_POLL_SECONDS: '3600',
      },
      port,
      approvedWorkspaceIds,
      spawnProcess: (executable, args, options) => {
        childEnvironment = options.env
        managedChild = spawn(executable, args, options)
        managedChild.stderr.on('data', (chunk) => {
          backendStderr += chunk.toString('utf8')
        })
        return managedChild
      },
      request: async (url, options) => {
        if (options.headers?.Authorization) {
          observedToken = options.headers.Authorization
        }
        return fetch(url, options)
      },
      startupTimeoutMs: 60000,
      shutdownTimeoutMs: 5000,
    })
    const databasePath = path.join(userDataPath, 'data', 'jarvis.sqlite3')

    try {
      const startTime = Date.now()
      expect(await manager.start()).toBe(true)
      const startupMs = Date.now() - startTime
      expect(startupMs).toBeLessThan(60000)
      expect(childEnvironment.JARVIS_DATABASE_PATH).toBe(databasePath)
      expect(childEnvironment.JARVIS_STT_LOCAL_FILES_ONLY).toBe('true')
      expect(childEnvironment.HF_HUB_OFFLINE).toBe('1')
      expect(fs.existsSync(databasePath)).toBe(true)

      const authorization = await manager.authorizeWorkspaceOperation(
        workspaceId,
        'workspace:read',
      )
      expect(authorization).toEqual({ authorized: true })
      expect(JSON.stringify(authorization)).not.toContain(observedToken.slice(7))
      const capabilityDigest = createHash('sha256')
        .update(observedToken.slice(7))
        .digest('hex')

      const created = await fetch(`${manager.baseUrl}/api/tasks`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title: 'packaged runtime persistence check',
          description: 'temporary packaged backend test data',
        }),
      })
      expect(created.status).toBe(201)
      const createdTask = await created.json()

      const voiceStatus = await fetch(`${manager.baseUrl}/api/voice/status`)
      expect(voiceStatus.status).toBe(200)
      expect((await voiceStatus.json()).stt.model_loaded).toBe(false)
      const invalidAudio = createMultipartAudio(
        Buffer.from('RIFF\x00\x00\x00\x00WAVEcorrupt'),
        'corrupt.wav',
      )
      const audioValidation = await fetch(
        `${manager.baseUrl}/api/voice/transcribe`,
        {
          method: 'POST',
          headers: { 'Content-Type': invalidAudio.contentType },
          body: invalidAudio.body,
        },
      )
      expect(audioValidation.status).toBe(422)
      expect((await audioValidation.json()).detail).toContain('malformed')

      // Valid 16 kHz mono WAV silence should fail fast with 503 when local-only Whisper cache is empty.
      const wavBuffer = Buffer.alloc(44 + 32000)
      wavBuffer.write('RIFF', 0)
      wavBuffer.writeUInt32LE(36 + 32000, 4)
      wavBuffer.write('WAVE', 8)
      wavBuffer.write('fmt ', 12)
      wavBuffer.writeUInt32LE(16, 16)
      wavBuffer.writeUInt16LE(1, 20)
      wavBuffer.writeUInt16LE(1, 22)
      wavBuffer.writeUInt32LE(16000, 24)
      wavBuffer.writeUInt32LE(32000, 28)
      wavBuffer.writeUInt16LE(2, 32)
      wavBuffer.writeUInt16LE(16, 34)
      wavBuffer.write('data', 36)
      wavBuffer.writeUInt32LE(32000, 40)
      const validAudio = createMultipartAudio(wavBuffer, 'silence.wav')
      const missingModelStart = Date.now()
      const missingModelResponse = await fetch(
        `${manager.baseUrl}/api/voice/transcribe`,
        {
          method: 'POST',
          headers: { 'Content-Type': validAudio.contentType },
          body: validAudio.body,
          signal: AbortSignal.timeout(10000),
        },
      )
      expect(Date.now() - missingModelStart).toBeLessThan(10000)
      expect(missingModelResponse.status).toBe(503)
      expect((await missingModelResponse.json()).detail).toContain('local-only mode')

      expect(fs.readFileSync(databasePath).includes(
        Buffer.from(observedToken.slice(7)),
      )).toBe(false)
      expect(fs.readFileSync(databasePath).includes(
        Buffer.from(capabilityDigest),
      )).toBe(false)
      expect(JSON.stringify(childEnvironment)).not.toContain(observedToken.slice(7))
      expect(backendStderr).not.toContain(observedToken.slice(7))
      expect(manager.tokensInFlight.size).toBe(0)
      expect(manager.buffer).not.toContain(observedToken.slice(7))

      expect(await manager.restart()).toBe(true)
      const persistedTasks = await fetch(`${manager.baseUrl}/api/tasks`)
      expect(persistedTasks.status).toBe(200)
      expect((await persistedTasks.json()).map((task) => task.task_id))
        .toContain(createdTask.task_id)

      await manager.stop()
      expect(manager.child).toBe(null)
      expect(managedChild.exitCode).toBe(0)
    } finally {
      await manager.stop()
      fs.rmSync(temporaryDirectory, { recursive: true, force: true })
    }
  }, 120000)
})
