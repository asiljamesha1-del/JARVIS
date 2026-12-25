# Milestone 8 Phase 0D — Piper TTS External Provider Implementation Report

**Status: VERIFIED (code, unit/API tests, and packaging spec); live external `piper.exe` binary execution NOT VERIFIED.**
Piper TTS (`piper-tts`, `GPL-3.0-or-later`) has been decoupled from the JARVIS
application runtime so it operates solely as an optional, externally installed
executable configured via `JARVIS_PIPER_EXECUTABLE`. The PyInstaller spec no
longer collects `piper_tts`, `espeak-ng-data`, or `piper_tts.espeakbridge`, and
explicitly excludes `piper_tts`.

No dependencies were installed, no voice models were downloaded, no root
`LICENSE` file was created, FFmpeg/PyAV and cuDNN were untouched, the
production installer was not rebuilt, and Phase 1 has not been started.

## 1. Files changed

- `app/core/config.py` — Added optional `piper_executable`
  (`JARVIS_PIPER_EXECUTABLE`) and `piper_timeout_seconds`
  (`JARVIS_PIPER_TIMEOUT_SECONDS`, default `30.0`).
- `app/voice/errors.py` — Added `ExternalPiperUnavailableError` (subclass of
  `VoiceProviderUnavailableError`) for clear, non-path-leaking HTTP `503`
  responses when Piper is not installed or misconfigured.
- `app/api/voice.py` — Surfaces `ExternalPiperUnavailableError` message in
  HTTP `503` responses (same safe pattern as `LocalSpeechModelUnavailableError`).
- `app/voice/providers/piper.py` — Replaced in-process `piper_tts.PiperVoice`
  with an external CLI adapter using `subprocess.run(..., shell=False)`.
- `app/voice/providers/__init__.py` — Passes `executable` and
  `timeout_seconds` from `Settings` to `PiperProvider`.
- `packaging/jarvis_backend.spec` — Removed `piper_tts` / `espeak-ng-data`
  from `datas`, `binaries`, and `hiddenimports`; added `piper_tts` to
  `excludes`.
- `tests/test_voice_services.py` — Replaced in-process mock in
  `test_empty_piper_wav_is_rejected` and added tests for external execution,
  missing/invalid executable, timeout, non-zero exit, and all four languages.
- `tests/test_voice_api.py` — Added API regression test verifying HTTP `503`
  with clear `JARVIS_PIPER_EXECUTABLE` message.
- `README.md` — Documented `JARVIS_PIPER_EXECUTABLE`,
  `JARVIS_PIPER_TIMEOUT_SECONDS`, and Windows external Piper setup steps.
- `tests/test_reminders_api.py` — Replaced the hardcoded past date
  (`2026-12-24T17:00:00+05:30`) in
  `test_reminders_persist_across_application_restart` with a future-relative
  timestamp converted to `+05:30`
  (`(datetime.now(timezone.utc) + timedelta(days=1)).replace(microsecond=0).astimezone(timezone(timedelta(hours=5, minutes=30)))`),
  preserving restart persistence and UTC-offset conversion assertions without
  changing production reminder behavior.
- `.env.example` — Documented commented-out optional settings
  `JARVIS_PIPER_EXECUTABLE`, `JARVIS_PIPER_TIMEOUT_SECONDS`, and
  `JARVIS_TTS_VOICE_DIR`.
- `MILESTONE_8_PHASE_0D_PIPER_IMPLEMENTATION_REPORT.md` — This report.

## 2. Architecture changes

- **`TextToSpeechProvider` protocol preserved:** `app/voice/protocols.py` is
  unchanged (`synthesize(...) -> SynthesizedAudio`, `status() -> dict`).
- **Zero runtime `piper_tts` imports:** Verified zero references to
  `piper_tts` remain under `app/`, `app/voice/`, or `app/voice/providers/`.
- **Execution flow:**
  1. Validates configured `JARVIS_PIPER_EXECUTABLE` (non-empty, no null bytes,
     resolved regular file, `.exe` suffix enforced on Windows to block `.bat`/
     `.cmd`/`.ps1` shell-wrapper injection).
  2. Validates requested language (`en`, `ta`, `hi`, `ur`) and voice files
     (`<voice>.onnx` and `<voice>.onnx.json`), enforcing containment within
     `voice_dir`.
  3. Invokes `[executable, "--model", model, "--config", config, "--output_file", temp_wav]`
     with `shell=False`, `timeout=timeout_seconds`, and UTF-8 `text` passed
     exclusively over `stdin`.
  4. Validates non-empty WAV with `wave.open` and deletes temporary output WAV
     in `finally`.
- **Status reporting:** `GET /api/voice/status` preserves all existing fields
  and adds `"mode": "external"` and `"executable_configured": bool`. The
  absolute executable path is never exposed in status or error responses.
- **No automatic downloads:** Missing executable or voice models fail cleanly
  with HTTP `503` (or `tts_status="unavailable"` in `/api/voice/command`).

## 3. Security validation

- `shell=False` strictly enforced; fixed argument list; no shell interpolation.
- Executable path is environment-only (`JARVIS_PIPER_EXECUTABLE`) and is never
  configurable via any public HTTP API or renderer IPC.
- On Windows, only `.exe` files are accepted (script wrappers like `.bat`/`.cmd`
  are rejected).
- Voice model and config paths reject traversal, null bytes, and escapes
  outside `JARVIS_TTS_VOICE_DIR`.
- Execution timeout enforced (`subprocess.TimeoutExpired` caught cleanly).
- User text is passed only via `stdin` (never argv) and is never logged;
  non-zero exits log only the numeric exit code, not raw stderr or text.
- `ExternalPiperUnavailableError` exposes no local filesystem paths.
- Workspace access, patch application, and Electron security boundaries remain
  untouched.

## 4. Tests and results

- **Backend `compileall` (`.venv\Scripts\python.exe -m compileall -q app tests`):**
  **passed** (0 errors).
- **Backend `pytest -q`:** **112 passed, 0 failed** (42.35s).
  - All voice & Piper tests passed (external execution with `shell=False`/stdin
    check, missing executable, unconfigured executable, directory path, `.bat`
    rejection, timeout, non-zero exit, empty WAV rejection, all 4 languages, and
    HTTP `503` API test).
  - `tests/test_reminders_api.py::ReminderApiTests::test_reminders_persist_across_application_restart`
    now passes deterministically without depending on a hardcoded calendar date.
- **Frontend `npm test` (`vitest run`):** **6 test files passed, 31 tests passed** (0 failed, 12.51s).
- **Frontend `npm run lint` (`oxlint src electron`):** **0 warnings, 0 errors**.
- **Frontend `npm run build` (`tsc -b && vite build`):** **passed** (3.92s).
- **Zero `piper_tts` imports in `app/`:** Verified via `Select-String`.

## 5. Language compatibility

All four configured languages and voice environment variables remain intact:

| Code | Language | Default Voice | Config Variable | Tested |
|---|---|---|---|---|
| `en` | English | `en_US-joe-medium` | `JARVIS_TTS_VOICE` | Verified (mocked external CLI) |
| `ta` | Tamil | `ta_IN-google-medium` | `JARVIS_TTS_VOICE_TAMIL` | Verified (mocked external CLI) |
| `hi` | Hindi | `hi_IN-rohan-medium` | `JARVIS_TTS_VOICE_HINDI` | Verified (mocked external CLI) |
| `ur` | Urdu | `ur_PK-fasih-medium` | `JARVIS_TTS_VOICE_URDU` | Verified (mocked external CLI) |

Tanglish continues not to fall back to an unrelated language voice.

## 6. Licensing impact

- Decoupling Piper eliminates in-process `piper_tts` (`GPL-3.0-or-later`) and
  bundled `espeak-ng-data` from future PyInstaller builds produced from
  `packaging/jarvis_backend.spec`.
- Users who choose to install Piper separately do so under Piper's own license
  and each voice model's license.
- **Remaining Phase 0D licensing blockers (untouched by this task):**
  - PyAV / FFmpeg GPL codecs (`libx264`, `libx265`)
  - NVIDIA `cudnn64_9.dll` v`9.10.2.21`
  - Missing root project `LICENSE`
  - SBOM generation tooling
  - Legal counsel confirmation regarding external GPL invocation.

## 7. Remaining limitations

- Live execution against a real user-installed `piper.exe` and real `.onnx`
  voice models was **not** tested (no binary/models downloaded or installed).
- The existing `packaging/dist/backend/` artifact was **not** rebuilt in this
  task (it still reflects the Phase 0C build until the next approved rebuild).
- No Electron Settings UI exists yet for setting `JARVIS_PIPER_EXECUTABLE`
  (currently configured via environment variable).

**Stopping here and waiting for your approval before the next remediation step.**
