import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const mainSource = readFileSync(resolve(process.cwd(), 'electron/main.cjs'), 'utf8')
const bootstrapSource = readFileSync(resolve(process.cwd(), 'electron/bootstrap.cjs'), 'utf8')
const diagnosticSource = readFileSync(resolve(process.cwd(), 'electron/diagnostic.cjs'), 'utf8')
const preloadSource = readFileSync(resolve(process.cwd(), 'electron/preload.cjs'), 'utf8')
const viteConfig = readFileSync(resolve(process.cwd(), 'vite.config.ts'), 'utf8')
const packageMetadata = JSON.parse(readFileSync(resolve(process.cwd(), 'package.json'), 'utf8')) as {
  main: string
  build: {
    electronFuses?: {
      runAsNode?: boolean
    }
  }
}

describe('Electron security defaults', () => {
  it('disables RunAsNode for packaged builds while retaining the bootstrap entry', () => {
    expect(packageMetadata.main).toBe('electron/bootstrap.cjs')
    expect(packageMetadata.build.electronFuses?.runAsNode).toBe(false)
  })

  it('installs startup diagnostics before loading the Electron main entry', () => {
    const mainEntryLoad = bootstrapSource.indexOf("require('./main.cjs')")
    const exceptionMonitor = bootstrapSource.indexOf("process.on('uncaughtExceptionMonitor'")
    const rejectionMonitor = bootstrapSource.indexOf("process.on('unhandledRejection'")

    expect(packageMetadata.main).toBe('electron/bootstrap.cjs')
    expect(mainEntryLoad).toBeGreaterThan(-1)
    expect(exceptionMonitor).toBeGreaterThan(-1)
    expect(rejectionMonitor).toBeGreaterThan(-1)
    expect(exceptionMonitor).toBeLessThan(mainEntryLoad)
    expect(rejectionMonitor).toBeLessThan(mainEntryLoad)
    expect(bootstrapSource).toContain('Electron bootstrap started')
    expect(mainSource).toContain('Waiting for Electron readiness')
  })

  it('provides a renderer-independent packaged startup diagnostic', () => {
    const electronImport = diagnosticSource.indexOf("require('electron')")
    const firstLog = diagnosticSource.indexOf('Minimal diagnostic entry started')

    expect(firstLog).toBeGreaterThan(-1)
    expect(electronImport).toBeGreaterThan(firstLog)
    expect(diagnosticSource).toContain("window.loadURL('about:blank')")
    expect(diagnosticSource).toContain('contextIsolation: true')
    expect(diagnosticSource).toContain('nodeIntegration: false')
    expect(diagnosticSource).toContain('sandbox: true')
    expect(diagnosticSource).not.toContain('./main.cjs')
    expect(diagnosticSource).not.toContain('react')
  })

  it('isolates renderer JavaScript and uses a sandboxed preload', () => {
    expect(mainSource).toContain('contextIsolation: true')
    expect(mainSource).toContain('nodeIntegration: false')
    expect(mainSource).toContain('sandbox: true')
    expect(mainSource).toContain('webSecurity: true')
    expect(preloadSource).toContain('contextBridge.exposeInMainWorld')
  })

  it('does not expose arbitrary shell execution or renderer-created windows', () => {
    expect(mainSource).toContain('setWindowOpenHandler')
    expect(mainSource).toContain("action: 'deny'")
    expect(mainSource).not.toContain('child_process')
    expect(preloadSource).not.toContain('shell')
  })

  it('uses the packaged custom protocol and records renderer startup failures', () => {
    expect(mainSource).toContain("protocol.handle('jarvis', serveDesktopAsset)")
    expect(bootstrapSource).toContain('ELECTRON_RUN_AS_NODE')
    expect(bootstrapSource).toContain("delete inheritedEnvironment.ELECTRON_RUN_AS_NODE")
    expect(mainSource).toContain("'jarvis://app/'")
    expect(mainSource).toContain("'http://127.0.0.1:5173/'")
    expect(mainSource).toContain("'did-fail-load'")
    expect(mainSource).toContain("'render-process-gone'")
    expect(mainSource).toContain('setPermissionRequestHandler')
    expect(mainSource).toContain("permission !== 'media'")
    expect(mainSource).toContain("mediaTypes.includes('audio')")
    expect(mainSource).toContain('backgroundThrottling: false')
    expect(viteConfig).toContain("base: './'")
    expect(viteConfig).toContain("'Content-Security-Policy'")
    expect(viteConfig).toContain("'**/release/**'")
    expect(viteConfig).toContain(
      "'sha256-Z2/iFzh9VMlVkEOar1f/oSHWwQk3ve1qk/C2WdsC4Xk='",
    )
    expect(viteConfig).not.toContain('http://[::1]:*')
    expect(mainSource).not.toContain('http://[::1]:*')
    expect(viteConfig).toContain("worker-src 'self' blob:")
    expect(viteConfig).toContain('ws://127.0.0.1:*')
    expect(viteConfig).not.toContain('unsafe-eval')
  })
})
