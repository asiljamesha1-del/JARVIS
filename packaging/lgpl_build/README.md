# Isolated LGPL-Only PyAV Build Workspace

This workspace is prepared for building a reproducible Windows x64
LGPL-2.1-or-later FFmpeg + PyAV wheel without modifying JARVIS's `.venv` or
`packaging/.venv`.

## Status

**BLOCKED on this host:** MSYS2/MinGW64 (`gcc`, `make`, `nasm`/`yasm`,
`pkg-config`), Visual Studio Build Tools (`cl.exe`), and `Cython`/`wheel` are
not installed on this machine. No system-wide toolchains were installed.

## Files

- `build_ffmpeg_lgpl.sh` — MSYS2 MinGW64 configure/build script for minimal
  audio-only LGPL-2.1+ FFmpeg (`--disable-gpl --disable-nonfree --disable-version3`).
- `audit_pyav_lgpl.py` — Mandatory Phase D gate checking
  `av._core.library_meta`, `av.codecs_available`, and `pefile` PE import graph
  for every DLL in `av.libs/`. Exits non-zero if any GPL/nonfree dependency is
  detected.
- `verify_audio_formats.py` — Phase E container detection and
  `faster-whisper` compatibility check script for `wav`, `flac`, `ogg`, `webm`,
  `m4a`, `mp3`, and `aac`.
- `../../.github/workflows/lgpl-pyav-build.yml` — Manual (`workflow_dispatch`)
  GitHub Actions Windows x64 workflow that verifies SHA-256 source checksums,
  builds minimal LGPL-2.1+ FFmpeg + PyAV in isolated directories, runs
  `audit_pyav_lgpl.py --dll-dir` and `verify_audio_formats.py`, and uploads
  artifacts only after every mandatory audit passes.

## Required Build Host Prerequisites

1. **MSYS2** (`C:\msys64`) with `mingw-w64-x86_64-gcc`, `make`, `nasm`,
   `pkg-config`, `diffutils`.
2. **Visual Studio Build Tools** (`Microsoft.VisualStudio.Component.VC.Tools.x86.x64`)
   if compiling PyAV's Python C extensions with MSVC x64.
3. **CPython 3.12 x64** (isolated build venv — never modify `.venv` or
   `packaging/.venv`).
4. Pinned official source tarballs for FFmpeg (matching `libavcodec 62.x`,
   `libavformat 62.x`, `libavutil 60.x`, `libswresample 6.x`) and PyAV
   (`av==18.1.1`) with recorded SHA-256 hashes.
