# Milestone 8 — Final Pre-GitHub Audit Report

**Status: READY FOR INITIAL PRIVATE/MANUAL CI PUSH (with listed hardening & release blockers remaining).**
No Git repository was initialized, no GitHub repository was created, nothing
was committed/pushed/installed, CI was not triggered, production dependencies
and installers were untouched, and Phase 1 has not been started.

---

## 1. Source Checksum & GPG Verification Logic

- **FFmpeg `8.0.1`** (`https://ffmpeg.org/releases/ffmpeg-8.0.1.tar.xz`):
  - Downloads archive, `.asc` signature, and `https://ffmpeg.org/ffmpeg-devel.asc`.
  - Verifies GPG signature **first** in an isolated temporary keyring (`chmod 700`,
    removed via `trap`) and fails closed unless `VALIDSIG` matches official
    fingerprint `FCF986EA15E6E293A5644F10B4322F04D67658D8`.
  - **Then** computes SHA-256, compares against required `ffmpeg_sha256` input
    (fail closed on mismatch/empty), and records `ffmpeg_authenticated_sha256`.
- **PyAV `18.1.1`** (`av-18.1.1.tar.gz` PyPI sdist):
  - Queries `https://pypi.org/pypi/av/18.1.1/json` live, requires
    `packagetype == 'sdist'`, `filename == 'av-18.1.1.tar.gz'`, and host
    `https://files.pythonhosted.org/`.
  - Verifies `digests.sha256` matches `pyav_sha256` (default
    `2e364c39521e10a1599c3cffad3f1039999fe727f56bd8545746beb311a060a2`), downloads
    from PyPI, and re-verifies the downloaded file SHA-256.
  - *Caveat:* Live PyPI JSON check has not yet executed from the offline sandbox;
    it will execute and fail closed on the first CI run.

---

## 2. Workflow Security & Hardening Review

| Control | Current State | Assessment |
|---|---|---|
| Trigger | `workflow_dispatch` only | **PASS** — untrusted PRs cannot execute builds |
| Permissions | `permissions: contents: read` | **PASS** — least privilege |
| Checkout credentials | `persist-credentials: false` | **PASS** |
| Secrets | None referenced | **PASS** |
| Artifact upload | Runs only after all prior steps succeed (`audit_pyav_lgpl.py` + `verify_audio_formats.py`) | **PASS** |
| Release publishing | None | **PASS** |
| GitHub Actions pinning | All 4 pinned to full 40-char commit SHAs and verified `runs.using: node24` (see Upstream Verification table below) | **VERIFIED** (runtime & SHAs verified; live runner compatibility pending actual CI execution) |

### Upstream Action & Runner Verification (2026-12-25)

All four pinned commits and their `action.yml` `runs.using` runtimes have been
verified against their exact commit-scoped `action.yml` URLs (owner-verified
evidence):

| Action | Pinned Commit SHA & Tag | `action.yml` Source URL | Runtime (`runs.using`) | Runtime Check | Min Runner Requirement | Runner Compatibility |
|---|---|---|---|---|---|---|
| `actions/checkout` | `08c6903cd8c0fde910a37f88322edcfb5dd907a8 # v5.0.0` | `https://raw.githubusercontent.com/actions/checkout/08c6903cd8c0fde910a37f88322edcfb5dd907a8/action.yml` | `node24` | **VERIFIED** | `>= 2.327.1` | Pending actual CI execution |
| `actions/setup-python` | `ece7cb06caefa5fff74198d8649806c4678c61a1 # v6.3.0` | `https://raw.githubusercontent.com/actions/setup-python/ece7cb06caefa5fff74198d8649806c4678c61a1/action.yml` | `node24` | **VERIFIED** | `>= 2.327.1` | Pending actual CI execution |
| `msys2/setup-msys2` | `66cd2cce69caa17b53920067426061ca1de3a884 # v2.32.0` | `https://raw.githubusercontent.com/msys2/setup-msys2/66cd2cce69caa17b53920067426061ca1de3a884/action.yml` | `node24` | **VERIFIED** | `>= 2.327.1` (Node 24 runner baseline) | Pending actual CI execution |
| `actions/upload-artifact` | `b7c566a772e6b6bfb58ed0dc250532a479d7789f # v6.0.0` | `https://raw.githubusercontent.com/actions/upload-artifact/b7c566a772e6b6bfb58ed0dc250532a479d7789f/action.yml` | `node24` | **VERIFIED** | `>= 2.327.1` | Pending actual CI execution |

No workflow action versions, SHAs, or build steps were modified.

**Public repository safety:** Safe to push and trigger manually (read-only
token, no PR trigger, no secrets, no auto-release, all 4 actions SHA-pinned).

---

## 3. `.gitignore` Coverage Check

Confirmed excluded in `C:\JARVIS\.gitignore`:

- Virtual envs: `.venv/`, `venv/`, `packaging/.venv/`
- Secrets: `.env`, `.env.local`, `.env.*.local`, `*.pem`, `*.key`, `*.pfx`, `*.p12` (`!.env.example` kept)
- Databases & user data: `*.sqlite3`, `*.sqlite3-*`, `data/*.sqlite3`, `data/*.sqlite3-*`, `data/audio/`
- Logs: `logs/*.log`
- Models & voices: `data/models/`, `data/voices/`
- Node & build outputs: `node_modules/`, `dist/`, `build/`, `frontend/release/`, `frontend/packaging-test-release/`, `packaging/build/`, `packaging/dist/`

---

## 4. Files Required for CI Workflow to Run

All verified present on disk:

- `.github/workflows/lgpl-pyav-build.yml`
- `packaging/lgpl_build/README.md`
- `packaging/lgpl_build/build_ffmpeg_lgpl.sh` (LF line endings enforced via `.gitattributes`)
- `packaging/lgpl_build/audit_pyav_lgpl.py`
- `packaging/lgpl_build/verify_audio_formats.py`
- `.gitignore`
- `.gitattributes` (`*.sh text eol=lf`)
- `.env.example`

---

## 5. Credential, Key & Personal-Info Scan

Scanned **178** candidate repository files (excluding venvs, `node_modules/`,
`data/`, `logs/`, `.env`, and generated build/release directories):

- `ghp_[A-Za-z0-9]{20,}`: **CLEAN (0 hits)**
- `github_pat_[A-Za-z0-9_]{20,}`: **CLEAN (0 hits)**
- `AIza[0-9A-Za-z_-]{30,}`: **CLEAN (0 hits)**
- `sk-[A-Za-z0-9]{20,}`: **CLEAN (0 hits)**
- `BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY`: **CLEAN (0 hits)**
- `AKIA[0-9A-Z]{16}`: **CLEAN (0 hits)**
- `C:\Users\`: **CLEAN (0 hits)**

---

## 6. Remaining Release & Licensing Blockers

1. **FFmpeg `8.0.1` authenticated SHA-256:** Compute after GPG verification on
   first CI run (or locally on an internet-connected host with GnuPG) and pin.
2. **LGPL PyAV wheel build:** Not yet built/audited on CI; current local
   `av==18.1.1` still hard-links `libx264` and `libx265`.
3. **NVIDIA cuDNN (`cudnn64_9.dll` v`9.10.2.21`):** Still bundled inside
   `ctranslate2==4.9.4` with zero license/notice files in the wheel.
4. **Root project `LICENSE` & `NOTICE`:** Not yet created (requires owner
   license choice and copyright-holder name).
5. **SBOM generation:** No automated CycloneDX/SPDX tool installed yet.
6. **External Piper legal review & rebuild:** Code is decoupled, but
   `packaging/dist/backend/` has not yet been rebuilt and live external
   `piper.exe` testing has not been run.
7. **Clean Windows VM & NSIS lifecycle testing:** Blocked on Windows 10 Home
   Single Language (no Windows Sandbox/VM).
8. **Authenticode signing:** No signing certificate configured.

**Stopping here and waiting for your action/approval.**
