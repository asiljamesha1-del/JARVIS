# Milestone 8 Phase 0C — Windows Backend Packaging Assessment

**Result: PARTIAL.** The evidence supports a Windows x64, Python 3.12, PyInstaller one-folder deployment as the leading approach, but no frozen backend or packaged startup was built or tested. Phase 0B remains PARTIAL; workspace authorization and file access must remain disabled.

## Objective and scope

Assess a distributable backend runtime for the existing Electron/FastAPI application. This is a read-only assessment: no application source or runtime configuration was changed, no dependency was installed, no model or user-data directory was inspected, and the existing installer was not rebuilt.

The proposed packaging must preserve the Electron Main Process as the backend process owner, use the existing private inherited communication channel, bind FastAPI to loopback, and keep capabilities out of renderer access and persistent storage. CORS and `Origin` are not authentication. Packaging must not add shell execution or arbitrary model-generated command execution.

## Evidence collected

- The development environment is CPython **3.12.0, 64-bit**. PyInstaller is **not installed** in the project virtual environment. It was not installed for this assessment.
- The installed Electron Builder is **26.18.0**. Its local schema includes root-level `extraResources`; that is the configuration key to use with the current project configuration. The current build config includes `dist/**/*`, `electron/**/*`, and `package.json`, but no backend resource.
- The existing installer is **124,361,020 bytes (about 118.6 MiB)**. The unpacked Electron executable is 250,922,496 bytes. The installer currently contains no FastAPI backend.
- The installed optional voice package directories measured in the project environment total approximately **355 MiB** for the selected set (including CTranslate2, ONNX Runtime, NumPy, SciPy, scikit-learn, PyAV, faster-whisper, and Piper). This is an installed-directory measurement, not a frozen bundle or installer size. It excludes model files and is not a complete dependency closure.
- Runtime package versions observed include FastAPI 0.168.4, Uvicorn 0.58.0, aiosqlite 0.22.1, Pydantic 2.14.4, httpx 0.29.0, faster-whisper 1.2.1, CTranslate2 4.9.4, PyAV 18.1.1, openWakeWord 0.6.0, ONNX Runtime 1.32.0, and Piper TTS 1.9.2.
- `requirements.txt` is unpinned and combines core and optional voice packages. It does not declare a Uvicorn WebSocket extra. The app has a `/wake/listen` WebSocket route; `websockets` 17.4 happens to be installed in this environment, but is not listed in the requirements. A clean runtime dependency lock must explicitly include a compatible WebSocket implementation.
- The source imports `langchain`, `langgraph`, `alembic`, and `sqlalchemy` were not found under `app/`. They are not direct runtime dependencies evidenced by the application source or `requirements.txt`; do not package the whole development virtual environment.
- Default mutable paths currently resolve under the project `data/` directory. Configuration already accepts `JARVIS_DATABASE_PATH`, `JARVIS_STT_MODEL_CACHE_DIR`, `JARVIS_TTS_VOICE_DIR`, and `JARVIS_WAKE_WORD_MODEL_DIR`. Those must be set to per-user locations by the packaged launcher before starting the backend.
- The packaged backend executable expected by the existing Electron backend manager is `resources/backend/jarvis-backend.exe`. It is absent from the current installer.

No isolated packaging proof of concept was run: the required freezer is absent and installing it would introduce a new dependency. No runtime or performance claim is made from the installed development environment.

## Options comparison

| Approach | Python 3.12 / Windows fit | Runtime and native-library handling | Startup, size, upgrade, and security assessment |
|---|---|---|---|
| **PyInstaller one-folder** | Strong candidate. Build on Windows x64 with the same CPython 3.12 ABI as the native wheels. | Freezes the Python interpreter, app and resolved packages into a directory. Hooks/hidden imports and native DLL collection need explicit testing, especially for lazy-loaded voice providers. | No extraction on each launch; easier to inspect and diagnose than one-file. A folder maps naturally to Electron Builder `extraResources` and the backend manager's fixed executable path. Updates replace the immutable backend folder while user data stays separate. **Recommended.** |
| PyInstaller one-file | Technically possible, but poor fit for a long-running child service. | Extracts bundled files to a temporary directory on launch. | Adds cold-start and extraction overhead, complicates model/resource lookup and crash cleanup, and increases exposure to writable temporary-file interference. Do not choose for this backend. |
| Embedded CPython distribution | Official Python 3.12 Windows option; can be shipped app-locally. | The embeddable ZIP is intentionally minimal: no pip, and the application installer must vendor and lay out every package. Python documentation says third-party packages should be treated as part of the application; the Microsoft C runtime is not included. Native wheels and import paths need manual integration. | Provides control over the runtime tree but shifts more packaging and update maintenance to JARVIS. No demonstrated size or startup advantage for this dependency set. Keep as a fallback only if freezer compatibility fails. |
| cx_Freeze standalone folder | Current cx_Freeze 8.8 documents Python 3.11–3.15 support, including 3.12, and uses a PSF-derived license. | Can produce a standalone distribution; native libraries and lazy imports still need a Windows packaging test. | Credible fallback if PyInstaller hooks fail. It does not remove the need to audit DLLs, licenses, or data locations. No proof of concept was run. |
| Nuitka standalone | Supports Windows and Python 3.12, but requires a compatible C compiler toolchain for Windows builds. | Compiled output still needs native dependency and dynamic-import validation. | Adds compiler, build, and troubleshooting complexity without evidence of a JARVIS-specific benefit. Not preferred for the first packaged runtime. |

PyInstaller's one-folder/one-file behavior and redistribution exception are documented in its [operating modes](https://pyinstaller.org/en/stable/operating-mode.html) and [license](https://pyinstaller.org/en/stable/license.html). Python documents the [Windows embeddable distribution](https://docs.python.org/3.12/using/windows.html#the-embeddable-package). See [cx_Freeze](https://cx-freeze.readthedocs.io/en/stable/) and the [Nuitka user manual](https://nuitka.net/user-documentation/user-manual.html) for the alternatives.

## Dependency and asset audit

### Backend runtime

**Core runtime packages evidenced in source/requirements:** FastAPI, Uvicorn, aiosqlite, Pydantic, httpx, python-multipart, and tzdata. The app needs `python-multipart` for multipart voice endpoints. `tzdata` matters on Windows because the application uses `zoneinfo` and IANA time-zone names. `winotify` is Windows-only and is lazily imported for desktop reminder notifications.

**Voice runtime packages currently declared:** faster-whisper, CTranslate2, PyAV, Piper TTS, and openWakeWord. Their numerical/runtime dependencies include NumPy, SciPy, scikit-learn and ONNX Runtime, plus package-specific transitive dependencies. The imports are largely lazy, but packaging only the FastAPI import graph would silently remove voice features. Either include and validate the existing supported providers or explicitly gate each unsupported provider in a separately approved product change; do not present an incomplete runtime as feature-complete.

The app exposes a wake-listening WebSocket, but Uvicorn's WebSocket support is an optional extra. The current environment's `websockets` installation masks the undeclared requirement. Add a pinned compatible implementation (or a pinned Uvicorn extra) to the future runtime lock and test an actual packaged WebSocket handshake.

`requirements.txt` has open-ended version ranges and no lock/hashes. A packaging build must use a clean Python 3.12 x64 environment and a reproducible, reviewed runtime lock rather than copying `.venv`. Keep test/build-only packages separate.

### Native runtime and hardware

- **CTranslate2:** includes native code; its installation documentation describes Windows x86-64 wheels and the Microsoft Visual C++ runtime requirement. CPU inference is the baseline to validate. NVIDIA inference additionally requires compatible CUDA/cuDNN/driver versions; do not bundle CUDA as an unreviewed shortcut. [CTranslate2 installation](https://opennmt.net/CTranslate2/installation.html)
- **PyAV:** Windows wheels include FFmpeg-linked native components. Verify all resulting DLLs and their licenses in the frozen output; do not assume a separately installed FFmpeg. [PyAV installation](https://pyav.org/docs/stable/overview/installation.html)
- **ONNX Runtime and Piper:** package their required native runtime files from the exact Windows wheels and verify them on a clean Windows machine. [Piper project](https://github.com/OHF-Voice/piper1-gpl)
- **SQLite:** the Python runtime's SQLite extension and DLLs must be present and exercised with the app's configured database path.
- The host's CPU/RAM/GPU and real-time voice performance were not inventoried or measured. No throughput or latency claim is made. Establish the supported hardware floor with cold-start, model-load, transcription, synthesis, and memory tests on an agreed Windows 11 x64 test machine.
- Use Microsoft's [supported Visual C++ Redistributable guidance](https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist) to determine installation/runtime handling after DLL inspection. Do not assume every Windows 11 host already has the required runtime.

### Model assets and licensing

Do not package any current user data or downloaded model assets. Whisper model weights are separate from faster-whisper's MIT-licensed code; review the exact model card/license and source before enabling or bundling a model. Piper voices also have per-voice model licenses and provenance separate from the Piper runtime. Keep model downloads local, explicit, and under the per-user data directory.

The Piper runtime project is GPL-licensed; review redistribution and corresponding-source obligations for the exact version before shipping it. openWakeWord's runtime code is Apache-2.0, but the pretrained Hey JARVIS weights are CC BY-NC-SA 4.0 and are not suitable to bundle for this project. Do not include those weights. The custom wake-word model remains deferred; wake-word readiness must continue to report unavailable until a separately reviewed model is installed and validated.

Generate a versioned third-party license/SBOM manifest from the locked build environment, including transitive Python packages and native libraries. Review FFmpeg build configuration and each model/voice license independently; a library's license does not grant rights to its model assets.

### Never bundle

- `.env`, credentials, bootstrap capabilities, tokens, or developer environment variables.
- SQLite databases, user state, logs, audio recordings, temporary uploads, or any contents of `data/`.
- Whisper/Piper/openWakeWord model caches, voice files, custom training samples, or Hugging Face caches.
- Workspaces, project files, `.venv`, test data, build caches, or development tools.
- Ollama or Ollama model weights. Ollama remains a separately installed local service at the configured loopback URL; it is not a cloud dependency and is not part of this installer.

## Recommended architecture

1. **Build artifact:** produce a PyInstaller one-folder backend on Windows x64 using Python 3.12 and a clean, hash-locked runtime environment. The folder contains `jarvis-backend.exe`, its Python runtime and required DLLs. Keep the backend console-enabled because the existing private bootstrap protocol uses inherited standard streams.
2. **Electron installation:** copy the complete frozen folder outside `app.asar` to `resources/backend/` using Electron Builder 26.18.0's supported root-level `extraResources` configuration. Preserve the current `appId`, NSIS target, Electron fuses, context isolation, sandbox, and renderer Node restrictions. The main process continues to spawn only the fixed executable path through the existing backend manager.
3. **Immutable versus mutable files:** keep executable code and shipped notices under `resources/backend/`. Before spawning, Electron Main sets the existing path settings to directories below `app.getPath('userData')`:
   - `JARVIS_DATABASE_PATH`
   - `JARVIS_STT_MODEL_CACHE_DIR`
   - `JARVIS_TTS_VOICE_DIR`
   - `JARVIS_WAKE_WORD_MODEL_DIR`
   
   The exact directory layout and database migration must be implemented and tested before release. Keep logs under a private per-user app-data log directory; no `JARVIS_LOG_DIR` setting was observed in current configuration, so logging-path integration must be specified rather than assumed. Never put mutable files beside the installed executable.
4. **Startup and lifecycle:** retain the existing Main Process-owned child lifecycle, inherited private bootstrap channel, readiness/health handshake, loopback-only binding, crash handling and graceful shutdown. Do not put a capability in renderer memory, URL, `.env`, SQLite, or logs. On startup failure, report an explicit diagnostic and do not expose workspace operations.
5. **External services:** Ollama remains independently installed and local. Do not package its server or model. STT/TTS/wake-word model assets remain separately managed per-user assets and require individual source/license validation. No model weights are included in the installer.
6. **Updates and data preservation:** replace versioned executable resources with the app update; preserve app-user-data across app upgrades. Perform schema migrations with a tested backup/rollback path. Do not let an installer cleanup step remove user databases or model directories. Test uninstall behavior explicitly and disclose any user-data deletion policy.
7. **Signing and integrity:** Authenticode-sign the backend executable and installer with a protected signing key outside the repository/installer. Retain upstream notices and verify the signed files and packaged hashes before release. Use Microsoft's [SignTool documentation](https://learn.microsoft.com/windows-hardware/drivers/devtest/signtool) for signing/verification procedures. Signing and fixed-path spawning do not defeat malware running as the same user; retain that residual risk.

Electron Builder's [application contents documentation](https://www.electron.build/docs/contents#extraresources) describes `extraResources` as copying runtime binaries outside ASAR into `resources/`. The installed 26.18.0 schema was also inspected locally and contains the root-level `extraResources` setting.

## Estimated installer impact

The measured baseline installer is **118.6 MiB**. The selected optional voice-package directories already occupy about **355 MiB uncompressed** in the current development environment, before the frozen Python runtime, full transitive closure, license notices, or packaging overhead. That measurement is not directly convertible to compressed NSIS size.

For planning only, budget approximately **+200–400 MiB** of installer size for a complete CPU voice-capable backend and dependencies, yielding a rough **320–520 MiB total installer**. This is an unverified envelope, not a measured result; native libraries may compress poorly. Model weights and Ollama are excluded and could add substantially more disk usage after installation. Measure actual one-folder size, compressed installer size, extraction time, cold/warm startup, and memory use in the first approved packaging proof of concept before accepting this budget.

## Required implementation and validation sequence

1. Obtain approval for the runtime packaging dependency/tool and packaging implementation. Do not install PyInstaller or another freezer before approval.
2. Create a separately locked Python 3.12 x64 runtime dependency set. Add the missing WebSocket implementation, validate all license metadata and redistribute notices, and exclude test/development dependencies.
3. Add a Windows-only PyInstaller one-folder spec for the existing backend bootstrap entry point. Explicitly collect lazy providers, zone data, SQLite, WebSocket support and native DLLs. Do not include `.env`, `data/`, models, databases, logs or workspaces.
4. Build from a clean Windows 11 x64 environment and inspect the output for unexpected files, unresolved imports, missing DLLs and GPL/FFmpeg obligations. Record hashes, SBOM and notices.
5. Wire only the generated folder into Electron Builder `extraResources`, then inspect the unpacked installer to prove the exact `resources/backend/jarvis-backend.exe` path and all companion files are present.
6. Validate the backend on a clean Windows 11 x64 VM without a system Python installation. Test backend startup, health, shutdown, crash handling, port reuse, loopback-only binding, and absence of capabilities/secrets from logs and persistent stores.
7. Use temporary app-user-data to test SQLite create/read/restart/migration/backup/rollback and upgrade preservation. Never point tests at a real user database.
8. Exercise each supported API and provider. Test the wake WebSocket with an actual client handshake; load and infer using approved/licensed local sample assets. Label mocked tests separately from real inference. Do not claim physical microphone readiness without a separately permitted microphone test.
9. Test offline startup and missing Ollama/model behavior, explicit diagnostics, CPU-only fallback, and the supported GPU configuration if one is claimed.
10. Measure installer/unpacked size, cold/warm backend readiness, and memory on the agreed minimum hardware. Verify signatures, notices, and that no workspace APIs or file access have been enabled.
11. Rebuild the release installer only after these gates pass. This assessment did not rebuild it.

### Minimum acceptance tests before considering the packaging strategy validated

- Clean install launches the packaged backend without a separately installed Python interpreter; the health endpoint becomes ready within a measured, agreed timeout.
- The child binds only to `127.0.0.1`; wrong origin is not treated as authentication; the inherited bootstrap capability remains process-memory-only, narrowly scoped, expires/revokes, and is never observable in renderer state, URLs, logs, SQLite, or `.env`.
- Renderer IPC remains narrow; no generic HTTP/filesystem/shell capability is introduced. Existing Electron security settings and current Chat, Voice, Tasks, Reminders and History APIs remain functional.
- Missing, invalid, expired, revoked, replayed, or incorrectly scoped authorization fails closed. Workspace endpoints remain unavailable.
- Forced backend crash produces an explicit failure and a controlled restart or shutdown; normal Electron exit stops the child without orphaning it.
- SQLite persists across restart and app upgrade in temporary user data; migration failure preserves a recoverable backup. Installer update does not overwrite mutable user data.
- All declared voice providers import/load from packaged resources; a WebSocket client can connect; local sample inference works where licensed model assets are present. Missing models produce an accurate not-installed state.
- Native dependency checks on clean Windows pass; no missing VC runtime/DLL, accidental system-Python dependency, or unsigned/unexpected executable is present.
- License/SBOM review is complete for the exact built output. The package contains no secrets, personal data, databases, logs, recordings, user models, restricted Hey JARVIS weights, or Ollama assets.

## Risks and limitations

- **Not yet demonstrated:** frozen build, packaged backend startup, health handshake, WebSocket support, native DLL resolution, updater behavior, installer size estimate, and inference from packaged libraries.
- **Undeclared WebSocket dependency:** `websockets` exists in the development environment but is absent from `requirements.txt`; a clean install may not support the wake-word WebSocket endpoint until fixed in an approved runtime dependency change.
- **Licensing:** Piper's GPL runtime, FFmpeg-linked PyAV artifacts, transitive package licenses, and each voice/model license need a release-specific review. Packaging-tool exceptions do not waive dependencies' license obligations.
- **Data migration:** current defaults are repository-relative; failing to redirect all mutable paths risks writing below an installation/resource directory and losing data during upgrades.
- **Hardware variability:** CPU STT latency and memory depend on model choice; GPU behavior depends on CUDA/cuDNN/driver combinations. This machine's detailed hardware and minimum supported device have not been established.
- **Same-user malware:** an attacker running as the logged-in user may inspect/replace files accessible to that account, inject into processes, or interfere with local IPC. Authenticode, loopback binding, and capability secrecy reduce risks but do not provide isolation from that attacker.
- **Model readiness:** the restricted pretrained Hey JARVIS model is not bundled; custom wake-word model training remains deferred. A packaged runtime does not make wake-word inference ready by itself.
- **External-service availability:** Ollama is not packaged. Missing service/model must remain a visible degraded state and must not cause a false “AI connected” result.

## Final status

**PARTIAL — assessment recommendation established; packaging proof and acceptance validation remain outstanding.** The recommended first implementation is a PyInstaller one-folder backend packaged as Electron Builder `extraResources`, with all mutable state redirected to Electron user data and Ollama/model assets kept external. The existing installer does not contain a backend, and no claim is made that packaged startup works. Phase 0B remains PARTIAL; workspace access and Phase 1 remain blocked pending review and approval.

No source code, application configuration, dependencies, model assets, or installer were changed. Stop here for approval before implementation.
