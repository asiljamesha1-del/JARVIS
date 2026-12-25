const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const { inspect } = require('node:util')

function createWritableLogFile() {
  const appDataPath = process.env.APPDATA || path.join(os.homedir(), 'AppData', 'Roaming')
  const candidates = [
    path.join(appDataPath, 'jarvis-desktop', 'logs'),
    path.join(os.tmpdir(), 'jarvis-desktop', 'logs'),
  ]
  const failures = []

  for (const directory of candidates) {
    const filePath = path.join(directory, 'electron-diagnostic.log')
    try {
      fs.mkdirSync(directory, { recursive: true })
      fs.appendFileSync(filePath, '', 'utf8')
      return filePath
    } catch (error) {
      failures.push(`${directory}: ${String(error)}`)
    }
  }

  throw new Error(`No writable diagnostic log location: ${failures.join('; ')}`)
}

const logFilePath = createWritableLogFile()

function log(level, message, detail) {
  const detailText = detail instanceof Error
    ? detail.stack ?? detail.message
    : detail === undefined
      ? ''
      : typeof detail === 'string'
        ? detail
        : inspect(detail, { depth: 4, breakLength: Infinity })
  const line = `${new Date().toISOString()} ${level.toUpperCase()} ${message}${detailText ? `: ${detailText}` : ''}`

  try {
    fs.appendFileSync(logFilePath, `${line}\n`, 'utf8')
  } catch (error) {
    process.stderr.write(`${line}\nCould not append diagnostic log: ${String(error)}\n`)
    return
  }
  process.stderr.write(`${line}\n`)
}

process.on('uncaughtExceptionMonitor', (error, origin) => {
  log('error', `Uncaught exception (${origin})`, error)
})
process.on('unhandledRejection', (reason) => {
  log('error', 'Unhandled promise rejection', reason)
})
process.on('exit', (exitCode) => {
  log('info', 'Diagnostic process exiting', { exitCode })
})

log('info', 'Minimal diagnostic entry started', {
  executablePath: process.execPath,
  arguments: process.argv,
  electronVersion: process.versions.electron ?? 'unavailable',
  nodeVersion: process.versions.node,
  architecture: process.arch,
  resourcesPath: process.resourcesPath,
  logFilePath,
})

const { app, BrowserWindow } = require('electron')
log('info', 'Electron module loaded', { packaged: app.isPackaged })

app.whenReady()
  .then(() => {
    log('info', 'Electron became ready')
    const window = new BrowserWindow({
      width: 800,
      height: 600,
      title: 'JARVIS Electron Diagnostic',
      show: false,
      webPreferences: {
        contextIsolation: true,
        nodeIntegration: false,
        sandbox: true,
        webSecurity: true,
      },
    })
    window.once('ready-to-show', () => {
      window.show()
      log('info', 'Minimal diagnostic window shown', {
        visible: window.isVisible(),
        minimized: window.isMinimized(),
      })
    })
    window.webContents.once('did-finish-load', () => {
      log('info', 'Minimal diagnostic page loaded', {
        url: window.webContents.getURL(),
      })
    })
    window.webContents.on('did-fail-load', (_event, code, description, url) => {
      log('error', 'Minimal diagnostic page failed to load', {
        code,
        description,
        url,
      })
    })
    window.on('closed', () => log('info', 'Minimal diagnostic window closed'))
    void window.loadURL('about:blank').catch((error) => {
      log('error', 'Could not load diagnostic page', error)
    })
  })
  .catch((error) => {
    log('error', 'Minimal diagnostic readiness failed', error)
    app.exit(1)
  })

app.on('window-all-closed', () => {
  log('info', 'All diagnostic windows closed')
  if (process.platform !== 'darwin') app.quit()
})
