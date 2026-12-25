const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const { inspect } = require('node:util')

if (
  process.env.ELECTRON_RUN_AS_NODE === '1' &&
  !process.versions.electron
) {
  try {
    const { spawn } = require('node:child_process')
    const inheritedEnvironment = { ...process.env }
    delete inheritedEnvironment.ELECTRON_RUN_AS_NODE
    const relay = spawn(process.execPath, [], {
      env: inheritedEnvironment,
      detached: false,
      stdio: 'inherit',
      windowsHide: false,
    })
    relay.on('exit', (exitCode) => {
      process.exit(exitCode ?? 1)
    })
  } catch (error) {
    console.error('Could not clear inherited Electron Node mode:', String(error))
    process.exitCode = 1
  }
} else {

function createLogFilePath() {
  const appDataPath = process.env.APPDATA || path.join(os.homedir(), 'AppData', 'Roaming')
  const candidates = [
    path.join(appDataPath, 'jarvis-desktop', 'logs'),
    path.join(os.tmpdir(), 'jarvis-desktop', 'logs'),
  ]

  for (const directory of candidates) {
    try {
      fs.mkdirSync(directory, { recursive: true })
      return path.join(directory, 'electron-main.log')
    } catch (error) {
      console.error(`Could not create JARVIS log directory ${directory}: ${String(error)}`)
    }
  }

  return undefined
}

const logFilePath = createLogFilePath()

function log(level, message, detail) {
  const detailText = detail instanceof Error
    ? detail.stack ?? detail.message
    : detail === undefined
      ? ''
      : typeof detail === 'string'
        ? detail
        : inspect(detail, { depth: 5, breakLength: Infinity })
  const line = `${new Date().toISOString()} ${level.toUpperCase()} ${message}${detailText ? `: ${detailText}` : ''}`
  console[level](line)

  if (!logFilePath) return
  try {
    fs.appendFileSync(logFilePath, `${line}\n`, 'utf8')
  } catch (error) {
    console.error(`Could not write JARVIS startup log: ${String(error)}`)
  }
}

process.on('uncaughtExceptionMonitor', (error, origin) => {
  log('error', `Uncaught main-process exception (${origin})`, error)
})
process.on('unhandledRejection', (reason) => {
  log('error', 'Unhandled main-process promise rejection', reason)
})
process.on('warning', (warning) => {
  log('warn', 'Node.js process warning', warning)
})
process.on('exit', (exitCode) => {
  log('info', 'Electron main process exiting', { exitCode })
})

log('info', 'Electron bootstrap started', {
  executablePath: process.execPath,
  arguments: process.argv,
  electronVersion: process.versions.electron ?? 'unavailable',
  nodeVersion: process.versions.node,
  resourcesPath: process.resourcesPath,
  logFilePath: logFilePath ?? 'console only',
})

module.exports = { log, logFilePath }

try {
  require('./main.cjs')
} catch (error) {
  log('error', 'Electron main entry failed to load', error)
  process.exitCode = 1
}
}
