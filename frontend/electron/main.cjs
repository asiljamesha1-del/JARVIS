const fs = require('node:fs')
const path = require('node:path')
const { pathToFileURL } = require('node:url')
const { log } = require('./bootstrap.cjs')
const { BackendManager } = require('./backendManager.cjs')
const { handleWorkspaceAuthorization } = require('./workspaceIpc.cjs')
const {
  app,
  BrowserWindow,
  dialog,
  ipcMain,
  net,
  protocol,
  session,
} = require('electron')

const isDevelopment = !app.isPackaged
let microphonePermissionGranted = false
let isQuitting = false
let restartAttempted = false
const approvedWorkspaceIds = new Set()
const backendManager = new BackendManager({
  isPackaged: app.isPackaged,
  resourcesPath: process.resourcesPath,
  userDataPath: app.getPath('userData'),
  approvedWorkspaceIds,
})
log('info', 'Electron main module loaded', {
  packaged: app.isPackaged,
  electronVersion: process.versions.electron ?? 'unavailable',
  nodeVersion: process.versions.node,
})

function isTrustedApplicationOrigin(value) {
  try {
    const origin = new URL(value).origin
    return isDevelopment
      ? origin === 'http://127.0.0.1:5173'
      : origin === 'jarvis://app'
  } catch {
    return false
  }
}

function installMicrophonePermissionPolicy() {
  const applicationSession = session.defaultSession
  applicationSession.setPermissionCheckHandler((webContents, permission, origin) => (
    permission === 'media' &&
    Boolean(webContents) &&
    microphonePermissionGranted &&
    isTrustedApplicationOrigin(origin)
  ))
  applicationSession.setPermissionRequestHandler(
    (webContents, permission, callback, details) => {
      const requestingUrl = details.requestingUrl || webContents.getURL()
      const mediaTypes = details.mediaTypes || []
      const audioOnly = mediaTypes.includes('audio') && !mediaTypes.includes('video')
      if (
        permission !== 'media' ||
        !audioOnly ||
        !isTrustedApplicationOrigin(requestingUrl)
      ) {
        callback(false)
        return
      }
      if (microphonePermissionGranted) {
        callback(true)
        return
      }

      const parent = BrowserWindow.fromWebContents(webContents)
      void dialog.showMessageBox(parent ?? undefined, {
        type: 'question',
        buttons: ['Allow microphone', 'Deny'],
        defaultId: 1,
        cancelId: 1,
        title: 'JARVIS microphone access',
        message: 'Allow JARVIS to use the microphone?',
        detail: 'Microphone access starts only after you enable wake-word listening or start a voice recording. Audio is processed locally.',
        noLink: true,
      }).then(({ response }) => {
        microphonePermissionGranted = response === 0
        callback(microphonePermissionGranted)
      }).catch((error) => {
        log('error', 'Microphone permission prompt failed', error)
        callback(false)
      })
    },
  )
}

try {
  protocol.registerSchemesAsPrivileged([
    {
      scheme: 'jarvis',
      privileges: {
        standard: true,
        secure: true,
        supportFetchAPI: true,
        corsEnabled: true,
      },
    },
  ])
  log('info', 'Registered the JARVIS protocol privileges')
} catch (error) {
  log('error', 'Could not register the JARVIS protocol privileges', error)
  throw error
}

async function serveDesktopAsset(request) {
  let assetPath
  try {
    const requestUrl = new URL(request.url)
    if (requestUrl.hostname !== 'app') {
      return new Response('Not found', { status: 404 })
    }

    const distribution = path.resolve(app.getAppPath(), 'dist')
    const pathname = decodeURIComponent(requestUrl.pathname).replace(/^\/+/, '')
    const requestedPath = path.resolve(distribution, pathname || 'index.html')
    if (!requestedPath.startsWith(`${distribution}${path.sep}`) && requestedPath !== distribution) {
      log('warn', 'Rejected an asset request outside the application bundle', requestUrl.href)
      return new Response('Not found', { status: 404 })
    }

    assetPath = requestedPath
    try {
      if (!(await fs.promises.stat(assetPath)).isFile()) {
        assetPath = path.join(distribution, 'index.html')
      }
    } catch (error) {
      if (pathname) {
        log('warn', 'Application asset was not found; falling back to index.html', {
          pathname,
          error: String(error),
        })
      }
      assetPath = path.join(distribution, 'index.html')
    }

    const response = await net.fetch(pathToFileURL(assetPath).toString())
    if (!response.ok) {
      log('error', 'Failed to read an application asset', {
        assetPath,
        status: response.status,
      })
      return new Response('Application asset unavailable', { status: 500 })
    }

    if (!assetPath.endsWith('.html')) return response
    const headers = new Headers(response.headers)
    headers.set(
      'Content-Security-Policy',
      "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; " +
        "img-src 'self' data: blob:; media-src 'self' blob: data:; " +
        "font-src 'self' data:; connect-src 'self' http://127.0.0.1:* " +
          "http://localhost:* ws://127.0.0.1:* ws://localhost:*; object-src 'none'; base-uri 'self'; " +
        "frame-ancestors 'none'",
    )
    return new Response(response.body, {
      status: response.status,
      statusText: response.statusText,
      headers,
    })
  } catch (error) {
    log('error', 'The JARVIS application asset handler failed', {
      assetPath: assetPath ?? 'unresolved',
      error,
    })
    return new Response('Unable to load the JARVIS application', { status: 500 })
  }
}

function createWindow() {
  const window = new BrowserWindow({
    width: 1440,
    height: 940,
    minWidth: 980,
    minHeight: 680,
    backgroundColor: '#080d17',
    autoHideMenuBar: true,
    show: true,
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webSecurity: true,
      backgroundThrottling: false,
    },
  })

  const applicationUrl = isDevelopment
    ? 'http://127.0.0.1:5173/'
    : 'jarvis://app/'

  log('info', 'Creating the JARVIS desktop window', {
    applicationUrl,
    preloadPath: path.join(__dirname, 'preload.cjs'),
    preloadExists: fs.existsSync(path.join(__dirname, 'preload.cjs')),
    packaged: app.isPackaged,
  })

  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  window.webContents.on('will-navigate', (event, url) => {
    const allowed = isDevelopment
      ? url.startsWith('http://127.0.0.1:5173/')
      : url.startsWith('jarvis://app/')
    if (!allowed) {
      log('warn', 'Blocked navigation outside the JARVIS application origin', url)
      event.preventDefault()
    }
  })
  window.webContents.on('did-fail-load', (_event, errorCode, description, url, isMainFrame) => {
    log('error', 'Renderer navigation failed', {
      errorCode,
      description,
      url,
      isMainFrame,
    })
  })
  window.webContents.on('did-finish-load', () => {
    log('info', 'Renderer finished loading', {
      url: window.webContents.getURL(),
      title: window.webContents.getTitle(),
    })
  })
  window.webContents.on('console-message', (details) => {
    if (details.level === 'error') {
      log('error', 'Renderer console error', {
        text: details.message,
        line: details.lineNumber,
        sourceId: details.sourceId,
      })
    } else if (details.level === 'warning') {
      log('warn', 'Renderer console warning', {
        text: details.message,
        line: details.lineNumber,
        sourceId: details.sourceId,
      })
    }
  })
  window.webContents.on('render-process-gone', (_event, details) => {
    log('error', 'Renderer process exited unexpectedly', details)
  })
  window.once('ready-to-show', () => {
    window.show()
    log('info', 'JARVIS window is ready and visible', {
      visible: window.isVisible(),
      minimized: window.isMinimized(),
    })
  })
  window.on('unresponsive', () => log('error', 'JARVIS renderer became unresponsive'))
  window.on('closed', () => log('info', 'JARVIS window closed'))

  void window.loadURL(applicationUrl).catch((error) => {
    log('error', 'Could not load the JARVIS application URL', {
      applicationUrl,
      error,
    })
  })

  return window
}

ipcMain.handle('workspace:authorization-check', (event, payload) => (
  handleWorkspaceAuthorization({
    event,
    mainWebContents: BrowserWindow.getAllWindows()[0]?.webContents,
    isDevelopment,
    backendManager,
  }, payload)
))

app.on('child-process-gone', (_event, details) => {
  log('error', 'Electron child process exited', details)
})
backendManager.on('exit', ({ code, signal, unexpected, stderrBytes }) => {
  log(unexpected ? 'error' : 'info', 'Managed FastAPI process exited', {
    code,
    signal,
    unexpected,
    stderrBytes,
  })
  if (!unexpected || isQuitting || restartAttempted) return
  restartAttempted = true
  setTimeout(() => {
    if (isQuitting) return
    void backendManager.start().then((started) => {
      if (started) log('info', 'Managed FastAPI process restarted')
      else {
        log('error', 'Managed FastAPI restart failed; workspace authorization remains disabled', {
          reason: backendManager.unavailableReason,
        })
      }
    })
  }, 750).unref()
})
backendManager.on('control-error', ({ operation }) => {
  log('warn', 'Managed FastAPI control-channel operation failed', { operation })
})
app.on('before-quit', (event) => {
  log('info', 'JARVIS is shutting down')
  isQuitting = true
  if (!backendManager.child) return
  event.preventDefault()
  void backendManager.stop().finally(() => app.quit())
})
app.on('window-all-closed', () => {
  log('info', 'All JARVIS windows closed')
  if (process.platform !== 'darwin') app.quit()
})

log('info', 'Waiting for Electron readiness')
app.whenReady()
  .then(async () => {
    log('info', 'Electron application is ready', {
      appPath: app.getAppPath(),
      userDataPath: app.getPath('userData'),
      packaged: app.isPackaged,
    })
    if (!isDevelopment) {
      try {
        protocol.handle('jarvis', serveDesktopAsset)
        log('info', 'Registered the packaged application protocol')
      } catch (error) {
        log('error', 'Could not register the packaged application protocol', error)
      }
    }

    installMicrophonePermissionPolicy()
    const backendStarted = await backendManager.start()
    if (backendStarted) {
      log('info', 'Electron-managed FastAPI process is ready', {
        port: backendManager.port,
      })
    } else {
      log('warn', 'Managed FastAPI runtime unavailable; workspace authorization remains disabled', {
        reason: backendManager.unavailableReason,
      })
    }
    createWindow()
    app.on('activate', () => {
      const activeWindow = BrowserWindow.getAllWindows()[0]
      if (!activeWindow) createWindow()
      else activeWindow.focus()
    })
  })
  .catch((error) => {
    log('error', 'Electron failed during startup', error)
    app.exit(1)
  })
