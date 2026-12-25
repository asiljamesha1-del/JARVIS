# Milestone 8 Phase 0D — Distribution and Licensing Remediation Report

**Status: BLOCKED / REQUIRES OWNER DECISION.** All licensing, native-library,
project-license, and SBOM facts have been verified from the actual installed
wheels and frozen backend binaries. No dependencies were installed, no models
were downloaded, Piper and FFmpeg were not replaced, existing features were not
removed, production installers were not modified, and Phase 1 was not started.

This report is a technical licensing inventory, **not legal advice**. It does
not claim legal compliance for distribution.

## 1. Sources inspected

- `MILESTONE_8_PLAN.md`
- `MILESTONE_8_PHASE_0C_IMPLEMENTATION_REPORT.md`
- `packaging/THIRD_PARTY_LICENSES.md`
- `packaging/requirements-core.lock` (23 packages)
- `packaging/requirements-voice.lock` (31 packages)
- `packaging/requirements-build.lock` (61 packages)
- `packaging/jarvis_backend.spec`
- `packaging/build.ps1`
- Installed wheel metadata and notice files in `packaging/.venv`
- Bundled native binaries under `packaging/dist/backend/_internal/`
- `app/voice/providers/` (`faster_whisper.py`, `piper.py`, `__init__.py`)

## 2. Piper TTS license investigation

**Classification: REQUIRES OWNER DECISION**

- **Exact package & version:** `piper-tts==1.9.2`
  (`http://github.com/OHF-voice/piper1-gpl`, Author: The Home Assistant Authors)
- **Declared license:** `GPL-3.0-or-later`
- **Notice/license files in wheel:**
  - `piper_tts-1.9.2.dist-info/licenses/COPYING`
  - `piper_tts-1.9.2.dist-info/licenses/licenses/LICENSE.g2pW-Apache-2.0`
  - `piper_tts/hebrew/LICENSE`
  - `piper_tts/lithuanian/LICENSE`
  - `piper_tts/rules/LICENSE`
  - `espeak-ng-data/**` (eSpeak-NG is GPL-3.0-or-later)
- **Already excluded by `packaging/jarvis_backend.spec`:**
  `**/hebrew/nakdimon.onnx` and `**/tashkeel/model.onnx`.
- **Redistribution obligations (general summary, legal counsel required):**
  - Bundling `piper-tts` triggers GPL-3.0-or-later obligations: ship license
    text (`COPYING`), copyright notices, and provide Corresponding Source.
  - Because `app/voice/providers/piper.py` imports `piper_tts` in-process,
    legal counsel must confirm whether distributing the combined backend
    requires releasing the backend under GPL-3.0-or-later.
  - Piper voice models (`.onnx` / `.onnx.json`) have separate per-voice
    licenses and are **not** bundled.
- **Alternative already in repository?** **No.** `app/voice/providers/` contains
  only `faster_whisper.py`, `piper.py`, and `__init__.py`.
- **Action taken:** None (Piper not replaced per strict rules).

## 3. PyAV / FFmpeg license investigation

**Classification: BLOCKED / REQUIRES OWNER DECISION**

- **Exact package & version:** `av==18.1.1` (Python bindings license:
  `BSD-3-Clause`).
- **Exact bundled FFmpeg library versions (`av.library_versions`):**
  - `libavutil`: `60.26.103` (`avutil-60-3faf8cf78d977c7108b333624c9d7005.dll`, 1,144,832 B)
  - `libavcodec`: `62.28.103` (`avcodec-62-3968f151a059cd106db0fa5df83ee9c5.dll`, 19,565,568 B)
  - `libavformat`: `62.12.103` (`avformat-62-22391b245d9d73c9f6c9d0ed93f91a5d.dll`, 2,844,672 B)
  - `libavdevice`: `62.3.103` (`avdevice-62-e32814562506b879435a05b58c7860ad.dll`, 151,552 B)
  - `libavfilter`: `11.14.103` (`avfilter-11-9c7ecb3d4be13acc4f7fa5196a467f34.dll`, 5,919,232 B)
  - `libswscale`: `9.5.103` (`swscale-9-d889bf47e631d9b74975bb81ffdb8e3c.dll`, 2,024,448 B)
  - `libswresample`: `6.3.103` (`swresample-6-dafffe121c7f8dfadcb2c37ccd9b74e3.dll`, 177,664 B)
- **GPL codecs confirmed bundled and enabled in `av.codecs_available`:**
  - `libx264` (`libx264-165-fa4704cd96c1cfad651b35f85fcc2ee4.dll`, 2,264,576 B) — GPL-2.0+
  - `libx265` (`libx265-02d87303439643618a5478d59627aaf7.dll`, 22,466,048 B) — GPL-2.0+
  - Other bundled DLLs in `av.libs`: `libdav1d`, `libSvtAv1Enc`, `libvmaf`,
    `libvpl`, `libvpx`, `libopus`, `libwebp`, `libwebpmux`, `libsharpyuv`,
    `libiconv-2`, `zlib1`, `libgcc_s_seh-1`, `libstdc++-6`, `libwinpthread-1`.
- **Actual JARVIS usage:** `app/voice/audio.py` uses PyAV solely to inspect
  audio duration/container format (`wav`, `flac`, `ogg`, `webm`, `m4a`, `mp3`,
  `aac`), and `faster-whisper` uses PyAV for audio decoding. Video encoders
  `libx264`/`libx265` are unused by JARVIS.
- **Legally compatible options (none implemented):**
  1. Source/build an LGPL-only FFmpeg + PyAV wheel without `--enable-gpl`,
     `libx264`, or `libx265`, and ship with required LGPL notices and
     dynamically replaceable DLLs.
  2. Distribute under a GPL-compatible license with full FFmpeg/x264/x265
     corresponding source.
  3. Replace PyAV audio decoding/validation with a permissive library (requires
     also handling `faster-whisper`'s audio decoding path).
- **Action taken:** None (no audio/video functionality removed or replaced).

## 4. NVIDIA cuDNN investigation

**Classification: BLOCKED / REQUIRES OWNER DECISION**

- **Exact bundled DLL:**
  `packaging/dist/backend/_internal/ctranslate2/cudnn64_9.dll`
- **Size:** 266,288 bytes (~260 KiB)
- **FileVersion / ProductVersion:** `9.10.2.21`
- **Product:** `NVIDIA cuDNN Library`
- **Copyright:** `Copyright (c) 2014-2023 NVIDIA CORPORATION & AFFILIATES. All rights reserved.`
- **Source:** Bundled inside `ctranslate2==4.9.4` Windows wheel.
- **Critical gap:** `ctranslate2-4.9.4.dist-info` contains **0** license or
  notice files. Neither the MIT license of CTranslate2 nor any NVIDIA cuDNN
  Supplement/redistribution notice is included in the wheel or frozen bundle.
- **Companion DLL note:** `ctranslate2/libiomp5md.dll` (1,614,192 B,
  ProductVersion `5.0`, FileVersion `20250910`, `Intel(R) OpenMP* Runtime
  Library`) is also bundled and needs Intel redistribution notice review.
- **Options (none implemented):**
  1. Verify NVIDIA's exact cuDNN 9.10.2 redistribution terms, confirm whether
     unmodified bundling of `cudnn64_9.dll` is permitted, and bundle all
     required NVIDIA notices.
  2. Exclude `cudnn64_9.dll` and target CPU-only inference in the packaged
     baseline (requires owner approval and explicit GPU/CPU build testing).
- **Action taken:** None (not redistributed; not silently removed).

## 5. Root project license

**Classification: REQUIRES OWNER DECISION**

- Verified **no** `LICENSE`, `COPYING`, or `NOTICE` file exists in `c:\JARVIS`.
- No license or copyright owner was invented.
- Note on license compatibility:
  - **GPL-3.0-or-later:** Compatible with bundling `piper-tts` (GPL-3.0-or-later)
    and FFmpeg `libx264`/`libx265` (GPL-2.0+), provided Corresponding Source is
    distributed (cuDNN proprietary terms still require separate resolution).
  - **MIT / Apache-2.0 / Proprietary:** Incompatible with bundling GPL-3.0
    `piper-tts` and GPL-2.0+ `x264`/`x265` FFmpeg in-process unless those
    components are replaced, moved to an LGPL/permissive build, or cleanly
    decoupled (with legal review).

## 6. SBOM status

**Classification: PARTIAL (automated SBOM tool: BLOCKED)**

- Checked for installed SBOM tools: `cyclonedx-py`, `syft`, `pip-audit`,
  `pip-licenses`, `spdx-tools`, `sbom-tool` — **none** installed on `PATH` or
  in `packaging/.venv`.
- No tools were installed per strict rules.
- Complete manual inventory of all **61** Python packages (23 core, 31 voice,
  7 build-only) with exact locked versions and declared license metadata has
  been recorded in [THIRD_PARTY_LICENSES.md](./packaging/THIRD_PARTY_LICENSES.md).

## 7. Summary classification matrix

| Item | Classification | Summary |
|---|---|---|
| Core Python dependencies (23 packages) | VERIFIED (metadata) | Permissive (MIT/BSD-3-Clause/Apache-2.0/PSF-2.0/MPL-2.0); retain notices |
| Silero VAD ONNX asset | VERIFIED | MIT, 1,245,151 B; only ONNX model bundled |
| OpenWakeWord runtime (no models) | VERIFIED | Apache-2.0; restricted CC BY-NC-SA 4.0 Hey JARVIS weights excluded |
| Voice Python deps (excl. Piper, PyAV, cuDNN) | PARTIAL | Permissive metadata; transitive notices & `ThirdPartyNotices.txt` must be bundled |
| Intel OpenMP (`libiomp5md.dll`) | PARTIAL | Verify Intel OpenMP redistribution notice obligations |
| Microsoft VC++/UCRT DLLs | PARTIAL | Verify Microsoft redistribution terms |
| SBOM (manual inventory vs. CycloneDX/SPDX) | PARTIAL / BLOCKED | Manual 61-package table complete; no SBOM generator installed |
| Piper TTS (`piper-tts==1.9.2`) | REQUIRES OWNER DECISION | GPL-3.0-or-later; no alternative TTS provider exists in repo |
| PyAV / FFmpeg (`libx264`, `libx265`) | BLOCKED / REQUIRES OWNER DECISION | GPL codecs confirmed bundled in `av==18.1.1` wheel |
| NVIDIA cuDNN (`cudnn64_9.dll` v9.10.2.21) | BLOCKED / REQUIRES OWNER DECISION | Proprietary binary bundled with 0 NVIDIA license/notice files |
| Root project `LICENSE` & copyright owner | REQUIRES OWNER DECISION | No root `LICENSE` file exists |

## 8. Unresolved decisions requiring owner approval

Please decide on the following before any public/redistributable build:

1. **Project License & Copyright Holder:** What license (e.g., proprietary,
   MIT, Apache-2.0, or GPL-3.0-or-later) and exact copyright holder string
   should be placed in a root `LICENSE` file?
2. **Distribution Model for Piper TTS (`GPL-3.0-or-later`):** Should JARVIS:
   - (a) Release under GPL-3.0-or-later and ship Corresponding Source,
   - (b) Decouple Piper as an external user-installed binary (not bundled), or
   - (c) Replace Piper with a permissively licensed TTS engine in a future
     approved task?
3. **FFmpeg / PyAV (`libx264` / `libx265` GPL codecs):** Should JARVIS:
   - (a) Switch to an LGPL-only FFmpeg/PyAV build without GPL codecs,
   - (b) Release under a GPL-compatible license with full FFmpeg/x264/x265
     Corresponding Source, or
   - (c) Replace PyAV audio inspection/decoding in a future approved task?
4. **NVIDIA cuDNN (`cudnn64_9.dll` v9.10.2.21):** Should JARVIS:
   - (a) Exclude `cudnn64_9.dll` and ship a CPU-only packaged baseline, or
   - (b) Keep GPU support and add verified NVIDIA cuDNN 9.10.2 notices after
     legal review of NVIDIA's redistribution attachment?
5. **SBOM Tool Approval:** Approve installing a tool (e.g., `cyclonedx-bom`
   or `pip-licenses` in `packaging/.venv`) to emit a machine-readable
   CycloneDX/SPDX SBOM, or confirm manual inventory suffices until CI setup.

**Stopping here pending owner approval. Phase 1 has not been started.**
