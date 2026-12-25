const { createHash, randomBytes } = require('node:crypto')
const fs = require('node:fs')
const path = require('node:path')
const { spawn } = require('node:child_process')
const { EventEmitter } = require('node:events')

const PROTOCOL_VERSION = 1
const MAX_CONTROL_FRAME_BYTES = 8192
const WORKSPACE_OPERATIONS = new Set([
  'workspace:read',
  'workspace:propose',
  'workspace:apply',
])
const WORKSPACE_ID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

class BackendManager extends EventEmitter {
  constructor({
    projectRoot = path.resolve(__dirname, '..', '..'),
    resourcesPath = process.resourcesPath,
    isPackaged = false,
    userDataPath,
    pythonExecutable,
    environment = process.env,
    port = 8000,
    approvedWorkspaceIds = new Set(),
    spawnProcess = spawn,
    request = fetch,
    startupTimeoutMs = 15000,
    shutdownTimeoutMs = 5000,
  } = {}) {
    super()
    this.projectRoot = projectRoot
    this.resourcesPath = resourcesPath
    this.isPackaged = isPackaged
    this.userDataPath = userDataPath
    this.pythonExecutable = pythonExecutable
    this.environment = environment
    this.port = port
    this.approvedWorkspaceIds = approvedWorkspaceIds
    this.spawnProcess = spawnProcess
    this.request = request
    this.startupTimeoutMs = startupTimeoutMs
    this.shutdownTimeoutMs = shutdownTimeoutMs
    this.state = 'stopped'
    this.unavailableReason = null
    this.child = null
    this.buffer = ''
    this.pending = new Map()
    this.tokensInFlight = new Set()
    this.stderrByteCount = 0
    this.readyResolver = null
    this.expectedExit = false
    this.baseUrl = `http://127.0.0.1:${port}`
  }

  async start() {
    if (this.state === 'ready') return true
    if (this.state === 'starting') return this.startPromise

    const runtime = this.resolveRuntime()
    if (!runtime) {
      this.state = 'unavailable'
      this.unavailableReason = this.isPackaged
        ? 'packaged_backend_missing'
        : 'development_python_missing'
      return false
    }
    if (
      this.isPackaged &&
      (typeof this.userDataPath !== 'string' ||
        !path.isAbsolute(this.userDataPath))
    ) {
      this.state = 'unavailable'
      this.unavailableReason = 'packaged_user_data_unavailable'
      return false
    }

    this.state = 'starting'
    this.unavailableReason = null
    this.expectedExit = false
    this.stderrByteCount = 0
    const nonce = randomBytes(32).toString('hex')
    this.startPromise = new Promise((resolve) => {
      this.readyResolver = resolve
    })

    const childEnvironment = { ...this.environment }
    delete childEnvironment.ELECTRON_RUN_AS_NODE
    if (this.isPackaged) {
      childEnvironment.JARVIS_DATABASE_PATH = path.join(
        this.userDataPath,
        'data',
        'jarvis.sqlite3',
      )
      childEnvironment.JARVIS_STT_MODEL_CACHE_DIR = path.join(
        this.userDataPath,
        'models',
        'whisper',
      )
      childEnvironment.JARVIS_TTS_VOICE_DIR = path.join(
        this.userDataPath,
        'voices',
        'piper',
      )
      childEnvironment.JARVIS_WAKE_WORD_MODEL_DIR = path.join(
        this.userDataPath,
        'models',
        'openwakeword',
      )
      childEnvironment.JARVIS_STT_LOCAL_FILES_ONLY = 'true'
      childEnvironment.HF_HUB_OFFLINE = '1'
      childEnvironment.HF_DATASETS_OFFLINE = '1'
      childEnvironment.TRANSFORMERS_OFFLINE = '1'
    }
    try {
      this.child = this.spawnProcess(runtime.executable, [
        ...runtime.args,
        '--port',
        String(this.port),
      ], {
        cwd: runtime.cwd,
        env: childEnvironment,
        shell: false,
        windowsHide: true,
        stdio: ['pipe', 'pipe', 'pipe'],
      })
    } catch {
      this.state = 'unavailable'
      this.unavailableReason = 'backend_spawn_failed'
      this._resolveReady(false)
      return false
    }

    this.child.stdout.on('data', (chunk) => this._readOutput(chunk, nonce))
    this.child.stderr.on('data', (chunk) => {
      this.stderrByteCount += chunk.length
    })
    this.child.on('error', () => {
      this.unavailableReason = 'backend_process_error'
      this._resolveReady(false)
    })
    this.child.on('exit', (code, signal) => this._handleExit(code, signal))

    try {
      this.child.stdin.write(`${JSON.stringify({
        type: 'bootstrap',
        protocol: PROTOCOL_VERSION,
        nonce,
      })}\n`)
    } catch {
      this.unavailableReason = 'bootstrap_pipe_failed'
      this._resolveReady(false)
    }

    let timeout
    const ready = await Promise.race([
      this.startPromise,
      new Promise((resolve) => {
        timeout = setTimeout(() => resolve(false), this.startupTimeoutMs)
      }),
    ])
    clearTimeout(timeout)
    if (!ready) {
      this.unavailableReason ??= 'backend_startup_timeout'
      this.expectedExit = true
      await this._terminateChild()
      this.state = 'unavailable'
      return false
    }
    if (!(await this._checkHealth())) {
      this.unavailableReason = 'backend_health_check_failed'
      this.expectedExit = true
      await this._terminateChild()
      this.state = 'unavailable'
      return false
    }
    this.state = 'ready'
    return true
  }

  resolveRuntime() {
    if (this.isPackaged) {
      if (typeof this.resourcesPath !== 'string' || !this.resourcesPath) {
        return null
      }
      const executable = path.join(
        this.resourcesPath,
        'backend',
        'jarvis-backend.exe',
      )
      try {
        return fs.existsSync(executable) && fs.statSync(executable).isFile()
          ? { executable, args: [], cwd: this.resourcesPath }
          : null
      } catch {
        return null
      }
    }

    const executable = this.pythonExecutable ?? path.join(
      this.projectRoot,
      '.venv',
      'Scripts',
      'python.exe',
    )
    try {
      return fs.existsSync(executable) && fs.statSync(executable).isFile()
        ? {
            executable,
            args: ['-m', 'app.desktop_bootstrap'],
            cwd: this.projectRoot,
          }
        : null
    } catch {
      return null
    }
  }

  async authorizeWorkspaceOperation(workspaceId, operation) {
    if (
      typeof workspaceId !== 'string' ||
      !WORKSPACE_ID_PATTERN.test(workspaceId) ||
      !WORKSPACE_OPERATIONS.has(operation)
    ) {
      throw new Error('Malformed workspace authorization request.')
    }
    if (!this.approvedWorkspaceIds.has(workspaceId)) {
      throw new Error('Workspace has not been approved.')
    }
    if (this.state !== 'ready' || !this.child) {
      throw new Error('Managed backend is unavailable.')
    }

    const token = randomBytes(32).toString('base64url')
    const digest = createHash('sha256').update(token).digest('hex')
    const messageId = randomBytes(16).toString('hex')
    this.tokensInFlight.add(token)
    let operationError
    try {
      const acknowledgment = await this._sendControl({
        type: 'grant',
        id: messageId,
        digest,
        workspace_id: workspaceId,
        operations: [operation],
        ttl_seconds: 30,
      })
      if (acknowledgment.type !== 'grant_ack') {
        throw new Error('Managed backend rejected the authorization grant.')
      }

      const controller = new AbortController()
      const timeout = setTimeout(() => controller.abort(), 5000)
      try {
        const response = await this.request(
          `${this.baseUrl}/api/desktop/workspaces/${workspaceId}/authorization-check/${encodeURIComponent(operation)}`,
          {
            method: 'POST',
            headers: {
              Authorization: `Bearer ${token}`,
              Origin: this.isPackaged ? 'jarvis://app' : 'http://127.0.0.1:5173',
            },
            signal: controller.signal,
          },
        )
        if (response.status !== 204) {
          throw new Error('Managed backend denied the authorization request.')
        }
      } finally {
        clearTimeout(timeout)
      }
    } catch {
      operationError = new Error('Managed backend authorization failed.')
    }
    this.tokensInFlight.delete(token)
    try {
      await this._sendControl({
        type: 'revoke',
        id: randomBytes(16).toString('hex'),
        digest,
      })
    } catch {
      this.emit('control-error', { operation: 'revoke' })
      operationError ??= new Error(
        'Managed backend could not confirm capability revocation.',
      )
    }
    if (operationError) throw operationError
    return { authorized: true }
  }

  async restart() {
    await this.stop()
    return this.start()
  }

  async stop() {
    if (!this.child) {
      this.state = 'stopped'
      this._clearAuthorizationState()
      return
    }
    const child = this.child
    this.expectedExit = true
    if (child.stdin.writable) {
      try {
        await this._sendControl({
          type: 'shutdown',
          id: randomBytes(16).toString('hex'),
        })
      } catch {
        this.emit('control-error', { operation: 'shutdown' })
      }
      child.stdin.end()
    }
    await this._waitForExit(child, this.shutdownTimeoutMs)
    if (this.child === child) {
      child.kill()
      this.child = null
      this.state = 'stopped'
    }
    this._clearAuthorizationState()
  }

  async _sendControl(frame) {
    if (!this.child || !this.child.stdin.writable) {
      throw new Error('Managed backend control channel is unavailable.')
    }
    const id = frame.id
    const acknowledgment = new Promise((resolve, reject) => {
      const timeout = setTimeout(() => {
        this.pending.delete(id)
        reject(new Error('Managed backend control acknowledgment timed out.'))
      }, 3000)
      this.pending.set(id, {
        resolve: (value) => {
          clearTimeout(timeout)
          resolve(value)
        },
        reject: (error) => {
          clearTimeout(timeout)
          reject(error)
        },
      })
    })
    const encoded = `${JSON.stringify(frame)}\n`
    if (Buffer.byteLength(encoded, 'utf8') > MAX_CONTROL_FRAME_BYTES) {
      this.pending.delete(id)
      throw new Error('Managed backend control frame is too large.')
    }
    this.child.stdin.write(encoded)
    return acknowledgment
  }

  async _checkHealth() {
    const controller = new AbortController()
    const timeout = setTimeout(() => controller.abort(), 5000)
    try {
      const response = await this.request(`${this.baseUrl}/`, {
        method: 'GET',
        signal: controller.signal,
      })
      if (response.status !== 200) return false
      const health = await response.json()
      return health?.assistant === 'JARVIS' && health.status === 'online'
    } catch {
      return false
    } finally {
      clearTimeout(timeout)
    }
  }

  _readOutput(chunk, expectedNonce) {
    this.buffer += chunk.toString('utf8')
    if (Buffer.byteLength(this.buffer, 'utf8') > MAX_CONTROL_FRAME_BYTES * 2) {
      this.unavailableReason = 'invalid_backend_control_output'
      this._resolveReady(false)
      return
    }
    let newline
    while ((newline = this.buffer.indexOf('\n')) >= 0) {
      const line = this.buffer.slice(0, newline)
      this.buffer = this.buffer.slice(newline + 1)
      if (Buffer.byteLength(line, 'utf8') > MAX_CONTROL_FRAME_BYTES) {
        this.unavailableReason = 'invalid_backend_control_frame'
        this._resolveReady(false)
        continue
      }
      let frame
      try {
        frame = JSON.parse(line)
      } catch {
        this.unavailableReason = 'invalid_backend_control_frame'
        this._resolveReady(false)
        continue
      }
      if (
        frame?.type === 'failed' &&
        frame.protocol === PROTOCOL_VERSION &&
        frame.nonce === expectedNonce &&
        frame.code === 'startup_failed'
      ) {
        this.unavailableReason = 'backend_startup_failed'
        this._resolveReady(false)
        continue
      }
      if (
        frame?.type === 'ready' &&
        frame.protocol === PROTOCOL_VERSION &&
        frame.nonce === expectedNonce &&
        frame.port === this.port
      ) {
        this.baseUrl = `http://127.0.0.1:${frame.port}`
        this._resolveReady(true)
        continue
      }
      const pending = typeof frame?.id === 'string'
        ? this.pending.get(frame.id)
        : undefined
      if (!pending) continue
      this.pending.delete(frame.id)
      if (frame.type === 'rejected') {
        pending.reject(new Error('Managed backend rejected a control request.'))
      } else {
        pending.resolve(frame)
      }
    }
  }

  _handleExit(code, signal) {
    const unexpected = !this.expectedExit
    this.child = null
    this.state = 'stopped'
    this._clearAuthorizationState()
    this._resolveReady(false)
    for (const pending of this.pending.values()) {
      pending.reject(new Error('Managed backend exited.'))
    }
    this.pending.clear()
    this.emit('exit', {
      code,
      signal,
      unexpected,
      stderrBytes: this.stderrByteCount,
    })
  }

  _clearAuthorizationState() {
    this.tokensInFlight.clear()
    this.approvedWorkspaceIds.clear()
  }

  _resolveReady(value) {
    if (!this.readyResolver) return
    const resolve = this.readyResolver
    this.readyResolver = null
    resolve(value)
  }

  async _terminateChild() {
    const child = this.child
    if (!child) return
    this.expectedExit = true
    child.stdin.end()
    await this._waitForExit(child, 1000)
    if (this.child === child) child.kill()
  }

  _waitForExit(child, timeoutMs) {
    if (child.exitCode !== null || child.signalCode !== null) {
      return Promise.resolve()
    }
    return new Promise((resolve) => {
      const timeout = setTimeout(resolve, timeoutMs)
      child.once('exit', () => {
        clearTimeout(timeout)
        resolve()
      })
    })
  }
}

module.exports = { BackendManager, WORKSPACE_OPERATIONS, WORKSPACE_ID_PATTERN }
