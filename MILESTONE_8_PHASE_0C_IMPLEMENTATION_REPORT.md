# Milestone 8 Phase 0C — Packaged Backend Implementation Report

**Status: PARTIAL.** The packaged missing-Whisper-model HTTP timeout blocker has
been resolved and verified against the rebuilt PyInstaller one-folder backend
(`POST /api/voice/transcribe` now returns HTTP `503` in **2.14s** instead of
timing out past **120s**). All backend, frontend, security, and packaged
lifecycle automated tests pass. Clean-machine Windows verification, live NSIS
install/upgrade/uninstall/reinstall testing, SBOM generation, redistribution
license clearance, Authenticode signing, and voice model asset validation
remain incomplete. Workspace file access and patch application remain disabled.

## 1. Work completed

- Verified actual packaged artifacts and sizes on disk against prior reports.
- Diagnosed and fixed the packaged missing-Whisper-model HTTP timeout in
  `FasterWhisperProvider` (`app/voice/providers/faster_whisper.py`).
- Added regression tests covering empty local cache short-circuit, corrupt/present
  local snapshot error handling, CPU-retry suppression on missing-model errors,
  and the packaged HTTP `503` `< 10s` check.
- Rebuilt `packaging/dist/backend/` via `packaging/build.ps1` (PyInstaller 6.22.3,
  CPython 3.12.0 x64) with zero new dependencies installed.
- Verified clean Windows environment availability (confirmed unavailable on
  Windows 10 Home Single Language).
- Inspected NSIS configuration and `electron-builder` uninstall templates for
  data/log/config preservation defaults without modifying the production
  installer or real user data.
- Audited all 61 Python distributions in `packaging/.venv` and all bundled
  `.dll` / `.onnx` files in `packaging/dist/backend/`.
- Checked for installed SBOM tooling (none installed).
- Verified security invariants across Electron Main, preload, IPC, and FastAPI.
- Ran full backend and frontend regression suites.

No Phase 1 work, workspace file access, patch application, shell execution,
model download, microphone access, or production installer rebuild was performed.

## 2. Files modified

- `app/voice/providers/faster_whisper.py` — Added `_KNOWN_FASTER_WHISPER_REPOS`,
  `_has_local_model()`, fast-fail check in `_get_model()` when
  `local_files_only=True`, and `_is_missing_model_error()` guard to avoid
  unnecessary CUDA-to-CPU fallback retries on missing-model errors.
- `tests/test_voice_services.py` — Added
  `test_packaged_stt_fails_fast_when_local_cache_is_empty` and
  `test_auto_device_does_not_retry_cpu_on_missing_model_error`; updated
  `test_packaged_stt_can_fail_without_downloading_missing_model` to stage a
  local `model.bin` snapshot file so both code paths are covered.
- `frontend/electron/backendManager.test.js` — Added a valid-WAV missing-model
  `POST /api/voice/transcribe` assertion expecting HTTP `503`, `local-only mode`
  detail text, and `< 10s` latency inside the packaged lifecycle test.
- `packaging/dist/backend/` — Rebuilt one-folder backend artifact (not committed
  to git). Note: `frontend/packaging-test-release/` retains the earlier `dir`
  build and was not rebuilt; `frontend/release/JARVIS Setup 1.0.0.exe` was not
  touched.
- `MILESTONE_8_PHASE_0C_IMPLEMENTATION_REPORT.md` — Updated with verified
  results and acceptance classifications.

## 3. Root cause of resolved Whisper missing-model issue

Before this fix:

1. In `jarvis-backend.exe`, `FasterWhisperProvider._get_model()`
   unconditionally imported `ctranslate2` and `faster_whisper`, probed CUDA in
   `auto` mode, and called `WhisperModel(..., local_files_only=True)` →
   `huggingface_hub.snapshot_download(...)` even when `JARVIS_STT_MODEL_CACHE_DIR`
   was completely empty.
2. Live reproduction against the packaged binary showed:
   - `GET /` health probes returned `200` in **10–30 ms** throughout the hang,
     proving the `asyncio` event loop was **not** blocked.
   - `POST /api/voice/transcribe` with corrupt audio returned HTTP `422` in
     **0.12s**, proving HTTP/multipart and PyAV validation were healthy.
   - `POST /api/voice/transcribe` with valid WAV silence and an empty local
     cache timed out at **10s**, **15s**, **30s** (`device=cpu`), and **120s**
     (`device=auto`).
   - In all four runs, `huggingface_hub.errors.LocalEntryNotFoundError` was
     only logged to `stderr` **0.28–0.34s after `shutdown` (`server.should_exit = True`)**.
     In `device=auto` mode it also caught `LocalEntryNotFoundError` and retried
     CPU initialization unnecessarily.
3. By contrast, calling `WhisperModel(..., local_files_only=True)` directly in
   the non-frozen `packaging/.venv` raised `LocalEntryNotFoundError` in **~0.61s**
   (plus **1.97s** for `ctranslate2.get_cuda_device_count()`).

**Fix:** When `local_files_only=True`, `_has_local_model()` checks the
configured local cache directory (and explicit local model directory) for
`model.bin` *before* importing `ctranslate2`/`faster_whisper`, probing CUDA, or
calling `snapshot_download`. If absent, it raises
`LocalSpeechModelUnavailableError` immediately. If a local `model.bin` exists
but loading still raises a missing-model error, `_is_missing_model_error()`
prevents a redundant CUDA-to-CPU retry.

**Post-fix packaged measurement (`device=auto`, empty cache, offline flags):**

- Backend ready: **1.59s**
- `POST /api/voice/transcribe`: HTTP `503` in **2.14s**
- Response: `{"detail":"The speech recognition model is unavailable in local-only mode. Install the configured model in the local cache."}`
- Stderr traceback: **none**

*Residual note:* The underlying frozen-binary interaction inside
`huggingface_hub.snapshot_download(..., local_files_only=True)` is bypassed
for empty caches; loading an actual installed Whisper model inside the frozen
binary remains unverified because no model is bundled or downloaded.

## 4. Backend test results

- `.venv\Scripts\python.exe -m pytest -q`: **107 passed** (0 failed) in 23.94s.
- `.venv\Scripts\python.exe -m compileall -q app tests`: **passed** (0 errors).

## 5. Frontend test results

- `npm test` (`vitest run`): **6 test files passed, 31 tests passed** (0 failed)
  in 10.15s:
  - `src/test/electronSecurity.test.ts` (6 tests)
  - `src/test/wakeWord.test.ts` (5 tests)
  - `src/test/services.test.ts` (6 tests)
  - `src/test/VoicePage.test.tsx` (1 test)
  - `src/test/App.test.tsx` (3 tests)
  - `electron/backendManager.test.js` (10 tests, including dev bootstrap
    **2,491 ms** and packaged backend lifecycle **2,952 ms**)
- `npm run lint` (`oxlint src electron`): **0 warnings, 0 errors** (38 files,
  116 rules).
- `npm run build` (`tsc -b && vite build`): **passed** (built in 2.68s).

## 6. Packaging verification

Verified current artifacts on disk:

| Artifact | Files | Size |
|---|---|---|
| `packaging/dist/backend/` (rebuilt) | 1,709 | 393,093,140 bytes (374.88 MiB) |
| `packaging/dist/backend/jarvis-backend.exe` (rebuilt) | 1 | 19,587,305 bytes (~18.68 MiB) |
| `frontend/packaging-test-release/` (prior dir build) | 1,782 | 804,128,007 bytes (766.88 MiB) |
| `frontend/packaging-test-release/win-unpacked/resources/backend/jarvis-backend.exe` | 1 | 19,585,327 bytes (~18.68 MiB) |
| `frontend/release/JARVIS Setup 1.0.0.exe` (untouched) | 1 | ~124.36 MB (contains no backend) |

Packaged Electron lifecycle test (`electron/backendManager.test.js`) verified:

- Startup and health check (`GET /` → `200`, `{"assistant":"JARVIS","status":"online"}`).
- Inherited-pipe nonce handshake and one-use scoped capability bootstrap.
- Capability token and SHA-256 digest absent from child arguments, environment,
  protocol buffer, stderr, and SQLite database.
- SQLite task write and persistence across backend restart in temporary `userData`.
- Corrupt-audio validation returning HTTP `422`.
- Missing-Whisper-model returning HTTP `503` in `< 10s` with `local-only mode`
  message (rebuilt binary measured **2.14s** standalone).
- Graceful shutdown with exit code `0` and no orphaned child process.

Security invariants verified in source:

- `app/api/` has only `agents.py`, `chat.py`, `desktop_authorization.py`,
  `reminders.py`, `tasks.py`, and `voice.py` — no workspace file access or patch
  application routes exist.
- `frontend/electron/main.cjs` keeps `approvedWorkspaceIds = new Set()`,
  `contextIsolation: true`, `nodeIntegration: false`, `sandbox: true`,
  `webSecurity: true`, `setWindowOpenHandler(() => ({ action: 'deny' }))`,
  strict `will-navigate` origin checks, and CSP.
- `frontend/electron/preload.cjs` exposes only `platform`, `isDesktop`, and
  `checkWorkspaceAuthorization`.
- `frontend/electron/workspaceIpc.cjs` verifies sender identity, main frame,
  exact origin, UUID format, exact payload keys, and operation enum.
- `app/desktop_bootstrap.py` binds only to `127.0.0.1` with
  `SO_EXCLUSIVEADDRUSE`, enforces 8,192-byte framed JSON control messages,
  stores only SHA-256 capability digests in memory, and revokes all grants on
  shutdown/EOF.

## 7. Clean-machine verification

**Status: BLOCKED.**

- Host OS: `Windows 10 Home Single Language` (`CoreSingleLanguage`, 26H2,
  Build 26300).
- `WindowsSandbox.exe`: **not present** (Windows Sandbox is unavailable on Home
  edition).
- `VBoxManage.exe` / `vmrun.exe`: **not installed**.
- `wsl.exe` / `docker.exe`: present, but Linux containers cannot verify Windows
  DLL resolution or Electron desktop execution.
- Clean-machine compatibility without a developer Python environment **is not
  verified and not claimed**.

## 8. Installer lifecycle results

**Status: NOT VERIFIED.**

- Static NSIS configuration inspection (`frontend/package.json`):
  - `appId`: `org.projectjarvis.desktop`, `productName`: `JARVIS`,
    `target`: `nsis`, `oneClick`: `false`,
    `allowToChangeInstallationDirectory`: `true`.
  - `deleteAppDataOnUninstall` is not set; inspection of
    `frontend/node_modules/app-builder-lib/templates/nsis/uninstaller.nsh`
    confirms `$isDeleteAppData` defaults to `"0"`, so `$APPDATA\jarvis-desktop`
    is preserved on upgrade and default uninstall.
  - Packaged mutable data paths injected by `backendManager.cjs` resolve under
    `app.getPath('userData')` (`%APPDATA%\jarvis-desktop`): `data/jarvis.sqlite3`,
    `models/whisper`, `voices/piper`, `models/openwakeword`.
  - `bootstrap.cjs` logs to `%APPDATA%\jarvis-desktop\logs\electron-main.log`
    (hardcoded directory name matching current `package.json` `name`; consider
    passing Electron's `userData` path if `name` ever changes).
- Live NSIS fresh install, upgrade, uninstall, and reinstall were **not**
  executed: the existing `JARVIS Setup 1.0.0.exe` does not contain the backend,
  and running install/uninstall on the host modifies Windows Registry, Start
  Menu, and desktop state outside an isolated Windows VM/Sandbox.

## 9. Dependency and license audit

- **SBOM tooling check:** None of `cyclonedx-py`, `syft`, `pip-audit`,
  `pip-licenses`, `spdx-tools`, or `sbom-tool` are installed on `PATH` or in
  `packaging/.venv`. No SBOM file was generated; no tools were installed.
- **Python inventory:** All **61** distributions in `packaging/.venv` were
  audited from installed metadata (`packaging/requirements-build.lock`):
  - Permissive core/voice/runtime (MIT, BSD-3-Clause, Apache-2.0, PSF-2.0,
    MPL-2.0): FastAPI, Uvicorn, aiosqlite, Pydantic, pydantic-core, httpx,
    httpcore, httpx2, httpcore2, anyio, starlette, click, h11, idna, certifi
    (MPL-2.0), python-multipart, tzdata, websockets, winotify, faster-whisper,
    ctranslate2, av (Python wrapper BSD-3-Clause), openwakeword, onnxruntime,
    numpy, scipy, scikit-learn, joblib, threadpoolctl, tokenizers,
    huggingface_hub, hf-xet, tqdm (MPL-2.0 AND MIT), requests, urllib3,
    charset-normalizer, filelock, flatbuffers, fsspec, protobuf, pyyaml,
    packaging, pathvalidate, cloudpickle, colorama, narwhals, opentelemetry-api,
    sniffio, truststore, typing_extensions, typing-inspection, annotated-doc,
    annotated-types, altgraph, pefile, pywin32-ctypes, setuptools, pip.
  - Copyleft / exception / review required:
    - `piper-tts==1.9.2`: **GPL-3.0-or-later** (plus bundled eSpeak-NG data and
      g2pW notices).
    - `pyinstaller==6.22.3`: **GPLv2-or-later with bootloader exception**.
    - `pyinstaller-hooks-contrib==2026.11`: Apache-2.0 / GPLv2 (build-time only).
- **Native DLL / model inventory (`packaging/dist/backend/`):**
  - **Only ONNX asset bundled:** `_internal/faster_whisper/assets/silero_vad_v6.onnx`
    (1,245,151 bytes, MIT). No Whisper, Piper voice, or openWakeWord/Hey JARVIS
    model weights are bundled.
  - **Notable native DLLs requiring redistribution review:**
    - `av.libs/avcodec-62-*.dll`, `avformat-62-*.dll`, `avfilter-11-*.dll`,
      `avutil-60-*.dll`, `libx264-165-*.dll`, `libx265-*.dll` — PyAV bundles
      FFmpeg compiled with GPL codecs (`x264`/`x265`).
    - `ctranslate2/cudnn64_9.dll` — NVIDIA cuDNN redistribution terms.
    - `ctranslate2/libiomp5md.dll` — Intel OpenMP runtime terms.
    - `numpy.libs/libscipy_openblas64_*.dll`, `scipy.libs/libscipy_openblas-*.dll`
      — OpenBLAS (BSD-3-Clause).
    - `onnxruntime/capi/onnxruntime.dll` — MIT.
    - `api-ms-win-*.dll`, `ucrtbase.dll`, `msvcp140.dll`, `vcruntime140.dll`,
      `VCOMP140.DLL` — Microsoft VC++/UCRT runtime files.
  - **Project license:** No root-level `LICENSE` file exists in the repository.

## 10. Acceptance criteria matrix

| Criterion | Status | Evidence |
|---|---|---|
| Packaged backend builds reproducibly (one-folder) | VERIFIED | `packaging/build.ps1` succeeded (1,709 files, 374.88 MiB) |
| Backend startup, health check, graceful shutdown | VERIFIED | Ready in 1.59s, `GET /` 200, clean exit code 0 |
| Capability bootstrap, replay rejection, no persistence/logging | VERIFIED | `backendManager.test.js` + `pytest` pass; token/digest absent from DB/env/args/stderr |
| SQLite persistence across restart in isolated `userData` | VERIFIED | Task write survives `manager.restart()` in temporary dir |
| Corrupt audio validation (`422`) | VERIFIED | Packaged backend returned `422` in 0.12s |
| Missing Whisper model fails fast (`503`, no hang/download) | VERIFIED | Rebuilt packaged backend returned `503` in 2.14s (`device=auto`) |
| Workspace access and patch application disabled | VERIFIED | No workspace/patch routes; `approvedWorkspaceIds` empty |
| Backend/frontend regression suites (`pytest`, `compileall`, `vitest`, `lint`, `build`) | VERIFIED | 107 backend tests, 31 frontend tests, 0 lint issues, clean build |
| `frontend/packaging-test-release` updated with rebuilt backend | PARTIAL | Prior `dir` artifact exists with pre-fix `jarvis-backend.exe` |
| Dependency and license inventory | PARTIAL | All 61 packages & DLLs inventoried; legal clearance & SBOM pending |
| SBOM file generation | BLOCKED | No SBOM tool installed in environment |
| Clean Windows 11/10 VM/Sandbox verification | BLOCKED | Host is Windows 10 Home Single Language (no Sandbox/VM) |
| Live NSIS install / upgrade / uninstall / reinstall lifecycle | NOT VERIFIED | Static template review only; not run on host profile |
| Authenticode code signing and verification | NOT VERIFIED | No signing certificate configured |
| Real Whisper / Piper / wake-word model inference & microphone | NOT VERIFIED | No model assets bundled/downloaded; microphone untouched |
| Packaged Ollama end-to-end integration | NOT VERIFIED | External Ollama remains separately installed |

## 11. Remaining risks and exact manual actions required from the user

### Remaining risks

- GPL/FFmpeg (`libx264`/`libx265`), Piper (`GPL-3.0-or-later`), and NVIDIA
  `cudnn64_9.dll` redistribution obligations are unresolved release blockers.
- Missing root-level JARVIS project license.
- Clean-machine DLL/runtime compatibility (without developer Python) is unproven.
- Live NSIS install/upgrade/uninstall/reinstall data-preservation is unproven.
- Underlying frozen-binary hang inside `huggingface_hub.snapshot_download`
  when `local_files_only=True` is avoided for empty caches, but real local
  Whisper model loading in the frozen binary is untested.
- `bootstrap.cjs` hardcodes `jarvis-desktop` for its log directory path.
- No Authenticode signing certificate or signature verification pipeline.

### Exact manual actions required

1. **Clean Windows test:** Run `packaging/dist/backend/jarvis-backend.exe` (and a
   test NSIS installer built to a separate output directory) on a clean Windows
   11 x64 VM or Sandbox without Python installed, verifying startup, health,
   DLL loading, and shutdown.
2. **NSIS lifecycle test:** On that clean VM with temporary test data, execute
   fresh install, upgrade, uninstall, and reinstall; verify SQLite database,
   configuration, and logs under `%APPDATA%\jarvis-desktop` are preserved.
3. **SBOM generation approval:** Approve installing an SBOM tool (e.g.,
   `cyclonedx-bom` or `pip-licenses` in `packaging/.venv`) if you want an
   automated machine-readable SBOM, or generate one in CI.
- **License & legal review:** See the completed technical inventory and
  required owner decisions in
  [MILESTONE_8_PHASE_0D_REPORT.md](./MILESTONE_8_PHASE_0D_REPORT.md) and
  [THIRD_PARTY_LICENSES.md](./packaging/THIRD_PARTY_LICENSES.md). Resolve
  PyAV/FFmpeg GPL codecs (`libx264`/`libx265`), Piper `GPL-3.0-or-later`,
  `cudnn64_9.dll` v9.10.2.21 redistribution terms, and add a root-level
  project `LICENSE`.
5. **Code signing:** Provide an Authenticode signing certificate and integrate
   `signtool` verification before any public release.
6. **Optional rebuild of test `dir` artifact:** Run a separate electron-builder
   `dir` build if you want `frontend/packaging-test-release/` to contain the
   rebuilt `jarvis-backend.exe` (without replacing `frontend/release/`).

## Final status

**PARTIAL.** All automated checks and the Whisper missing-model HTTP timeout fix
pass and are verified. Clean-machine Windows verification, live NSIS lifecycle
verification, SBOM tooling, redistribution license clearance, code signing, and
real voice-model inference remain blocked or unverified. Phase 1 has **not**
been started. Stopping here pending user review and approval.
