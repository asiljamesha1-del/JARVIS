# Milestone 8 Phase 0 Security Review

**Result: PARTIAL — do not enable workspace access or patch application.**

This review covers the requested Phase 0 gate only. The capability primitives
are implemented and tested in isolation. A live Electron-to-FastAPI
authorization bootstrap is not present and has not been demonstrated. Phase 1
has not started.

## Files inspected

- `MILESTONE_8_PLAN.md`
- `app/core/security.py`
- `app/main.py`
- `app/api/agents.py`
- `app/core/config.py`
- `frontend/electron/main.cjs`
- `frontend/electron/preload.cjs`
- `frontend/electron/bootstrap.cjs`
- `frontend/src/services/api.ts`
- `frontend/src/context/AppContext.tsx`
- `frontend/src/context/app-context.ts`
- `frontend/src/types/desktop.d.ts`
- `frontend/src/test/electronSecurity.test.ts`
- `frontend/package.json`
- `README.md`
- `tests/test_agents_api.py`
- `tests/test_agent_run_repository.py`
- `requirements.txt`

`app/core/security.py` originally contained only a module docstring. No
existing `ipcMain`/`ipcRenderer` channel or authentication dependency was
found. The reviewed Electron security test checks source/configuration
invariants; it does not exercise a desktop/backend authorization handshake.

## Current architecture findings

1. FastAPI is started separately using
   `python -m uvicorn app.main:app --reload`, as documented in `README.md`.
   The Electron `electron:dev` script starts Vite and Electron, not FastAPI.
   `frontend/electron/main.cjs` does not launch or supervise the backend.
2. The only `child_process` use found in Electron is in
   `frontend/electron/bootstrap.cjs`, which relaunches Electron to clear
   inherited `ELECTRON_RUN_AS_NODE`. It is not a backend launcher.
3. Electron's preload exposes only `platform` and `isDesktop` through
   `contextBridge`. There are no IPC handlers in the main process.
4. `frontend/src/services/api.ts` sends renderer-originated `fetch` requests
   directly to the loopback FastAPI URL. That URL may be configured in
   `localStorage`; the existing chat and other API calls do not pass through
   Electron main.
5. `app/main.py` has a CORS allowlist for the packaged and development UI
   origins, `allow_credentials=False`, and an allowed-header list containing
   `Content-Type`. There is no backend authentication middleware or
   capability dependency on the agent routes.
6. CORS controls browser access to responses and some preflighted requests; it
   does not authenticate a client and does not prevent arbitrary local
   programs from calling the loopback API. A native client can also supply or
   spoof an `Origin` header.
7. Electron currently enables `contextIsolation`, `sandbox`, and
   `webSecurity`, disables renderer Node integration, denies new windows, and
   applies navigation/CSP restrictions. The existing static regression test
   checks those settings.

## Implemented authorization primitive

`app/core/security.py` now contains an isolated `InMemoryWorkspaceCapabilities`
primitive and `require_trusted_origin` predicate. These are not wired into
`app/main.py`, any API route, or Electron.

- A capability is generated with `secrets.token_urlsafe(32)`.
- The store retains only a SHA-256 digest, workspace UUID, explicit enum
  operations (`workspace:read`, `workspace:propose`, `workspace:apply`), and a
  monotonic expiration time.
- The default lifetime is 120 seconds; the maximum accepted lifetime is 300
  seconds.
- Authorization rejects missing/invalid tokens, expired tokens, malformed
  request scope, wrong workspaces, and ungranted operations.
- Successful `consume=True` authorization removes the capability, preventing
  its reuse, including concurrent attempts. Individual and workspace-wide
  revocation are supported. The capability's operation set is copied at issue
  time so later mutation of the caller's set cannot expand permissions.
- The primitive has no database, filesystem, environment, or logging
  integration. The raw token is returned only from `issue`; it is not included
  in the store representation or denial messages.
- `require_trusted_origin` accepts only exact members of the existing
  development/packaged origin set. It is a predicate, not an HTTP middleware
  or a proof of Electron process identity.

This demonstrates scoping, expiry, revocation, and one-time use as a unit-test
primitive. It does **not** demonstrate secure issuance to Electron, protect
any current endpoint, or authorize a real workspace.

## Bootstrap decision

There is currently no shared secret, parent-child relationship, Electron IPC
channel, named-pipe broker, or other authenticated channel between Electron
main and the separately launched FastAPI process. Returning a capability from
a loopback endpoint based only on `Origin: jarvis://app` would not prove the
caller is Electron: browser-origin checks help reject web pages, but a native
local process can forge that header.

The renderer also currently talks directly to FastAPI. Returning a bearer
capability to that renderer would expose it to renderer compromise and would
not satisfy the requirement to keep the capability in Electron main-process
memory.

Therefore the actual desktop-to-backend bootstrap criterion is **not met**.
The honest safe behavior is to keep workspace functionality read-only and not
add file-reading or file-writing endpoints yet.

To revisit this gate, a separately reviewed architecture must establish a
real channel and show its lifecycle end-to-end. Candidate directions include
an OS-authenticated local broker with a narrowly scoped IPC surface, or a
main-owned backend launch with a one-time secret delivered through an inherited
anonymous pipe/handle rather than a URL, persistent store, or log. Neither
approach is implemented here; backend launch changes and IPC expansion are
outside the present gate unless separately approved. Even with such a channel,
the capability should be issued only after a native user selection identifies
an approved workspace, and subsequent file operations must pass the
workspace/operation/expiry checks.

## Threat model

| Threat | Protection in this phase | Residual risk / status |
|---|---|---|
| 1. Browser-originated requests | An exact-origin predicate is implemented and tested. The existing browser CORS allowlist is not treated as authentication. | The predicate is not installed on an endpoint. Current routes remain unauthenticated. |
| 2. CSRF | A future sensitive route must require a capability and exact trusted origin; non-simple request/preflight behavior is defense in depth only. | No sensitive workspace route exists to test. CORS alone cannot be counted as CSRF authorization. |
| 3. Malicious renderer input | Existing Electron sandbox/context isolation and narrow preload remain intact. The capability is not exposed to renderer code. | There is no IPC request validator or capability handoff yet. A renderer compromise can still call current loopback APIs directly. |
| 4. Capability theft and replay | The isolated store keeps only a token digest, supports scope/expiry/revocation, and consumes one-use capabilities. | There is no issuance/bootstrap path. A same-user process with access to Electron/backend memory can still steal credentials once integrated. |
| 5. Prompt injection from repository files | No workspace content is read and no coding agent is registered by this change. | Future implementation must treat file contents as untrusted data and must not let them grant tools or permissions. |
| 6. Windows path traversal | No workspace path is accepted or read in this phase. | Future code must reject traversal, drive/ADS syntax, UNC paths, and any canonical path outside an approved root. |
| 7. Symlinks, junctions, and reparse points | No filesystem access is added. | Path-string normalization alone is insufficient. Future implementation needs handle-aware/reparse-point checks and Windows tests. |
| 8. TOCTOU filesystem races | No filesystem access is added. | A check followed by a path-based open/replace can be raced. Use validated handles/identity checks and fail closed; the exact Windows mechanism remains a design gate. |
| 9. Stale file changes | No patch proposal or apply path exists. | Future change sets must bind to original content hashes and reject changed targets. |
| 10. Partial multi-file writes | No file writes or patch application exist. | Multi-file replacement is not inherently atomic. Keep apply disabled until journaling, rollback, and injected-failure tests are demonstrated. |
| 11. Another process under the same Windows user | Random scoped capabilities reduce accidental exposure after a real bootstrap. | This phase does not defend against malware or another process running as the same user. Such a process can call loopback, spoof headers, or inspect same-user process state. This remains an explicit residual risk. |

## Automated tests

Added `tests/test_security.py`, using only in-memory values and temporary
directories. It covers:

- Capability binding to a workspace and operation.
- Missing, invalid, and malformed authorization requests.
- Expiration and explicit revocation.
- One-use consumption and replay rejection.
- Workspace-wide revocation.
- Invalid operation sets and invalid TTLs.
- Trusted-origin predicate rejection of missing and untrusted origins.
- No raw token in the primitive's representation/log output and no capability
  database file created by the primitive.

The origin test covers the predicate only; it does not exercise FastAPI
middleware, an HTTP route, Electron IPC, or a real bootstrap.

## Validation performed

- `python -m unittest discover -s tests -p test_security.py -v` — **10 tests
  passed**.
- `python -m compileall -q app\core\security.py tests\test_security.py` —
  passed.
- `npm test -- src/test/electronSecurity.test.ts` from `frontend` — **6 tests
  passed**, confirming the existing Electron security source/configuration
  checks remain intact.

No packages were installed. No microphone, user project, workspace files,
database, or model assets were accessed. No full backend/frontend suite was
run.

## Phase 0 acceptance checklist

| Criterion | Result |
|---|---|
| Electron-to-FastAPI authorization bootstrap demonstrated | **No** — no existing IPC/shared channel; no bootstrap was added. |
| Capability workspace/operation scoping and expiry tested | **Yes, at primitive level only** — not wired to a route. |
| Untrusted-origin requests rejected | **Partial** — pure predicate tested; no HTTP route enforces it. |
| Capability absent from logs and persistent storage | **Partial** — the isolated primitive does not log or persist; no app issuance path exists. |
| Existing Electron security settings remain intact | **Yes** — six existing static security tests pass. |
| All new tests pass | **Yes** — ten isolated tests pass. |

## Recommendation and stop point

**Keep the future Coding Workspace Agent in read-only mode. Do not expose
workspace file APIs, do not apply patches, and do not start Phase 1.** The
primitive is not a production authorization path. Review and approve a concrete
Electron-to-FastAPI bootstrap design before integrating it or proceeding.
