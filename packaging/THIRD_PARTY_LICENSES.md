# Backend Runtime Third-Party License Review

This manifest describes the Windows x64 Python 3.12 runtime and build
dependency set in `requirements-core.lock` (23 packages),
`requirements-voice.lock` (31 packages), and `requirements-build.lock`
(61 packages total, including 7 build-only packages). Package versions and
license metadata were inspected from the installed `packaging/.venv` on
2026-12-24. This is a technical review record, **not legal advice** and **not
a declaration of legal compliance**.

## Release status

**Do not redistribute the current proof-of-concept bundle.** The following
blockers remain unresolved and require owner decisions and/or legal review:

1. **Piper TTS (`piper-tts==1.9.2`)** — `GPL-3.0-or-later` (with eSpeak-NG data).
2. **PyAV / FFmpeg (`av==18.1.1`)** — Bundles GPL codecs `libx264` and `libx265`.
3. **NVIDIA cuDNN (`cudnn64_9.dll` v9.10.2.21)** — Proprietary NVIDIA binary
   bundled inside `ctranslate2==4.9.4` with **no** accompanying NVIDIA license
   or notice files in `ctranslate2-4.9.4.dist-info`.
4. **Root project license** — No `LICENSE`, `COPYING`, or `NOTICE` file exists
   at repository root.
5. **SBOM** — No SBOM tool is installed; only the manual inventory below exists.

## Key native components and blockers

| Component | Exact Version / File | License / Redistribution Finding | Status |
|---|---|---|---|
| `piper-tts` | `1.9.2` (`http://github.com/OHF-voice/piper1-gpl`) | `GPL-3.0-or-later`; **decoupled** in Phase 0D into an optional external user-installed CLI (`JARVIS_PIPER_EXECUTABLE`) and removed from `packaging/jarvis_backend.spec`. Not bundled in future release builds. | **VERIFIED (decoupled)** / Legal review of external execution recommended |
| `av` (PyAV wrapper) | `18.1.1` | `BSD-3-Clause` wrapper; bundles GPL-enabled FFmpeg libraries below. | **BLOCKED** (hard PE link to GPL codecs) |
| FFmpeg (`av.libs`) | `libavutil` 60.26.103, `libavcodec` 62.28.103, `libavformat` 62.12.103, `libavdevice` 62.3.103, `libavfilter` 11.14.103, `libswscale` 9.5.103, `libswresample` 6.3.103 | **Hard PE import verified:** `avcodec-62-*.dll` directly imports both `libx264-165-*.dll` (2,264,576 B, GPL-2.0+) and `libx265-*.dll` (22,466,048 B, GPL-2.0+). Dropping those DLLs from the PyInstaller spec alone breaks `av` loading. JARVIS and `faster-whisper` only require `libavformat`, `libavcodec`, `libavutil`, and `libswresample` (audio-only). Requires a separately built/sourced LGPL-only FFmpeg + PyAV wheel compiled without `--enable-gpl`, `libx264`, or `libx265`. | **BLOCKED / REQUIRES OWNER DECISION** |
| NVIDIA cuDNN (`ctranslate2/cudnn64_9.dll`) | `9.10.2.21` (266,288 B) | Proprietary (`Copyright (c) 2014-2023 NVIDIA CORPORATION & AFFILIATES`). Bundled by `ctranslate2==4.9.4` wheel, which contains **0** license/notice files. | **BLOCKED / REQUIRES OWNER DECISION** |
| Intel OpenMP (`ctranslate2/libiomp5md.dll`) | `5.0` / FileVersion `20250910` (1,614,192 B) | `Intel(R) OpenMP* Runtime Library`, Intel Corporation. Review Intel redistribution notice obligations. | **PARTIAL** |
| OpenBLAS (`numpy.libs`, `scipy.libs`) | Bundled by `numpy==2.5.5`, `scipy==1.18.1` | BSD-3-Clause (OpenBLAS). | **PARTIAL** (retain notices) |
| ONNX Runtime (`onnxruntime.dll`) | `1.32.0` | MIT; wheel ships `LICENSE` and `ThirdPartyNotices.txt`. | **PARTIAL** (retain notices) |
| Silero VAD ONNX (`faster_whisper/assets/silero_vad_v6.onnx`) | 1,245,151 B | MIT (bundled because transcription enables VAD filtering). | **VERIFIED** (code/asset notice retained) |
| Microsoft VC++/UCRT DLLs | `api-ms-win-*.dll`, `ucrtbase.dll`, `msvcp140.dll`, `vcruntime140.dll`, `VCOMP140.DLL` | Microsoft redistributable runtime libraries; verify Microsoft Visual C++ Redistributable redistribution terms. | **PARTIAL** |

## Complete Python dependency inventory (61 packages)

Source: `packaging/.venv` installed package metadata (`packaging/requirements-build.lock`).

### Core runtime (`requirements-core.lock`, 23 packages)

| Package | Version | Declared License Metadata |
|---|---|---|
| `aiosqlite` | 0.22.1 | MIT License |
| `annotated-doc` | 0.0.7 | MIT |
| `annotated-types` | 0.8.0 | MIT |
| `anyio` | 4.16.0 | MIT |
| `certifi` | 2026.11.20 | MPL-2.0 |
| `click` | 8.5.1 | BSD-3-Clause |
| `fastapi` | 0.168.4 | MIT |
| `h11` | 0.16.0 | MIT |
| `httpcore` | 1.0.9 | BSD-3-Clause |
| `httpx` | 0.29.0 | BSD-3-Clause |
| `idna` | 3.22 | BSD-3-Clause |
| `opentelemetry-api` | 1.46.2 | Apache-2.0 |
| `pydantic` | 2.14.4 | MIT |
| `pydantic_core` | 2.50.5 | MIT |
| `python-multipart` | 0.0.37 | Apache-2.0 |
| `sniffio` | 1.3.1 | MIT OR Apache-2.0 |
| `starlette` | 1.11.2 | BSD-3-Clause |
| `typing-inspection` | 0.4.5 | MIT |
| `typing_extensions` | 4.16.0 | PSF-2.0 |
| `tzdata` | 2026.6 | Apache-2.0 |
| `uvicorn` | 0.58.0 | BSD-3-Clause |
| `websockets` | 17.4 | BSD-3-Clause |
| `winotify` | 1.1.0 | MIT |

### Voice runtime (`requirements-voice.lock`, 31 packages)

| Package | Version | Declared License Metadata |
|---|---|---|
| `av` | 18.1.1 | BSD-3-Clause (wrapper only; see FFmpeg table above) |
| `charset-normalizer` | 3.5.3 | MIT |
| `cloudpickle` | 3.1.3 | BSD-3-Clause |
| `colorama` | 0.4.6 | BSD License |
| `ctranslate2` | 4.9.4 | MIT (wrapper only; bundles `cudnn64_9.dll` and `libiomp5md.dll`) |
| `faster-whisper` | 1.2.1 | MIT |
| `filelock` | 4.7.0 | MIT |
| `flatbuffers` | 26.12.11 | Apache 2.0 |
| `fsspec` | 2026.9.0 | BSD-3-Clause |
| `hf-xet` | 1.8.2 | Apache-2.0 |
| `httpcore2` | 2.18.1 | BSD-3-Clause |
| `httpx2` | 2.18.1 | BSD-3-Clause |
| `huggingface_hub` | 2.8.0 | Apache-2.0 |
| `joblib` | 1.6.0 | BSD-3-Clause |
| `narwhals` | 2.31.0 | MIT |
| `numpy` | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| `onnxruntime` | 1.32.0 | MIT License (plus `ThirdPartyNotices.txt`) |
| `openwakeword` | 0.6.0 | Apache Software License (runtime only) |
| `packaging` | 26.4 | Apache-2.0 OR BSD-2-Clause |
| `pathvalidate` | 3.3.1 | MIT License |
| `piper-tts` | 1.9.2 | **GPL-3.0-or-later** |
| `protobuf` | 7.37.1 | BSD-3-Clause |
| `PyYAML` | 6.0.5 | MIT |
| `requests` | 2.34.2 | Apache-2.0 |
| `scikit-learn` | 1.10.0 | BSD-3-Clause |
| `scipy` | 1.18.1 | BSD License |
| `threadpoolctl` | 3.8.0 | BSD-3-Clause |
| `tokenizers` | 0.23.3 | Apache Software License |
| `tqdm` | 4.70.2 | MPL-2.0 AND MIT |
| `truststore` | 0.10.5 | MIT |
| `urllib3` | 2.8.1 | MIT |

### Build-only tools (`requirements-build.lock` delta, 7 packages)

| Package | Version | Declared License Metadata |
|---|---|---|
| `altgraph` | 0.17.5 | MIT |
| `pefile` | 2024.8.26 | MIT |
| `pip` | 23.2.1 | MIT |
| `pyinstaller` | 6.22.3 | GPLv2-or-later with bootloader exception |
| `pyinstaller-hooks-contrib` | 2026.11 | Apache Software License; GPLv2 |
| `pywin32-ctypes` | 0.2.3 | BSD-3-Clause |
| `setuptools` | 84.2.1 | MIT |

## Explicitly excluded assets

- No openWakeWord Hey JARVIS model or feature-model weights. The upstream
  pretrained Hey JARVIS model is CC BY-NC-SA 4.0 and is not bundled.
- No Piper voice models. Each voice has its own model-card/license review.
- No Piper Hebrew Nakdimon or Arabic Tashkeel ONNX helper weights; the current
  JARVIS voice set does not use them.
- No ONNX Runtime sample/test models, Whisper model weights, Hugging Face
  caches, SQLite databases, user recordings, or other contents of `data/`.
- No Ollama executable or model weights.

## Missing root project license

No root-level `LICENSE` file exists in the repository. Owner confirmation is
required before selecting a project license and copyright notice.

## Planned open-source remediation direction

See [MILESTONE_8_PHASE_0D_REMEDIATION_PLAN.md](../MILESTONE_8_PHASE_0D_REMEDIATION_PLAN.md)
for the proposed (unapproved, not yet implemented) remediation plan:

- Evaluate **Apache-2.0** for JARVIS-owned source code (keeping all
  third-party dependency licenses separate).
- Decouple **Piper TTS** (`GPL-3.0-or-later`) as an optional external
  user-installed executable instead of bundling it.
- Replace the bundled GPL-codec **PyAV/FFmpeg** build with an LGPL-only build
  excluding `libx264` and `libx265`.
- Target a **CPU-only** packaged baseline excluding `cudnn64_9.dll` while
  keeping GPU support in development and Ollama independent.
- Add automated **CycloneDX/SPDX SBOM** generation once tool installation is
  approved.
