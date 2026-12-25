# Milestone 8 Phase 0D — Reproducible LGPL-Only PyAV Windows x64 Build Plan

**Status: PLANNING ONLY — awaiting owner approval.** No dependencies were
installed, no binaries or source archives were downloaded, no wheel was built,
and installed PyAV/FFmpeg, Piper, cuDNN, and the production installer were not
modified. No `LICENSE`/`NOTICE` file was created, and Phase 1 has not started.

> **Disclaimer:** This is a technical build and verification plan, not legal
> advice. Never claim LGPL compliance based only on build flags or FFmpeg's
> self-reported license string.

---

## 1. Current `av==18.1.1` Build Evidence (Critical Anomaly Found)

Inspection of `av._core.library_meta` in `packaging/.venv` revealed a critical
discrepancy in the PyPI `av==18.1.1` Windows x64 wheel:

- **Self-reported license string:** `'LGPL version 3 or later'` (because
  `--enable-gpl` was omitted).
- **Actual configure flags:**
  ```text
  --disable-static --enable-shared --libdir=/c/cibw/vendor/lib --prefix=/c/cibw/vendor
  --disable-programs --disable-doc --disable-libxml2 --disable-lzma --disable-libtheora
  --disable-libfreetype --disable-libfontconfig --disable-libbluray --disable-libopenjpeg
  --enable-mediafoundation --enable-version3 --disable-alsa --disable-gnutls
  --enable-libdav1d --enable-libmp3lame --enable-libopus --enable-libsvtav1
  --enable-libvmaf --enable-libvpx --enable-libwebp --disable-libxcb --enable-zlib
  --enable-libx265 --enable-libx264 --enable-nvenc --enable-nvdec --enable-amf
  --enable-libvpl --disable-encoder='avui,dca,mlp,opus,s302m,sonic,sonic_ls,truehd'
  --disable-decoder=sonic --disable-libjack --disable-indev=jack --disable-filter=gfxcapture
  ```
- **Actual PE import table:** `avcodec-62-3968f151a059cd106db0fa5df83ee9c5.dll`
  directly imports BOTH **`libx264-165-*.dll`** (GPL-2.0+) and
  **`libx265-*.dll`** (GPL-2.0+).

**Takeaway:** You cannot rely on `av._core.library_meta[*]["license"]` alone.
Both configure flags **and** the PE import table of every bundled DLL must be
audited.

---

## 2. Recommended Build Strategy (Local Build vs. Prebuilt Wheel)

| Option | Reproducibility | Legal Auditability | Supply-Chain Security | Recommendation |
|---|---|---|---|---|
| **Build from pinned upstream source (in CI or isolated Windows build env)** | **High** (pinned FFmpeg + PyAV tags, recorded SHA-256 & configure flags) | **High** (exact source archive matches shipped DLLs; zero GPL codecs) | **High** (no untrusted third-party binary wheel) | **Recommended** |
| Prebuilt third-party LGPL wheel | Medium (depends on external maintainer) | Low–Medium (often lacks exact matching source & build flags) | **Low** (must not trust unverified third-party binaries) | Not recommended |
| Official `av` PyPI wheel | High | **Blocked** (links `libx264` & `libx265`) | High | **Do not redistribute** |

---

## 3. Exact Version Compatibility

- **`faster-whisper==1.2.1`** declares: `Requires-Dist: av>=11` (verified in
  `packaging/.venv`).
- **Currently validated versions:**
  - Python: **CPython 3.12.0, Windows x64**
  - PyAV: **`av==18.1.1`** (matches current tests & API usage)
  - FFmpeg libraries bundled in `av==18.1.1`:
    - `libavutil` `60.26.103`
    - `libavcodec` `62.28.103`
    - `libavformat` `62.12.103`
    - `libswresample` `6.3.103`
    - (Unused: `libavdevice` `62.3.103`, `libavfilter` `11.14.103`, `libswscale` `9.5.103`)
- **Compatibility with JARVIS & `faster-whisper`:**
  - `app/voice/audio.py` uses only `av.open`, `container.streams.audio`,
    `container.duration`, `av.time_base`, `stream.duration`, `stream.time_base`.
  - `faster_whisper/audio.py` uses only `av.open`, `container.decode(audio=0)`,
    `av.audio.resampler.AudioResampler`, `av.audio.fifo.AudioFifo`,
    `av.error.InvalidDataError`.
  - Target FFmpeg release line: pin the exact FFmpeg release tag matching
    `av==18.1.1` (FFmpeg 8.x series corresponding to `libavcodec 62.x`,
    `libavformat 62.x`, `libavutil 60.x`, `libswresample 6.x`). Pin exact commit
    SHA + SHA-256 checksum of both FFmpeg and PyAV source archives before build.

---

## 4. Minimum Required FFmpeg Libraries & Audio Codecs

Required shared libraries (only 4):
- `libavformat` (container demuxing: WAV, FLAC, Ogg, WebM/Matroska, M4A/MP4, MP3, AAC)
- `libavcodec` (native LGPL audio decoders)
- `libavutil` (common utilities)
- `libswresample` (resampling to 16 kHz mono s16 for `faster-whisper`)

Excluded libraries & codecs:
- **GPL codecs:** `libx264`, `libx265`
- **Unused video/device/filter libs:** `libavdevice`, `libavfilter`, `libswscale`,
  `libdav1d`, `libSvtAv1Enc`, `libvmaf`, `libvpl`, `libvpx`, `libwebp`,
  `libwebpmux`, `libsharpyuv`, `nvenc`, `nvdec`, `amf`
- **Non-free:** `--disable-nonfree`
- **GPLv3 upgrade:** omit `--enable-version3` to stay **LGPL-2.1-or-later**
  (avoiding Apache-2.0 / GPL-3 edge cases unless `version3` is explicitly desired).

---

## 5. Windows x64 Build Prerequisites

*(Do not install without explicit owner approval.)*

1. Isolated Windows x64 build machine or CI runner (separate from developer `.venv`).
2. **MSYS2** (`mingw-w64-x86_64` toolchain: `gcc`, `make`, `nasm`/`yasm`,
   `pkg-config`, `diffutils`) to build FFmpeg LGPL shared DLLs.
3. **Visual Studio Build Tools** (MSVC x64) or compatible toolchain for PyAV
   Python C-extension wheel build matching CPython 3.12 ABI.
4. **CPython 3.12 x64**, `setuptools`, `wheel`, `build`, `Cython`, and
   `delvewheel` (or PyInstaller DLL collection) to bundle the 4 LGPL DLLs.
5. Note: Check PyAV's `scripts/` in the exact tagged commit of `PyAV-Org/PyAV`
   for any code-generation step (e.g., `nimtocy.sh` / Cython generation) before
   building from a git checkout.

---

## 6. Reproducible Build Procedure (Reference Commands — NOT Executed)

### Step A — Record Source Checksums
Download the exact official tagged source tarballs for FFmpeg and PyAV (into
an isolated build workspace) and record their SHA-256 hashes with
`Get-FileHash -Algorithm SHA256`.

### Step B — Build Minimal LGPL-2.1+ FFmpeg (MSYS2 MinGW64)

```bash
./configure \
  --prefix=/c/jarvis-lgpl-ffmpeg \
  --disable-gpl \
  --disable-nonfree \
  --disable-version3 \
  --disable-static \
  --enable-shared \
  --disable-programs \
  --disable-doc \
  --disable-network \
  --enable-avutil \
  --enable-avcodec \
  --enable-avformat \
  --enable-swresample \
  --disable-avdevice \
  --disable-avfilter \
  --disable-swscale \
  --disable-everything \
  --enable-protocol=file,pipe \
  --enable-demuxer=wav,flac,ogg,matroska,mov,mp3,aac \
  --enable-parser=aac,flac,mpegaudio,opus,vorbis \
  --enable-decoder=pcm_s16le,pcm_s24le,pcm_s32le,pcm_f32le,pcm_u8,flac,mp3,mp3float,aac,vorbis,opus \
  --enable-zlib

make -j$(nproc)
make install
```

*(Note: verify exact `configure` flag acceptance for the pinned FFmpeg tag;
adjust `demuxer`/`decoder`/`protocol` list only if tests fail on a supported
audio container.)*

### Step C — Build PyAV Wheel Pointing to Custom LGPL FFmpeg (Windows x64)

```powershell
# Using isolated CPython 3.12 x64 build venv
python -m pip wheel --no-deps --no-build-isolation . `
  --config-settings=--build-option=--ffmpeg-dir=C:\jarvis-lgpl-ffmpeg `
  -w dist\
```

*(Or, if using `setup.py` directly on the pinned PyAV tag:
`python setup.py build_ext --ffmpeg-dir=C:\jarvis-lgpl-ffmpeg bdist_wheel`.)*

### Step D — Record Wheel & DLL Hashes

```powershell
Get-FileHash dist\av-*.whl -Algorithm SHA256
Get-FileHash C:\jarvis-lgpl-ffmpeg\bin\*.dll -Algorithm SHA256
```

Store the hashes, exact source tags, and exact `configure` command in a build
manifest archived alongside the release.

---

## 7. Automated Dependency & DLL Verification (Mandatory Gate)

After installing the built wheel into a clean test venv (and after PyInstaller
bundling), run these verification checks before accepting the wheel:

1. **Check `av._core.library_meta`:**
   - Assert `--disable-gpl` / absence of `--enable-gpl`, `--enable-nonfree`,
     `--enable-libx264`, `--enable-libx265`, `--enable-libmp3lame`, `--enable-nvenc`,
     `--enable-nvdec`.
   - Confirm `license` string is `LGPL version 2.1 or later`.
2. **Check `av.codecs_available`:**
   - Assert `"libx264"` and `"libx265"` are **not** present.
3. **Check PE Import Table (`pefile`) on every DLL in `av.libs/`:**
   - Assert zero imports referencing `x264`, `x265`, `dav1d`, `svtav1`, `vmaf`,
     `vpx`, `webp`, or `mp3lame`.
   - Assert only `avutil-*`, `avcodec-*`, `avformat-*`, `swresample-*` (plus
     allowed runtime DLLs like `zlib1` / `libwinpthread` / MS CRT) are bundled.
4. **Check `dist/` archive contents:**
   - Confirm no unexpected DLLs, executables, or developer paths are embedded.

---

## 8. LGPL Redistribution & Licensing Checklist

*(Confirm final obligations with legal counsel before public release.)*

- [ ] Include the exact **LGPL-2.1** license text in
      `resources/backend/licenses/LGPL-2.1.txt`.
- [ ] Include copyright notices for FFmpeg and PyAV (`BSD-3-Clause`).
- [ ] Keep FFmpeg DLLs **dynamically linked** as separate replaceable files
      under `resources/backend/_internal/av.libs/` (do not statically link).
- [ ] Publish or provide a written offer for the **exact corresponding FFmpeg
      source code** and exact `configure` flags/build scripts matching the
      shipped binary hashes.
- [ ] Include notices for any linked permissive runtime libraries (e.g.,
      `zlib`, `mingw-w64` runtime / `libwinpthread-1`).
- [ ] Document any patent-related uncertainties (e.g., AAC/MP3/H.264 — note
      that omitting `libx264`/`libx265` avoids H.264/HEVC encoders, while
      software AAC/MP3 decoding patent status should be reviewed if relevant).

---

## 9. Clean Windows VM Verification Plan

On a clean Windows 10/11 x64 VM **without** Python, MSYS2, or Visual Studio
installed:

1. Verify `jarvis-backend.exe` launches, binds `127.0.0.1`, and passes `GET /`.
2. Verify `import av` succeeds and resolves DLLs only from
   `resources/backend/_internal/av.libs/` (no external `PATH` dependency).
3. Test `POST /api/voice/transcribe` with real sample audio files in every
   supported format: `wav`, `flac`, `ogg`, `webm`, `m4a`, `mp3`, `aac`.
4. Test corrupt audio returns HTTP `422` and oversized/over-duration audio is
   rejected (`413`).
5. Test missing-Whisper-model still returns HTTP `503` in `< 10s`.
6. Verify `libx264` / `libx265` DLLs are absent from the installed directory.
7. Verify graceful shutdown leaves no orphaned processes.

---

## 10. Risks & Unresolved Decisions Requiring Owner Approval

### Key Risks
- **MinGW/MSVC ABI & `delvewheel` packaging:** Building FFmpeg with MinGW and
  PyAV with MSVC requires careful `.lib` import-library generation or matching
  CI toolchain setup (note PyAV CI uses MSYS2 + `cibuildwheel` + `delvewheel`).
- **Missing demuxer/decoder edge case:** `--disable-everything` requires
  explicit testing of all 7 supported audio containers (including variable-
  bitrate MP3, ADTS AAC, Opus-in-WebM, and M4A).
- **FFmpeg native build vs. PyAV `setup.py` expectations:** PyAV compiles
  Cython bindings against `libavdevice`/`libavfilter`/`libswscale` headers
  unless PyAV's `setup.py` is configured/patched to skip unused extensions!
  *(Verify during build: it may be simpler to compile those 3 empty/stub or
  LGPL-only libs as well if PyAV `setup.py` requires their headers unconditionally,
  still with `--disable-gpl --disable-nonfree` and zero GPL codecs!)*
- **Remaining non-FFmpeg Phase 0D blockers:** `cudnn64_9.dll`, root `LICENSE`,
  SBOM tooling, and external Piper legal confirmation.

### Decisions Requiring Approval
1. Approve setting up an isolated **Windows x64 CI/local build environment**
   (MSYS2 + MSVC + Cython/build tools) to compile the LGPL-2.1+ FFmpeg & PyAV
   wheel from pinned upstream source tags.
2. Confirm whether to use **minimal 4-library FFmpeg** (verifying PyAV header
   requirements) or **all 7 LGPL-only FFmpeg libraries** (with `--disable-gpl
   --disable-nonfree`, zero `libx264`/`libx265`) if PyAV's build script expects
   `swscale`/`avfilter`/`avdevice` headers unconditionally.
3. Approve creating `packaging/requirements-voice-release.lock` after the wheel
   passes PE-import, format, and clean-VM checks.

**Stopping here and waiting for approval.**
