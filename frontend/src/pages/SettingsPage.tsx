import { useState, type FormEvent } from 'react'
import { Activity, AudioLines, Check, Globe2, Info, Mic, MicOff, RefreshCw, ShieldCheck, Volume2 } from 'lucide-react'
import { Button, ErrorBanner, PageHeading, Panel, StatusBadge } from '../components/ui'
import { useAppContext } from '../context/useAppContext'

export default function SettingsPage() {
  const {
    apiUrl,
    setApiUrl,
    connection,
    backendInfo,
    voiceStatus,
    statusError,
    refreshStatus,
    theme,
    setTheme,
    autoPlayVoice,
    setAutoPlayVoice,
    wakeEnabled,
    microphoneMuted,
    wakeSensitivity,
    wakeState,
    wakeError,
    wakeModelStatus,
    enableWakeWord,
    disableWakeWord,
    setMicrophoneMute,
    setWakeSensitivity,
    downloadWakeModel,
  } = useAppContext()
  const [urlDraft, setUrlDraft] = useState(apiUrl)
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [wakeDownloadError, setWakeDownloadError] = useState<string | null>(null)
  const [wakeDownloadBusy, setWakeDownloadBusy] = useState(false)
  const [licenseAcknowledged, setLicenseAcknowledged] = useState(false)

  const saveUrl = (event: FormEvent) => {
    event.preventDefault()
    try {
      const normalized = setApiUrl(urlDraft)
      setUrlDraft(normalized)
      setSaved(true)
      setError(null)
      window.setTimeout(() => setSaved(false), 1800)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Backend URL is invalid.')
    }
  }

  return (
    <div className="page-content">
      <PageHeading eyebrow="LOCAL PREFERENCES" title="Tune your workspace." description="Settings are stored in this app on this device. No account or cloud profile is used." />
      {error && <ErrorBanner message={error} onDismiss={() => setError(null)} />}
      {wakeError && <ErrorBanner message={wakeError} />}
      {wakeDownloadError && <ErrorBanner message={wakeDownloadError} onDismiss={() => setWakeDownloadError(null)} />}
      {statusError && <ErrorBanner message={statusError} />}
      <div className="settings-grid">
        <Panel className="settings-panel">
          <div className="panel-heading"><div><span className="eyebrow">LOCAL WAKE WORD</span><h3>Hands-free activation</h3></div><Mic size={17} className="muted-icon" /></div>
          <div className="setting-status-row"><span>Listener</span><StatusBadge state={wakeEnabled && !microphoneMuted ? 'online' : microphoneMuted ? 'warning' : 'unknown'} label={microphoneMuted ? 'Muted' : wakeState.replaceAll('_', ' ')} /></div>
          <div className="settings-actions">
            {wakeEnabled && wakeState !== 'permission_required' && wakeState !== 'error' && wakeState !== 'disconnected'
              ? <Button type="button" variant="danger" onClick={() => void disableWakeWord()}><MicOff size={15} />Disable wake word</Button>
              : <>
                <Button type="button" variant="primary" disabled={!wakeModelStatus?.provider_installed || !wakeModelStatus.model_installed || microphoneMuted} onClick={() => void enableWakeWord()}><Mic size={15} />Enable “Hey JARVIS”</Button>
                {wakeEnabled && <Button type="button" variant="danger" onClick={() => void disableWakeWord()}><MicOff size={15} />Disable</Button>}
              </>}
            <Button type="button" onClick={() => void setMicrophoneMute(!microphoneMuted)}>{microphoneMuted ? <Mic size={15} /> : <MicOff size={15} />}{microphoneMuted ? 'Unmute microphone' : 'Mute microphone'}</Button>
          </div>
          {wakeEnabled && <label className="field-label">Wake-word sensitivity · {wakeSensitivity.toFixed(2)}<input aria-label="Wake-word sensitivity" type="range" min="0.3" max="0.8" step="0.05" value={wakeSensitivity} onChange={(event) => void setWakeSensitivity(Number(event.target.value))} /></label>}
          <div className="setting-status-row"><span>openWakeWord runtime</span><StatusBadge state={wakeModelStatus?.provider_installed ? 'online' : 'warning'} label={wakeModelStatus?.provider_installed ? 'Installed' : 'Missing dependency'} /></div>
          <div className="setting-status-row"><span>Hey JARVIS model</span><StatusBadge state={wakeModelStatus?.model_installed ? 'online' : 'warning'} label={wakeModelStatus?.model_installed ? 'Validated' : wakeModelStatus?.model_validation_error ? 'Validation failed' : 'Not installed'} /></div>
          {wakeModelStatus?.model_validation_error && <p className="setting-note" role="status">{wakeModelStatus.model_validation_error}</p>}
          {wakeModelStatus?.provider_installed && !wakeModelStatus.model_installed && <>
            <label className="setting-note license-ack"><input type="checkbox" checked={licenseAcknowledged} onChange={(event) => setLicenseAcknowledged(event.target.checked)} /><span>I understand the upstream Hey JARVIS model is CC BY-NC-SA 4.0 (non-commercial/share-alike) and will review the terms for every model asset.</span></label>
            <Button type="button" disabled={!licenseAcknowledged || wakeDownloadBusy} onClick={() => {
              setWakeDownloadBusy(true)
              setWakeDownloadError(null)
              void downloadWakeModel().catch((reason: unknown) => setWakeDownloadError(reason instanceof Error ? reason.message : 'Model download failed.')).finally(() => setWakeDownloadBusy(false))
            }}>{wakeDownloadBusy ? 'Downloading model assets…' : 'Download non-commercial model assets'}</Button>
          </>}
          <p className="setting-note"><ShieldCheck size={14} />Microphone access starts only after you enable wake word. Raw audio is processed locally in memory and sent only to the loopback backend for detection; it is not saved. Command recording starts after detection and stops after silence or 12 seconds.</p>
          <p className="setting-note"><Info size={14} />When JARVIS speaks, wake detection pauses to prevent self-activation. Use the global Interrupt button to stop a spoken response. The upstream pretrained model assets are not bundled with JARVIS; model readiness checks runtime loading and inference, not license rights or detection accuracy.</p>
        </Panel>

        <Panel className="settings-panel">
          <div className="panel-heading"><div><span className="eyebrow">CONNECTION</span><h3>Backend API</h3></div><Globe2 size={17} className="muted-icon" /></div>
          <form className="settings-form" onSubmit={saveUrl}>
            <label className="field-label">Local backend URL<input value={urlDraft} onChange={(event) => setUrlDraft(event.target.value)} placeholder="http://127.0.0.1:8000" /></label>
            <small className="muted">Only localhost and loopback addresses are allowed; requests stay on this device.</small>
            <div className="settings-actions"><Button type="submit" variant="primary"><Check size={15} />{saved ? 'Saved' : 'Save URL'}</Button><Button type="button" onClick={() => void refreshStatus()}><RefreshCw size={15} />Check connection</Button></div>
          </form>
          <div className="setting-status-row"><span>FastAPI service</span><StatusBadge state={connection} label={connection === 'online' ? 'Connected' : connection === 'checking' ? 'Checking' : 'Unavailable'} /></div>
          <div className="setting-status-row"><span>Assistant</span><strong>{backendInfo?.assistant ?? 'Not connected'}</strong></div>
          <div className="setting-status-row"><span>Ollama runtime</span><StatusBadge state="unknown" label="Not reported by backend" /></div>
          <p className="setting-note"><Info size={14} />The current API does not expose a separate Ollama health endpoint, so its status is not inferred.</p>
        </Panel>

        <Panel className="settings-panel">
          <div className="panel-heading"><div><span className="eyebrow">VOICE ENGINES</span><h3>Speech configuration</h3></div><AudioLines size={17} className="muted-icon" /></div>
          {voiceStatus ? <>
            <div className="setting-status-row"><span>STT engine</span><StatusBadge state={voiceStatus.stt.available ? 'online' : 'offline'} label={voiceStatus.stt.available ? 'Available' : 'Unavailable'} /></div>
            <div className="setting-status-row"><span>STT model</span><strong>{voiceStatus.stt.model} {voiceStatus.stt.model_loaded ? '· loaded' : '· loads on demand'}</strong></div>
            <div className="setting-status-row"><span>Compute</span><strong>{voiceStatus.stt.active_device ?? voiceStatus.stt.requested_device} · {voiceStatus.stt.compute_type}</strong></div>
            <div className="voice-asset-list">{Object.entries(voiceStatus.tts.languages).map(([code, voice]) => (
              <div className="voice-asset-row" key={code}><span className="voice-asset-language">{code.toUpperCase()}</span><div><strong>{voice.voice || 'No voice configured'}</strong><small>{voice.loaded ? 'Loaded in memory' : voice.available ? 'Installed · loads on demand' : 'Model files missing'}</small></div><StatusBadge state={voice.available ? 'online' : 'warning'} label={voice.available ? 'Ready' : 'Missing'} /></div>
            ))}</div>
          </> : <p className="muted">Voice status is unavailable until the backend is connected.</p>}
        </Panel>

        <Panel className="settings-panel">
          <div className="panel-heading"><div><span className="eyebrow">APPEARANCE</span><h3>Display preferences</h3></div><Activity size={17} className="muted-icon" /></div>
          <div className="preference-row"><div><strong>Interface theme</strong><small>Choose the surface contrast for your workspace.</small></div><select aria-label="Interface theme" value={theme} onChange={(event) => setTheme(event.target.value as 'dark' | 'light')}><option value="dark">Midnight dark</option><option value="light">Light</option></select></div>
          <label className="preference-row audio-pref"><div><strong>Voice response playback</strong><small>Play generated speech automatically after a voice command.</small></div><input type="checkbox" checked={autoPlayVoice} onChange={(event) => setAutoPlayVoice(event.target.checked)} /></label>
          <div className="setting-note"><ShieldCheck size={14} />Microphone access is requested only after you enable wake word or start a recording. Captured command audio is sent to your configured local backend.</div>
          <div className="setting-note"><Volume2 size={14} />Desktop environment: {window.jarvisDesktop?.platform ?? 'Web browser'}{window.jarvisDesktop?.isDesktop ? ' · Electron' : ''}</div>
        </Panel>
      </div>
    </div>
  )
}
