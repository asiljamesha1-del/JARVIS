# Milestone 8 Phase 0D — Open-Source Distribution & Licensing Remediation Plan

**Status: PLANNING ONLY — awaiting owner approval.** No dependencies were
installed, no models were downloaded, Piper/FFmpeg/cuDNN were not modified, no
`LICENSE` file was created, no installer was rebuilt, and Phase 1 has not
started. Workspace access and patch application remain disabled.

This plan is based on verified Phase 0C/0D evidence and the stated long-term
direction for PROJECT JARVIS:

1. Personal local use.
2. Public open-source development and GitHub distribution.
3. Future Windows desktop application distribution.

> **Disclaimer:** This is a technical engineering and packaging plan, not legal
> advice. Verify final distribution terms with qualified counsel before any
> public binary release.

---

## A. Project Licensing Strategy (JARVIS-Owned Source Code)

### Apache-2.0 vs. MIT

| Aspect | Apache-2.0 (Recommended to Evaluate) | MIT |
|---|---|---|
| Open-source compatibility | Permissive; compatible with public GitHub development and commercial forks | Permissive; compatible with public GitHub development and commercial forks |
| Explicit patent grant | **Yes** (Section 3 grants patent license from contributors; terminates on patent litigation) | No explicit patent grant (only implied) |
| Trademark protection | **Yes** (Section 6 explicitly excludes trademark rights) | No explicit trademark clause |
| Modification notices | Requires stating significant changes made to modified files | Only requires keeping copyright/license notice |
| NOTICE file support | Formal `NOTICE` propagation requirement | Informal (keep copyright notice) |
| GPL-3.0 compatibility | Compatible with GPL-3.0-or-later | Compatible with GPL-2.0+ and GPL-3.0+ |
| GPL-2.0-only compatibility | **Incompatible** with GPL-2.0-only (not an issue if GPL-2.0+ / LGPL-2.1+ / removed) | Compatible with GPL-2.0-only |

**Recommendation:** Evaluate **Apache-2.0** for JARVIS-owned source code
because of its explicit patent grant, trademark boundary, and `NOTICE` file
support for future desktop releases. Keep all third-party dependency licenses
separate in `packaging/THIRD_PARTY_LICENSES.md` and `THIRD_PARTY_NOTICES` —
Apache-2.0 applies only to JARVIS-owned code, not third-party packages.

### Required Owner Input (Do Not Invent)

- Confirm exact license choice: `Apache-2.0` vs `MIT` (or another license).
- Confirm exact copyright-holder string (e.g., legal name or project entity)
  and copyright year range.
- Confirm whether all existing code was authored solely by the owner or
  includes third-party/AI-assisted/contributor code requiring attribution.

No `LICENSE` file has been created.

---

## B. Piper TTS as an Optional External Provider

### Current Coupling (Verified in Source)

- `app/voice/protocols.py` defines an engine-agnostic `TextToSpeechProvider`
  protocol (`async def synthesize(text, *, language=None, voice=None) -> SynthesizedAudio` and `def status() -> dict[str, object]`).
- `app/voice/providers/__init__.py` constructs `PiperProvider` when
  `settings.tts_provider == "piper"`, mapping all four languages:
  - `en`: `settings.tts_voice` (`en_US-joe-medium`)
  - `ta`: `settings.tts_voice_tamil` (`ta_IN-google-medium`)
  - `hi`: `settings.tts_voice_hindi` (`hi_IN-rohan-medium`)
  - `ur`: `settings.tts_voice_urdu` (`ur_PK-fasih-medium`)
- `app/voice/providers/piper.py` currently imports `piper_tts.PiperVoice`
  **in-process**, which forces `piper-tts==1.9.2` (`GPL-3.0-or-later`) and
  `espeak-ng-data` into the packaged backend bundle.

### Proposed External-Provider Architecture

Preserve the existing `TextToSpeechProvider` interface and language map while
decoupling Piper out of the packaged JARVIS bundle:

1. **Public Release Build (No Bundled Piper):**
   - Remove `piper-tts` and `espeak-ng-data` from the release lock and
     `packaging/jarvis_backend.spec`.
   - Ship a new `ExternalPiperProvider` (or mode inside `PiperProvider`) that
     invokes a **user-installed** `piper.exe` binary only via explicit
     configuration (`JARVIS_PIPER_EXECUTABLE`), with:
     - `shell=False` and fixed argument array (no shell interpolation).
     - Strict canonical path validation (must be an existing file configured by
       the user or discovered on explicit configured path; reject arbitrary
       renderer-supplied executable paths).
     - Text passed over `stdin` (never as command-line arguments), bounded
       execution timeout, output read to memory/temp WAV validated with `wave`.
     - Zero automatic downloads of `piper.exe` or voice models.
2. **Voice Support Preservation (`en`, `ta`, `hi`, `ur`):**
   - Keep `SUPPORTED_LANGUAGES`, `normalize_language()`, and
     `detect_response_language()` unchanged.
   - Keep `JARVIS_TTS_VOICE_DIR`, `JARVIS_TTS_VOICE`, `JARVIS_TTS_VOICE_TAMIL`,
     `JARVIS_TTS_VOICE_HINDI`, and `JARVIS_TTS_VOICE_URDU` unchanged.
   - Users install compatible `.onnx` + `.onnx.json` voice pairs into
     `<Electron userData>/voices/piper/` after reviewing each voice's own
     model card and license.
   - Missing binary or missing voice returns accurate unavailable status
     (`engine_installed: false` / `available: false`) without crashing chat,
     tasks, reminders, or STT.
3. **Windows Installation & Configuration Requirements:**
   - Optional external Piper release installed by the user into a folder of
     their choice; path set via `JARVIS_PIPER_EXECUTABLE` (or future Settings
     config once approved).
   - No admin privileges required; no bundling into `resources/backend/`.

> **Legal note:** Legal counsel should confirm that documenting/invoking a
> separately user-installed external GPL executable via stdin/stdout qualifies
> as "mere aggregation" / independent execution rather than a derivative work.

---

## C. PyAV / FFmpeg LGPL-Compatible Configuration

### Verified Current Usage

- `app/voice/audio.py` (line 84) is the **only** direct `import av` in `app/`.
  It validates uploaded audio (`wav`, `flac`, `ogg`, `webm`, `m4a`, `mp3`,
  `aac`) and checks duration.
- `faster-whisper` also imports PyAV transitively for audio decoding.
- **Neither JARVIS nor `faster-whisper` uses `libx264` or `libx265` video
  encoders.** Those GPL-2.0+ libraries (`~24.7 MiB` combined) are only present
  because the standard PyPI `av==18.1.1` binary wheel bundles a GPL-enabled
  FFmpeg build.

### Proposed Remediation Options

1. **Option C1 — LGPL-only FFmpeg + PyAV wheel (Recommended to Evaluate):**
   - Build (or source a verified) FFmpeg compiled **without** `--enable-gpl`,
     `--enable-nonfree`, `libx264`, or `libx265`, keeping LGPL-2.1+ audio
     demuxers/decoders (`wav`, `flac`, `ogg`, `opus`, `mp3`, `aac`, `matroska`/
     `webm`, `mov`/`m4a`).
   - Build/pin `av` against that LGPL-only FFmpeg in the release lock.
   - Ship the exact FFmpeg LGPL-2.1+ license text, build configuration flags,
     source offer/link, and keep DLLs dynamically linked under
     `resources/backend/_internal/av.libs/` so users can relink them.
   - Preserves 100% of existing audio format support and `faster-whisper`
     compatibility.
2. **Option C2 — Remove PyAV only after replacing `faster-whisper` decoding:**
   - Higher complexity; requires changing both `app/voice/audio.py` and
     `faster-whisper`'s decoding path. Not recommended unless Option C1 is
     impractical in CI.

**Note:** Verify that removing `libx264`/`libx265` does not break any test in
`tests/test_voice_services.py` or `tests/test_voice_api.py`.

---

## D. CPU-Only Packaged Inference (Without Bundled NVIDIA cuDNN)

### Current State

- `ctranslate2==4.9.4` Windows wheel bundles `cudnn64_9.dll` (v`9.10.2.21`,
  266,288 bytes) with **zero** NVIDIA license/notice files in the wheel's
  `dist-info`.
- `ctranslate2/libiomp5md.dll` (Intel OpenMP v`5.0`, 1,614,192 bytes) is also
  bundled and requires notice review.
- **Ollama is already completely independent** (runs as a separate local
  service over loopback HTTP; not bundled in the installer or Python venv).

### Proposed Configuration

1. **Development Environment (Unchanged):**
   - Keep existing GPU/CUDA support in developer `.venv` untouched.
   - No GPU libraries removed from dev environments.
2. **Public Packaged Release (CPU-Only Baseline):**
   - Electron Main sets `JARVIS_STT_DEVICE=cpu` and
     `JARVIS_STT_COMPUTE_TYPE=int8` for the CPU-only release build.
   - PyInstaller release spec excludes `cudnn64_9.dll` from `binaries` (after
     confirming CPU-only `ctranslate2` + `faster-whisper` loads and runs
     without attempting to load `cudnn64_9.dll`).
   - Also bundle `ctranslate2` MIT notice and verified Intel OpenMP
     (`libiomp5md.dll`) notice.
3. **Optional Future GPU Acceleration:**
   - Users wishing GPU Whisper acceleration can install a separate optional GPU
     add-on/build (subject to NVIDIA cuDNN redistribution review) or run
     JARVIS from source.
   - Local Ollama GPU acceleration remains completely unaffected and managed
     independently by the user's Ollama installation.

---

## E. Development vs. Public-Release Distribution Architecture

| Dimension | Development Configuration | Public-Release Packaged Configuration |
|---|---|---|
| Python environment | `.venv` (developer-managed; GPU/CUDA allowed) | Clean build venv (`requirements-core.lock` + `requirements-voice-release.lock`, no `piper-tts`, LGPL PyAV, CPU-only baseline) |
| TTS (Piper) | Optional in-process `piper-tts` or external binary | **Optional external user-installed `piper.exe`** (`JARVIS_PIPER_EXECUTABLE`) — not bundled |
| STT (Whisper) | `faster-whisper` (`auto` device, local or explicit download) | `faster-whisper` (`cpu`/`int8`, `JARVIS_STT_LOCAL_FILES_ONLY=true`, no bundled weights) |
| Audio decode (PyAV/FFmpeg) | Standard PyPI `av` (not redistributed) | LGPL-only FFmpeg/PyAV build (no `libx264`/`libx265`) with notices & source reference |
| NVIDIA cuDNN | Allowed locally for dev | Excluded from packaged bundle |
| Ollama | External local service (`OLLAMA_URL`) | External local service (`OLLAMA_URL`) — never bundled |
| Wake word | `openwakeword` runtime only (no restricted models) | `openwakeword` runtime only (no restricted models) |
| User data & logs | Repo `data/` (overridable via env vars) | `%APPDATA%\jarvis-desktop\` (`data/`, `models/`, `voices/`, `logs/`) — preserved on upgrade and default uninstall |
| SBOM & notices | Manual lock review | Automated CycloneDX/SPDX SBOM + bundled `THIRD_PARTY_NOTICES/` in `resources/backend/licenses/` |

### Windows Installation & Data Preservation Requirements

- Supported target: Windows 10/11 x64 (clean-machine VM verification still
  required prior to release).
- Separate immutable app files (`<InstallDir>\resources\backend\`) from mutable
  user state (`%APPDATA%\jarvis-desktop\`).
- Keep `deleteAppDataOnUninstall` set to `false` by default so upgrades,
  reinstalls, and default uninstalls preserve SQLite data, configuration,
  logs, and user-installed models.
- Align `frontend/electron/bootstrap.cjs` log path with `app.getPath('userData')`
  if the package `name` ever changes.
- Authenticode-sign executables and installers before public release.

---

## F. Required Source & Dependency Changes (For Future Implementation)

*Not implemented in this planning task.*

| File / Area | Planned Change |
|---|---|
| `LICENSE` (root) | Add owner-approved license (e.g., Apache-2.0) and copyright header |
| `NOTICE` (root) | Add project attribution notice (if Apache-2.0 selected) |
| `app/core/config.py` | Add `JARVIS_PIPER_EXECUTABLE` (optional path) and optional `JARVIS_TTS_MODE` (`external` / `in-process`) |
| `app/voice/providers/piper.py` | Add external subprocess adapter preserving `TextToSpeechProvider`, `shell=False`, stdin text, canonical path validation, timeout, and WAV validation |
| `app/voice/providers/__init__.py` | Select external vs. in-process Piper based on settings; return clear unavailable status when absent |
| `packaging/requirements-voice.lock` | Split into dev/full vs. release lock (drop `piper-tts`, pin LGPL `av` wheel) |
| `packaging/jarvis_backend.spec` | Exclude `piper_tts`, `espeak-ng-data`, and `cudnn64_9.dll` in release profile; bundle `THIRD_PARTY_NOTICES` and package `LICENSE`/`ThirdPartyNotices.txt` files |
| `frontend/electron/backendManager.cjs` | Inject `JARVIS_STT_DEVICE=cpu` and `JARVIS_STT_COMPUTE_TYPE=int8` in CPU-only release builds |
| CI / Release script | Add approved SBOM generator (CycloneDX or SPDX) emitting `sbom.json` for every release build |

---

## G. Planned Testing Strategy (Once Approved)

1. **External Piper tests (mocked & optional live):** Missing executable →
   accurate unavailable status; valid executable → stdin-only invocation,
   `shell=False`, timeout enforcement, empty/corrupt WAV rejection, path
   validation rejection, `en`/`ta`/`hi`/`ur` voice selection preserved.
2. **LGPL PyAV/FFmpeg checks:** Confirm `av.codecs_available` excludes
   `libx264`/`libx265`; verify `wav`, `flac`, `ogg`, `webm`, `m4a`, `mp3`,
   `aac` validation in `app/voice/audio.py` and corrupt-audio `422` response.
3. **CPU-only backend checks:** Verify `cudnn64_9.dll` absent from
   `packaging/dist/backend/`; verify startup, health, SQLite persistence,
   missing-model `503` (`< 10s`), and Ollama independence.
4. **License/SBOM checks:** Verify CycloneDX/SPDX SBOM matches lockfile,
   zero GPL/restricted binaries bundled in release profile, all required
   notices present inside `resources/backend/licenses/`.
5. **Clean-machine & NSIS lifecycle:** Test on a clean Windows 11 x64 VM
   without Python installed (fresh install, upgrade, uninstall, reinstall,
   data/config/log preservation).
6. **Security regression:** Re-run full backend `pytest`, `compileall`,
   frontend `vitest`, `lint`, `build`, and Electron bootstrap/IPC checks.

---

## H. Risks

| Risk | Mitigation |
|---|---|
| External Piper invocation could still attract GPL interpretation | Confirm with legal counsel; keep strictly separate user-installed binary with no bundling or auto-download |
| Building LGPL PyAV/FFmpeg on Windows adds CI complexity | Pin prebuilt verified LGPL wheel or isolate Windows FFmpeg build step with recorded configure flags |
| Removing `cudnn64_9.dll` could affect `ctranslate2.dll` load on Windows | Test explicitly in a clean Windows VM with `dumpbin`/loader checks before shipping |
| `libiomp5md.dll` & MS VC++/UCRT notice compliance | Verify exact Intel OpenMP and Microsoft Visual C++ Redistributable terms and ship notices |
| Users without Piper/Whisper models see unavailable voice features | Present clear, accurate local-only setup instructions without breaking chat/tasks/reminders |
| Same-user malware / local process threat model | Document limitation; keep Electron Main ownership, loopback binding, and capability security unchanged |

---

## I. Decisions Requiring Owner Approval

Before starting any remediation implementation, please confirm:

1. **Root Project License:** Approve `Apache-2.0` (or `MIT`) and provide the
   exact copyright-holder name and year(s) for `LICENSE` / `NOTICE`.
2. **Piper Strategy:** Approve decoupling Piper into an optional external
   user-installed executable (`JARVIS_PIPER_EXECUTABLE`) for public releases
   while keeping `en`, `ta`, `hi`, and `ur` voice config intact.
3. **FFmpeg / PyAV Strategy:** Approve pursuing an LGPL-only FFmpeg/PyAV build
   (without `libx264`/`libx265`) for public releases.
4. **cuDNN / CPU-Only Strategy:** Approve excluding `cudnn64_9.dll` from the
   packaged CPU-only release build while preserving GPU support in development
   and keeping Ollama independent.
5. **SBOM Tool Installation:** Approve which tool to install (e.g.,
   `cyclonedx-bom` or `pip-licenses`) and where (`packaging/.venv` or CI only).
6. **Clean Windows VM:** Confirm availability of a clean Windows 10/11 Pro/VM
   environment for clean-machine DLL and NSIS lifecycle verification.

**Stopping here and waiting for your approval. Phase 1 has not been started.**
