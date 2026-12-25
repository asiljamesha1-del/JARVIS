# Milestone 8 Phase 0D — FFmpeg / PyAV Open-Source Distribution Remediation Report

**Status: BLOCKED (requires approved LGPL-only PyAV/FFmpeg wheel or build).**
Investigation of the exact `av==18.1.1` binary wheel and PE import graph proves
that **`avcodec-62-*.dll` directly links to both `libx264-165-*.dll` and
`libx265-*.dll`**. Therefore, GPL codecs **cannot** be removed by editing
`packaging/jarvis_backend.spec` alone without breaking audio decoding on
Windows.

No dependencies were installed, no FFmpeg binaries were downloaded, existing
installed PyAV/FFmpeg binaries were not modified, cuDNN and Piper were not
changed, no `LICENSE`/`NOTICE` file was created, the production installer was
not rebuilt, and Phase 1 has not been started.

---

## 1. Current Dependency Analysis

### Direct and transitive PyAV usage

| Module | Exact `av` APIs Used | Required FFmpeg Libraries |
|---|---|---|
| `app/voice/audio.py` (line 84) | `av.open(BytesIO(...))`, `container.streams.audio`, `container.duration`, `av.time_base`, `stream.duration`, `stream.time_base` | `libavformat`, `libavcodec`, `libavutil` |
| `faster_whisper/audio.py` (`decode_audio`) | `av.open(...)`, `container.decode(audio=0)`, `av.audio.resampler.AudioResampler(format="s16", layout=..., rate=16000)`, `av.audio.fifo.AudioFifo()`, `av.error.InvalidDataError` | `libavformat`, `libavcodec`, `libavutil`, `libswresample` |

- Supported audio container formats in `app/voice/audio.py`:
  `wav`, `flac`, `ogg`, `webm`, `m4a`/`mp4`, `mp3`, `aac`.
- **Unused FFmpeg libraries & video codecs** bundled by the PyPI `av==18.1.1`
  wheel:
  - `libavdevice` (151,552 B)
  - `libavfilter` (5,919,232 B)
  - `libswscale` (2,024,448 B)
  - `libx264-165-fa4704cd96c1cfad651b35f85fcc2ee4.dll` (**2,264,576 B, GPL-2.0+**)
  - `libx265-02d87303439643618a5478d59627aaf7.dll` (**22,466,048 B, GPL-2.0+**)
  - `libdav1d` (2,199,040 B), `libSvtAv1Enc` (8,163,328 B), `libvmaf` (1,638,400 B),
    `libvpl` (442,880 B), `libvpx` (2,580,992 B), `libwebp` (755,200 B),
    `libwebpmux` (75,264 B), `libsharpyuv` (49,152 B).

### Verified PE Import Graph (`packaging/.venv/Lib/site-packages/av.libs/`)

Total DLLs in `av.libs/`: **23**

- **`avcodec-62-3968f151a059cd106db0fa5df83ee9c5.dll`** directly imports:
  - **`libx264-165-fa4704cd96c1cfad651b35f85fcc2ee4.dll`** (HARD IMPORT)
  - **`libx265-02d87303439643618a5478d59627aaf7.dll`** (HARD IMPORT)
  - `libdav1d`, `libopus`, `libSvtAv1Enc`, `libvpl`, `libvpx`, `libwebp`,
    `libwebpmux`, `libiconv-2`, `zlib1`, `avutil-60`, `swresample-6`
- **`avformat-62-22391b245d9d73c9f6c9d0ed93f91a5d.dll`** directly imports:
  - `libiconv-2`, `ncrypt`, `zlib1`, `avcodec-62`, `avutil-60`
- **`swresample-6-dafffe121c7f8dfadcb2c37ccd9b74e3.dll`** directly imports:
  - `avutil-60`
- **`avutil-60-3faf8cf78d977c7108b333624c9d7005.dll`** directly imports:
  - `libvpl`, `libwinpthread-1`

**Conclusion:** Dropping `libx264` or `libx265` from `jarvis_backend.spec`
without rebuilding/replacing the FFmpeg DLLs inside `av` would break Windows
DLL loading on `import av` (`app/voice/audio.py` and `faster_whisper/audio.py`).

---

## 2. LGPL Compatibility Evidence

An LGPL-2.1+ FFmpeg build compiled with `--disable-gpl --disable-nonfree`
(excluding `libx264`, `libx265`, and unnecessary video encoders) **can** satisfy
every audio API JARVIS and `faster-whisper` use:

- Native LGPL FFmpeg decoders handle `wav` (PCM), `flac`, `mp3`, `aac`, `m4a`,
  `ogg`/vorbis, and `webm`. Optional `libopus` is BSD-3-Clause.
- `libavformat`, `libavcodec`, `libavutil`, and `libswresample` cover both
  `app/voice/audio.py` container/duration inspection and
  `faster_whisper/audio.py` `AudioResampler` + `AudioFifo` decoding.
- Dynamically linking those LGPL DLLs under `resources/backend/_internal/av.libs/`
  preserves user relinking capability when paired with LGPL-2.1+ license text,
  build flags, and source reference/offer.

However, **no LGPL-only Windows PyAV wheel is currently installed** in
`packaging/.venv`, and installing/building one was prohibited in this task.

---

## 3. Required Changes (Once Approved)

1. **Public-release dependency lock (`packaging/requirements-voice-release.lock`):**
   Separate from the development lock and pin a verified LGPL-only FFmpeg +
   `av` Windows x64 wheel built with `--disable-gpl --disable-nonfree`
   (audio-only demuxers/decoders + `libopus` if needed).
2. **Release PyInstaller spec:** Verify `av.codecs_available` contains neither
   `libx264` nor `libx265`, and verify `av.libs` contains no GPL codec DLLs.
   Bundle the LGPL-2.1+ text, exact FFmpeg configure flags, and source offer
   under `resources/backend/licenses/`.
3. **Optional verification script:** Add a CI assertion checking
   `libx264`/`libx265` are absent from the built release `resources/backend/`.

---

## 4. Tests Added & Regression Results

Added regression tests in `tests/test_voice_services.py`:
- Empty audio and mismatched MIME header rejection in
  `test_invalid_corrupted_and_oversized_audio_are_rejected`.
- `test_audio_format_detection_covers_all_supported_containers` (`wav`, `flac`,
  `ogg`, `webm`, `m4a`, `mp3`, `aac`).
  - **Bug caught & fixed in `app/voice/audio.py`:** In `_detect_format()`, the
    broader MP3 sync-word check (`content[1] & 0xE0 == 0xE0`) preceded the
    more specific ADTS AAC check (`content[1] & 0xF6 == 0xF0`), misclassifying
    ADTS AAC headers (e.g., `0xFF 0xF1`) as `mp3`. Reordered the AAC check
    above the MP3 check.
- `test_audio_duration_limit_and_missing_pyav_dependency` (`AudioTooLargeError`
  for duration limit and `VoiceProviderUnavailableError` when `av` is absent).

Regression results (exact):
- Backend `compileall`: **passed** (0 errors)
- Backend `pytest -q`: **114 passed, 0 failed** (24.81s)
- Frontend `npm test`: **6 test files passed, 31 tests passed** (0 failed, 16.17s)
- Frontend `npm run lint`: **0 warnings, 0 errors**
- Frontend `npm run build`: **passed** (3.98s)

---

## 5. Licensing Risks

- Current `av==18.1.1` PyPI Windows wheel bundles GPL-2.0+ `libx264` and
  `libx265` hard-linked into `avcodec-62-*.dll` — **do not redistribute** the
  current `av.libs/` folder in a proprietary or Apache-2.0/MIT desktop binary
  without GPL-compatible compliance or replacing the wheel with an LGPL-only
  build.
- Even with an LGPL-only FFmpeg build, release builds must keep DLLs
  dynamically linked/replaceable and ship LGPL-2.1+ notices + exact build
  flags + source offer.

---

## 6. Remaining Blockers Requiring Owner Approval

1. Approve building or sourcing an **LGPL-only Windows x64 FFmpeg + PyAV wheel**
   (compiled without `--enable-gpl`, `--enable-nonfree`, `libx264`, or
   `libx265`) for a separate public-release lockfile.
2. Approve creating `packaging/requirements-voice-release.lock` (separate from
   the development `.venv` lock) once the LGPL wheel is verified.
3. Verify the LGPL build in a clean Windows VM alongside all audio format tests.

**Stopping here and waiting for owner approval.**
