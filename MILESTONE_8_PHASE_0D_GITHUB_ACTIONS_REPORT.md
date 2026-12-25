# Milestone 8 Phase 0D — GitHub Actions Windows CI Report (LGPL PyAV)

**Status: BLOCKED (cannot trigger workflow from this workspace).** The isolated
Windows x64 GitHub Actions workflow `.github/workflows/lgpl-pyav-build.yml` has
been prepared and reviewed, but could **not** be triggered because this
workspace has no Git repository/GitHub remote, no `gh` CLI installed, and no
verified `ffmpeg_sha256` / `pyav_sha256` inputs supplied. Nothing was installed
locally, no source archives were downloaded, no local build was attempted,
Piper/cuDNN/PyAV/FFmpeg were untouched, no `LICENSE`/`NOTICE` file was created,
no release was published, and Phase 1 has not been started.

---

## 1. CI Feasibility Summary

| Factor | Finding |
|---|---|
| Runner | `windows-latest` (Windows Server x64) provides MSVC Build Tools, PowerShell (`pwsh`), and supports `msys2/setup-msys2@v2` |
| MSYS2 MinGW64 | Installs `mingw-w64-x86_64-gcc`, `pkg-config`, `nasm`, `zlib`, `binutils`, `make`, `diffutils`, `tar`, `xz` cleanly without local host changes |
| CPython 3.12 | Pinned via `actions/setup-python@v5` (`python-version: "3.12"`, `architecture: "x64"`) |
| Build duration | Minimal audio-only FFmpeg (`--disable-everything`) + PyAV typically builds within `timeout-minutes: 90` |
| Artifact size | Minimal 4-library FFmpeg DLLs + PyAV wheel + logs are well below GitHub Actions artifact limits |

### Script Compatibility Review & Fix Applied

- **`packaging/lgpl_build/build_ffmpeg_lgpl.sh`:** Compatible with MSYS2
  MinGW64; confirmed `mingw-w64-x86_64-zlib` is required for `--enable-zlib`
  and added to the workflow's MSYS2 install list.
- **`packaging/lgpl_build/audit_pyav_lgpl.py`:** Enhanced with optional
  `--dll-dir` and fail-closed checks when `av._core.library_meta` is empty or
  no DLLs exist in the target directory (ensuring PE import verification runs
  against `C:\jarvis-lgpl-ffmpeg\bin` before wheel bundling).
- **`packaging/lgpl_build/verify_audio_formats.py`:** Compatible as-is;
  verifies WAV decode, `AudioResampler`, and all 7 container formats (`wav`,
  `flac`, `ogg`, `webm`, `mov`, `mp3`, `aac`).
- **Workflow review fixes applied to `.github/workflows/lgpl-pyav-build.yml`:**
  - Converted Windows `$LOG_DIR` via `cygpath -u "$LOG_DIR"` inside the MSYS2
    bash step so `tee` writes logs cleanly without backslash issues.
  - Deduplicated `pip install` commands in the isolated Python 3.12 build venv
    (installing `numpy` and build tools once, and `faster-whisper==1.2.1
    --no-deps` solely for `import faster_whisper.audio`).

---

## 2. Workflow Design (`.github/workflows/lgpl-pyav-build.yml`)

- **Trigger:** `workflow_dispatch` only (never runs on untrusted PRs).
- **Inputs (all required):**
  - `ffmpeg_version` (default `8.0.1`)
  - `ffmpeg_sha256` (verified 64-char hex digest — fails closed if missing/invalid)
  - `pyav_version` (default `18.1.1`)
  - `pyav_sha256` (verified 64-char hex digest — fails closed if missing/invalid)
- **Permissions:** `contents: read` only; `persist-credentials: false`.
- **Pipeline:**
  1. Validate SHA-256 input format (fail closed).
  2. Download official FFmpeg and PyAV source tarballs and verify exact SHA-256.
  3. Record source URLs, versions, and verified hashes in `source-provenance.txt`.
  4. Build minimal LGPL-2.1+ FFmpeg via `packaging/lgpl_build/build_ffmpeg_lgpl.sh`.
  5. Build PyAV wheel in an isolated CPython 3.12 venv.
  6. Run `audit_pyav_lgpl.py --dll-dir C:\jarvis-lgpl-ffmpeg\bin`.
  7. Run `verify_audio_formats.py` and `import faster_whisper.audio`.
  8. Record SHA-256 hashes of produced wheel and DLLs.
  9. Upload artifacts (`retention-days: 30`) **only** after all audits pass.

---

## 3. Security Controls

- Zero GitHub secrets used or exposed.
- No PR trigger — untrusted PR scripts cannot execute.
- Least-privilege `GITHUB_TOKEN` (`contents: read`).
- No automatic GitHub Releases or package publishing.
- Strict fail-closed SHA-256 verification on both source archives.
- Strict fail-closed GPL/nonfree check on configure flags, codecs, DLL names,
  and PE import tables.
- Complete build provenance (`source-provenance.txt`, `artifact-hashes.txt`,
  build/audit logs) retained with every artifact.

---

## 4. Limitations & Pre-Trigger Checklist

1. **Verified SHA-256 digests required:** You must obtain and supply the real
   official SHA-256 digests for `ffmpeg-<version>.tar.xz` and PyAV
   `v<version>.tar.gz` when dispatching the workflow (no fabricated hashes were
   hardcoded).
2. **MSVC/MinGW ABI note:** First CI run should verify whether PyAV `setup.py`
   links cleanly against MSYS2-built FFmpeg DLLs/headers or requires generating
   `.lib` import libraries or skipping unused extensions (`avdevice`/`avfilter`/
   `swscale`).
3. **Not yet executed:** Workflow has not been pushed or triggered yet.
4. **Legal review:** Even after CI passes, review final LGPL-2.1+ compliance,
   dynamic DLL packaging, and source-availability obligations before
   distributing binaries.

## 5. Trigger Attempt Result (2026-12-25)

**Status: BLOCKED** — workflow was **not** triggered; no run URL, commit SHA,
artifact, or CI build log exists.

Exact blockers verified in this workspace:

1. **Not a Git repository:** `git status -s`, `git remote -v`, and
   `git rev-parse HEAD` all returned `fatal: not a git repository (or any of
   the parent directories): .git`.
2. **GitHub CLI absent:** `gh` is not installed on `PATH`.
3. **Required SHA-256 inputs missing:** `ffmpeg_sha256` and `pyav_sha256` were
   not supplied; the workflow intentionally fails closed without valid 64-char
   hex digests.

### Exact Manual Steps to Run the Workflow

1. Initialize/push the repository to your target GitHub repository (including
   `.github/workflows/lgpl-pyav-build.yml` and `packaging/lgpl_build/`).
2. Obtain verified official SHA-256 digests for:
   - `ffmpeg-<version>.tar.xz` (default `8.0.1`)
   - `PyAV` source tarball `v<version>.tar.gz` (default `18.1.1`)
3. Open **Actions → Build LGPL-Only PyAV Wheel (Windows x64) → Run workflow**
   on GitHub and supply `ffmpeg_version`, `ffmpeg_sha256`, `pyav_version`, and
   `pyav_sha256`.
4. After completion, inspect `lgpl-pyav-windows-x64-py312` logs (`ffmpeg-build.log`,
   `pyav-build.log`, `lgpl-audit.log`, `audio-verify.log`,
   `source-provenance.txt`, `artifact-hashes.txt`).

**Stopping here and waiting for your action/approval.**
