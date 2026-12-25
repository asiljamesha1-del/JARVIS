# Milestone 8 Phase 0D — Isolated LGPL-Only PyAV Build Report

**Status: BLOCKED (Windows native build toolchains not installed on this host).**
No existing JARVIS virtual environment (`.venv` or `packaging/.venv`) was
modified, no PyAV/FFmpeg binaries were overwritten, Piper and cuDNN were
untouched, no `LICENSE`/`NOTICE` file was created, no production installer was
rebuilt, no public-release lockfile was created, and Phase 1 has not started.

---

## 1. Host Environment Check (Phase A)

| Tool / Prerequisite | Checked Path / Command | Status |
|---|---|---|
| MSYS2 bash | `C:\msys64\usr\bin\bash.exe` | **MISSING** |
| MinGW64 GCC | `C:\msys64\mingw64\bin\gcc.exe` | **MISSING** |
| `gcc` / `clang` / `cl` | `PATH` | **MISSING** |
| `make` / `mingw32-make` | `PATH` | **MISSING** |
| `nasm` / `yasm` | `PATH` | **MISSING** |
| `pkg-config` | `PATH` | **MISSING** |
| `cython` / `wheel` | `PATH` | **MISSING** |
| Visual Studio Build Tools (`vswhere.exe`) | `%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe` | **MISSING** |
| `git` | `C:\Program Files\Git\cmd\git.exe` | Present |
| Git Bash | `C:\Program Files\Git\bin\bash.exe` | Present (no MinGW compiler) |
| Default `python` on `PATH` | `C:\Program Files\Python314\python.exe` | Present (CPython 3.14; JARVIS uses CPython 3.12) |

Because neither MSYS2/MinGW64 nor Visual Studio Build Tools are installed on
this host, compiling FFmpeg and PyAV from source is **blocked** here. No
system-wide build tools or unverified third-party wheels were installed.

---

## 2. Isolated Build Workspace Created (`packaging/lgpl_build/`)

- `packaging/lgpl_build/README.md` — Prerequisites, layout, and blocker notes.
- `packaging/lgpl_build/build_ffmpeg_lgpl.sh` — Reproducible MSYS2 MinGW64
  FFmpeg build script configured with `--disable-gpl --disable-nonfree
  --disable-version3 --disable-everything` and audio-only demuxers/decoders
  (`wav`, `flac`, `ogg`, `matroska`, `mov`, `mp3`, `aac`).
- `packaging/lgpl_build/audit_pyav_lgpl.py` — Automated Phase D gate script
  checking `av._core.library_meta`, `av.codecs_available`, and `pefile` PE
  import tables across every DLL in `av.libs/`.
- `packaging/lgpl_build/verify_audio_formats.py` — Automated Phase E check for
  WAV decoding, `AudioResampler`, and container availability (`wav`, `flac`,
  `ogg`, `webm`, `mov`, `mp3`, `aac`).

---

## 3. Baseline Audit Run (Expected Failure on Current `av==18.1.1`)

Running `audit_pyav_lgpl.py` against the existing `packaging/.venv` (`av==18.1.1`)
confirms the gate catches every GPL/non-LGPL issue:

- Forbidden configure flags detected: `--enable-version3`, `--enable-libx264`,
  `--enable-libx265`, `--enable-libmp3lame`, `--enable-nvenc`, `--enable-nvdec`.
- Forbidden codecs available: `libx264`, `libx265`.
- Forbidden DLLs & hard PE imports detected in `avcodec-62-*.dll`:
  `libx264-165-*.dll`, `libx265-*.dll` (plus unused video codecs `libdav1d`,
  `libSvtAv1Enc`, `libvmaf`, `libvpx`, `libwebp`).

*(This confirms the audit gate fails closed as required.)*

---

## 4. Phase Status Summary

| Phase | Status | Notes |
|---|---|---|
| Phase A: Isolated workspace & scripts | **VERIFIED** | `packaging/lgpl_build/` created; `.venv` and `packaging/.venv` untouched |
| Phase B: FFmpeg LGPL build | **BLOCKED** | MSYS2/MinGW64 (`gcc`, `make`, `nasm`, `pkg-config`) not installed |
| Phase C: Custom PyAV wheel build | **BLOCKED** | MSVC Build Tools / `Cython` / `wheel` not installed; depends on Phase B |
| Phase D: Binary audit script | **VERIFIED** | `audit_pyav_lgpl.py` tested against `av==18.1.1` (fails closed as expected) |
| Phase E: Format & `faster-whisper` validation | **NOT VERIFIED** | Awaits custom LGPL wheel from Phase B/C |

---

## 5. Next Action Required from Owner

To proceed with building the LGPL-only FFmpeg + PyAV wheel, either:

1. **Recommended (CI):** Run `packaging/lgpl_build/build_ffmpeg_lgpl.sh`, build
   PyAV against the output, and run `audit_pyav_lgpl.py` +
   `verify_audio_formats.py` on a Windows x64 CI runner (e.g., GitHub Actions
   `windows-latest`, which already has MSYS2, MSVC Build Tools, and `nasm`),
   recording all source SHA-256 hashes and wheel checksums.
2. **Local host:** Approve installing **MSYS2** (`mingw-w64-x86_64-gcc`, `make`,
   `nasm`, `pkg-config`) and **Visual Studio Build Tools** (`C++ build tools`)
   on this machine, and downloading official tagged FFmpeg + PyAV source
   archives with verified SHA-256 checksums.

**Stopping here and waiting for approval.**
