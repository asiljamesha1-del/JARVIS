# Milestone 8 Phase 0B: Bootstrap Implementation Report

**Result: PARTIAL — workspace file operations remain disabled.**

## Outcome

The Electron-main-to-FastAPI bootstrap and capability validation work in
development. Electron starts a fixed FastAPI child with `shell: false`, uses
inherited stdio for a versioned control protocol, verifies readiness and an
HTTP health response, and can make a single-use scoped authorization check.
The actual development integration test used a temporary SQLite database.

The packaged build cannot start a managed backend: the installed PyInstaller
module is absent from the project virtual environment, the existing installer
does not contain a backend executable, and no Python runtime is present in its
ASAR. No dependency was installed and no installer rebuild was attempted.
Packaged workspace authorization therefore fails closed. Phase 0B does not
meet all acceptance criteria and is **PARTIAL**, not PASS.

No workspace selection, workspace file read/write, patch application, shell
execution, or microphone behavior was added. The only new FastAPI route is a
capability-validation probe; it returns no workspace data and is included only
in the Electron-managed backend.

## Architecture findings

- Electron previously did not own FastAPI; the renderer called the separately
  started backend at a loopback URL. CORS was not authentication.
- `frontend/package.json` packages `dist/**/*`, `electron/**/*`, and
  `package.json`; it has no Python backend resource.
- Inspection of the existing
  `frontend/release/win-unpacked/resources/app.asar` found 6,304 entries and no
  Python runtime, FastAPI bootstrap, or backend executable. The unpacked
  resources also contain no `backend` directory.
- PyInstaller is not installed in `.venv`; the existing installer was not
  modified or rebuilt.
- Existing renderer API configuration and Chat, Voice, Tasks, Reminders, and
  History routes remain unchanged.

## Implemented request and lifecycle flow

1. In development, Electron main starts the fixed `.venv` interpreter with
   `-m app.desktop_bootstrap --port 8000`, an argument array, `shell: false`,
   and private stdin/stdout/stderr pipes. It removes
   `ELECTRON_RUN_AS_NODE` from the child environment without changing any
   machine or user environment variable. No reload or worker process is used.
2. Main sends a fresh 256-bit nonce through stdin. The child validates a
   bounded, versioned JSON frame and returns a matching readiness frame over
   stdout. Uvicorn diagnostics use stderr; stdout is reserved for protocol
   frames. The child binds only to `127.0.0.1` and uses exclusive address
   ownership on Windows.
3. Main performs an HTTP `GET /` health check and requires the expected JARVIS
   response before marking the backend ready. Startup errors fail closed and
   expose only a safe status code and exit diagnostics.
4. When an internally approved workspace is available, main generates a
   256-bit random bearer capability. It retains the raw token in memory and
   sends only its SHA-256 digest, UUID workspace scope, one operation, and
   30-second TTL over the inherited pipe. FastAPI registers only the digest.
5. The one-use capability is sent only in an Authorization header from main
   to a fixed loopback authorization-check route. FastAPI requires both the
   bearer capability and an exact trusted Origin; neither Origin nor CORS is
   treated as authentication. FastAPI atomically consumes the capability.
   Main then requests revocation and discards its raw token.
6. The single preload method exposes only a typed authorization-check IPC.
   Main verifies the calling `webContents`, its main frame, the exact
   development/packaged origin, UUID shape, and operation allowlist. It does
   not expose a generic HTTP proxy, filesystem, shell, or arbitrary IPC.
7. The production approved-workspace set is empty because user workspace
   selection is Phase 1 work. Consequently the IPC denies all workspace
   requests in the current application. The development integration test
   seeded only a temporary UUID in memory; no real workspace was opened.
8. On shutdown, main asks the child to stop and waits before terminating only
   its own child if graceful shutdown times out. Child EOF revokes all grants.
   An unexpected child exit clears approvals and allows one bounded restart;
   no grants are restored after restart.

The existing `contextIsolation: true`, `sandbox: true`,
`nodeIntegration: false`, and `webSecurity: true` settings are unchanged.

## Security tests and evidence

- `python -m pytest -q`: **104 passed**.
- `python -m compileall -q app tests`: **passed**.
- `npm test`: **28 passed across 6 files**.
- `npm run lint`: **passed**.
- `npm run build`: **passed** (TypeScript check and Vite production build).
- The development integration test launched the actual Python FastAPI child
  on a temporary port, used a temporary database, completed the health check,
  registered a digest through the pipe, validated a one-use authorization,
  rejected replay, and verified the raw token and digest were absent from the
  child's arguments, environment, protocol output buffer, and temporary
  database.
- Isolated tests cover missing, malformed, invalid, expired, revoked, wrong
  workspace, wrong operation, untrusted Origin, and replayed capabilities.
- Electron tests cover trusted main-frame/origin checks, malformed IPC, denial
  before backend access for an untrusted sender, fail-closed packaged runtime
  resolution, and simulated child crash/restart with approvals cleared.
- Existing backend tests passed, providing regression coverage for the
  existing API contracts. The Electron UI itself was not launched for this
  implementation.
- The packaged-runtime test confirms the expected backend executable is
  absent and no child is spawned. This is a fail-closed test, **not** proof of
  packaged startup.

No workspace files or real user database were used. No dependencies were
installed, no microphone was accessed, and no installer was rebuilt.

## Threat model and residual risks

1. **Browser-originated requests:** A browser request cannot obtain a
   capability from the renderer. The only new backend route requires a
   one-use bearer and exact Origin. Existing non-workspace APIs retain their
   previous authentication behavior and are outside this change.
2. **CSRF:** Exact Origin validation is defense in depth; the bearer is the
   authorization check. CORS is not relied on as authentication.
3. **Malicious renderer input:** IPC checks the current main frame, trusted
   origin, exact request shape, UUID, and enum operation. Renderer input cannot
   select a URL, method, header, filesystem path, or executable. A compromised
   trusted renderer could still request any future operation deliberately
   exposed after a workspace is approved.
4. **Capability theft and replay:** Raw capabilities are held by Electron
   main only, are short-lived, one-operation, one-use, revoked after the
   request, and never restored after restart. A same-user debugger or malware
   may inspect process memory or interfere with the application.
5. **Prompt injection from repository files:** No repository files are read
   in this phase. Prompt-injection defenses remain a future requirement.
6. **Windows path traversal:** No filesystem path is accepted or used by the
   new authorization path. Path containment is not implemented because file
   operations are not enabled.
7. **Symlinks, junctions, and reparse points:** Not addressed; no filesystem
   operations are enabled.
8. **Filesystem TOCTOU races:** Not addressed; no filesystem operations are
   enabled.
9. **Stale file changes:** Not addressed; there are no file snapshots or
   writes.
10. **Partial multi-file writes:** Not addressed; patch application and writes
    are not implemented.
11. **Another process running as the same Windows user:** Inherited anonymous
    pipes bind control to the spawned child and prevent browser-originated
    bootstrap. They are not a security boundary against same-user malware,
    process-memory inspection, a replaced development interpreter, or
    tampering with user-writable application files.

## Acceptance status

| Criterion | Evidence | Status |
|---|---|---|
| Electron securely launches and authenticates FastAPI | Real development child and pipe-to-HTTP integration test passed | Development: PASS |
| Renderer cannot obtain the capability | Token is generated in main; narrow IPC returns only authorization status | PASS by implementation and tests |
| Untrusted origins and requests are rejected | Python Origin/capability tests and Electron sender tests passed | PASS |
| Replay and expiry are tested | One-use/replay and mutable-clock expiry tests passed | PASS |
| Development and packaged startup are verified | Development child passed; packaged executable is absent and was not launched | **FAIL for packaged** |
| Existing functionality remains compatible | Full backend suite passed; renderer API was not changed | PASS by automated regression tests |
| No credentials/capabilities are logged or persisted | No logging/storage path; tests check logs, process arguments/environment, protocol buffer, and temp DB | PASS by code and automated checks |

## Files changed

- `app/core/security.py`
- `app/main.py`
- `app/api/desktop_authorization.py`
- `app/desktop_bootstrap.py`
- `tests/test_security.py`
- `tests/test_workspace_authorization.py`
- `tests/test_desktop_bootstrap.py`
- `frontend/electron/backendManager.cjs`
- `frontend/electron/workspaceIpc.cjs`
- `frontend/electron/main.cjs`
- `frontend/electron/preload.cjs`
- `frontend/electron/backendManager.test.js`
- `frontend/src/types/desktop.d.ts`
- `README.md`
- `MILESTONE_8_BOOTSTRAP_IMPLEMENTATION_REPORT.md`

## Blockers and next gate

The production installer needs a reproducible, dependency-complete Windows
backend bundle (including Python runtime and FastAPI dependencies) and an
electron-builder resource rule. This environment has no PyInstaller installed,
and dependency installation was prohibited, so creating or validating that
bundle was not feasible. Do not enable workspace selection or file operations
until the packaged backend is bundled, launched, health-checked, and passes the
same authorization tests. No Phase 1 work was started.

**Phase 0B remains PARTIAL. Stopped here pending review and approval.**
