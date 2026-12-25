# Milestone 8 — GitHub Actions Readiness Report

**Status: NOT READY (manual setup and verified publisher checksums required).**
No Git repository was initialized, no GitHub repository was created, nothing
was committed/pushed/uploaded, no software or CLI was installed, no checksum
was fabricated or weakened, the workflow was not updated or triggered, and
Phase 1 has not been started.

---

## 1. Project Root & Git Repository Check

- **Verified project root:** `C:\JARVIS`
- **`C:\JARVIS\.git`:** Does **not** exist (`False`).
- **`C:\.git`:** Does **not** exist (`False`).
- **Git CLI:** Installed (`git version 2.53.0.windows.1`).
- **GitHub CLI (`gh`):** **Not installed** (`MISSING`).

---

## 2. `.gitignore` Audit

`C:\JARVIS\.gitignore` exists (19 lines). Status against required exclusions:

| Category | Present on Disk | Excluded by `.gitignore`? | Exact Pattern / Gap |
|---|---|---|---|
| `.venv/` (root virtual env) | Yes | **NO (GAP)** | Only `venv/` and `packaging/.venv/` are listed — **root `.venv/` would be committed if `git add .` is run** |
| `venv/` | Yes | Yes | `venv/` |
| `node_modules/` | Yes (`frontend/node_modules`) | Yes | `node_modules/` |
| `.env` and secrets | Yes (`.env`) | Partial | `.env` is excluded; consider also excluding `.env.local`, `*.pem`, `*.key` (while keeping `.env.example`) |
| SQLite databases & user data | Yes (`data/`) | Yes (under `data/`) | `data/*.sqlite3`, `data/*.sqlite3-*`, `data/audio/` |
| Logs | Yes (`logs/`) | Yes | `logs/*.log` |
| Downloaded AI models | Yes (`data/models/`, `data/voices/`) | Yes | `data/models/`, `data/voices/` |
| Generated installers & large build artifacts | Yes | Yes | `dist/`, `build/`, `frontend/release/`, `frontend/packaging-test-release/`, `packaging/build/`, `packaging/dist/` |

**Required fix before first commit:** Add `.venv/` (and optionally `.env.local`,
`*.pem`, `*.key`) to `.gitignore` before running `git add`.

---

## 3. Workflow Inspection (`.github/workflows/lgpl-pyav-build.yml`)

- **Trigger:** `workflow_dispatch` only.
- **Pinned default versions:**
  - `ffmpeg_version`: **`8.0.1`**
    - Archive URL: `https://ffmpeg.org/releases/ffmpeg-8.0.1.tar.xz`
  - `pyav_version`: **`18.1.1`**
    - Archive URL: `https://github.com/PyAV-Org/PyAV/archive/refs/tags/v18.1.1.tar.gz`
- **SHA-256 verification:** Mandatory and fail-closed (rejects empty/non-64-hex
  inputs and mismatches).

---

## 4. Official Publisher Checksum Verification

| Archive | Official Publisher Verification Mechanism | Verified Official SHA-256 Found? | Action Taken |
|---|---|---|---|
| `ffmpeg-8.0.1.tar.xz` | FFmpeg officially publishes **GPG signatures** (`https://ffmpeg.org/releases/ffmpeg-8.0.1.tar.xz.asc`), not an inline SHA-256 text file on `ffmpeg.org/releases/`. | **No** | Workflow **not** modified; do not hardcode unverified hashes |
| `PyAV` `v18.1.1.tar.gz` (GitHub tag tarball) | GitHub auto-generated tag tarballs do not include an official publisher SHA-256 file. | **No** | Workflow **not** modified |
| `av-18.1.1.tar.gz` (PyPI sdist — different archive) | A third-party search result referenced `2e364c39521e10a1599c3cffad3f1039999fe727f56bd8545746beb311a060a2` on `huggingface.co`, **not** directly confirmed from `pypi.org` or `PyAV-Org/PyAV`. | **Not verified from publisher** | **Not** treated as an official checksum and **not** hardcoded |

---

## 5. Exact Remaining Actions Before Triggering CI

1. **Fix `.gitignore`:** Add `.venv/` (and optionally `.env.local`, `*.pem`,
   `*.key`) to `C:\JARVIS\.gitignore` before initializing Git.
2. **Initialize & push repo (owner action):** Initialize Git in `C:\JARVIS`,
   review `git status` to verify `.venv/`, `.env`, `data/`, `frontend/release/`,
   `frontend/packaging-test-release/`, and `packaging/.venv/` are all ignored,
   then push to your GitHub repository.
3. **Verify official source integrity:**
   - **FFmpeg `8.0.1`:** Verify `ffmpeg-8.0.1.tar.xz` against its official GPG
     signature `https://ffmpeg.org/releases/ffmpeg-8.0.1.tar.xz.asc` using
     FFmpeg's official signing key, then record the verified SHA-256.
   - **PyAV `18.1.1`:** Either switch the workflow URL to the PyPI sdist
     (`av-18.1.1.tar.gz`) using the exact SHA-256 directly verified on
     `https://pypi.org/project/av/18.1.1/#files`, or verify the exact tag
     tarball hash against the signed Git tag commit.
4. **Trigger workflow manually:** Run **Actions → Build LGPL-Only PyAV Wheel
   (Windows x64) → Run workflow** with the verified 64-character hex SHA-256
   inputs.
5. **Optional:** Install GitHub CLI (`gh`) later only if you want CLI-based
   workflow triggering and log monitoring.

**Stopping here and waiting for approval.**
