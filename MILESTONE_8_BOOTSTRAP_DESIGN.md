# Milestone 8 Phase 0B: Electron-to-FastAPI Bootstrap Design

**Status:** Design proposal only. No bootstrap or workspace API is implemented.
Workspace reads and writes remain disabled. Phase 0 remains **PARTIAL** until
an approved implementation passes the security gates in this document.

## Decision summary

Recommend a **single Electron-main-owned FastAPI child process**, bootstrapped
over inherited process pipes, combined with a **narrow Electron IPC proxy** for
workspace operations.

Among the compared approaches, this gives the Electron main process the
clearest direct OS-created relationship with the backend it authorizes,
without using a browser-controlled header or a persistent shared secret. The raw,
workspace-scoped capability stays in Electron main memory. The backend stores
only its digest and scope in process memory. The renderer can request named
operations through IPC but never receives the capability and cannot supply an
arbitrary URL, HTTP method, header, or filesystem path.

This recommendation entails a runtime and packaging change: the current
installer does not contain or start FastAPI. The design has not been
implemented or runtime-tested. **Do not enable workspace operations until
development and packaged builds both pass the measurable tests below. If the
managed backend cannot be packaged or its ownership cannot be proven, keep
workspace operations disabled.**

## Verified current architecture

- FastAPI is started independently with `python -m uvicorn app.main:app
  --reload`. The frontend documentation says to start FastAPI separately.
- `frontend/package.json` starts Vite and Electron for `electron:dev`. Its
  electron-builder `files` list includes renderer output, Electron files, and
  `package.json`; it does not bundle or start the Python backend.
- `frontend/electron/main.cjs` creates a sandboxed, context-isolated window,
  applies navigation and permission policy, and does not register IPC handlers
  or start FastAPI.
- `frontend/electron/preload.cjs` exposes only `platform` and `isDesktop`.
- `frontend/src/services/api.ts` makes renderer-side `fetch` calls to the
  configured loopback URL. The backend URL is stored in `localStorage`.
- FastAPI allows configured desktop/development CORS origins, but has no
  authentication middleware. CORS and `Origin` are not client authentication.
- Existing Chat, Voice, Tasks, Reminders, and History use the current API
  service layer and must retain their endpoint contracts and behavior.
- The existing Electron security posture is context isolation, sandboxing,
  disabled renderer Node integration, `webSecurity`, restrictive navigation,
  and CSP. This design does not weaken those settings.

## Compared approaches

| Approach | Authentication guarantees | Main risks and limitations | Development / packaged fit |
|---|---|---|---|
| **1. Electron-managed FastAPI child** | Electron starts a fixed backend executable directly with `shell: false`; Node-created stdio pipes are tied to that child. Main can grant scoped capabilities through the pipe and retain raw tokens. The backend accepts workspace requests only with a valid capability. | Requires exclusive ownership of the backend used for workspace APIs. A replaced/untrusted executable, a same-user debugger, memory inspection, or a same-user malicious process remains a risk. Startup/port failures must fail closed. | Good in development with an explicit project virtual-environment interpreter. Packaged build requires a bundled backend runtime/executable; current installer does not include it. |
| **2. One-time process-communication bootstrap** | A fresh, bounded bootstrap/control protocol over inherited anonymous pipes avoids credentials in environment variables, command-line arguments, URLs, and browser storage. Per-workspace token digests can be sent over the same parent-child channel. | It is only authenticated when the processes have a real parent-child/handle relationship. It does not authenticate an independently started FastAPI process. Pipe framing, lifecycle, log separation, and EOF handling must be implemented and tested. | Naturally compatible with approach 1 on Windows and development. It does not solve the current separate-process arrangement by itself. |
| **3. Windows named pipe** | A Win32-created pipe can use an explicit DACL, a logon SID, and remote-client rejection to restrict access to a Windows user/logon session. Node supports named-pipe paths on Windows. | A named-pipe name is not a secret. Pipe squatting, peer identification, default DACLs, and same-user clients need careful handling. Node's documented `net` API accepts a pipe path but does not expose a security-descriptor option; a secure server therefore needs a reviewed Win32/native implementation. Python's `multiprocessing.connection` is available on Windows, but its object `send`/`recv` serialization must not be used for untrusted IPC; use a bounded non-pickle protocol. This adds platform-specific complexity and is not a robust barrier against same-user malware. | Potentially supports a separately running backend, but no named-pipe server/client exists today. Must test DACLs and process lifecycle on supported Windows versions. It does not provide a cross-platform path by itself. |
| **4. Narrow Electron IPC proxy** | Keeps capabilities in Electron main and gives the renderer only named workspace operations. Main validates sender, main-frame origin, payload, workspace ID, and operation; backend independently validates the capability. | IPC alone does not authenticate FastAPI. A generic `request(url, method, headers)` bridge would become a credential oracle and is prohibited. A compromised trusted renderer can still invoke every IPC operation deliberately exposed to it. | Works in development and packaged Electron. Use exact dev/packaged origins and keep the same preload security posture. It must be combined with approach 1 or another proven backend channel. |
| **5. Loopback HTTP plus CORS/Origin bootstrap** | CORS can stop an untrusted browser page from reading a response under normal browser rules; exact `Origin` validation is useful defense in depth. | **Not authentication.** A native local process can call loopback and forge `Origin`; returning a bearer token to the renderer exposes it to renderer compromise. Simple requests may also reach a server even when browser code cannot read the response. Do not use this as the bootstrap or as authorization. | Easy to deploy but does not meet the security requirements. Reject as the sole mechanism in both development and packaged builds. |

### Named-pipe assessment

Windows named pipes are a possible alternative transport, not a complete
authentication design. Microsoft documents that a pipe can have a custom
security descriptor and that the default descriptor can grant read access to
Everyone and anonymous users. Therefore a default Node named-pipe listener
must not be presumed private. A future named-pipe proposal would need to show
the actual DACL, remote-client policy, first-instance behavior, and client
identity checks on Windows—not merely demonstrate that a client can connect.

The current backend has no pipe listener, and the current Electron main has no
pipe server. A named pipe cannot be safely bootstrapped by publishing its path
through an unauthenticated HTTP endpoint. If the child-process architecture is
approved, inherited stdio pipes are simpler and have a clearer ownership
relationship than adding a second IPC transport.

## Recommended architecture

### Process ownership and bootstrap

1. Electron main resolves a fixed, trusted backend executable path. It does
   not accept an executable or command line from renderer input and does not
   invoke a shell.
2. Electron main starts exactly one FastAPI process using `spawn` with an
   argument array, `shell: false`, a controlled working directory, and
   dedicated stdin/stdout/stderr pipes. The child uses one worker and no
   auto-reloader; a reload-created process would not share the in-memory
   capability store.
3. The child runs a small desktop bootstrap entry point before accepting
   workspace requests. It emits a bounded, versioned readiness frame on the
   control output. Uvicorn/application diagnostics go to stderr, never the
   control stream. The parent-child pipe handles are the bootstrap channel;
   no capability is placed in command-line arguments or environment
   variables.
4. When the user explicitly approves a workspace in the future UI, Electron
   main creates a cryptographically random, short-lived capability scoped to
   that workspace and a minimal operation set. The raw token remains only in
   Electron main memory. Main sends the token digest, workspace ID, operations,
   and lifetime to the child over the inherited control pipe. FastAPI retains
   this grant in process memory only.
5. Electron main makes workspace HTTP calls only to the backend process it
   started. The raw capability is sent in an authorization header, never in a
   URL, request body, log, SQLite row, `.env`, or renderer storage. FastAPI
   hashes the bearer value and checks workspace, operation, expiry, revocation,
   and one-use semantics before dispatching a workspace handler.
6. Renderer code calls a fixed IPC method such as `workspace:tree` or
   `workspace:propose`. The preload exposes only those named methods—not
   `ipcRenderer`, a general HTTP proxy, arbitrary headers, or filesystem
   access. Main validates the IPC sender is the current main frame at the
   exact trusted app origin, validates the payload, maps the operation to a
   fixed backend route, and attaches the capability itself.
7. Apply authorization is single-use and bound to the approved workspace,
   operation, change-set ID, and displayed diff hash. The backend consumes it
   atomically. Reads/proposals receive only the minimum scope and short
   lifetime needed.
8. Main revokes a workspace grant on removal/disable and on backend loss. The
   backend revokes all grants and shuts down its desktop mode when the control
   pipe closes. A child restart creates a new process-local store; no old
   grant is restored from disk.

No current FastAPI route, Electron IPC channel, or workspace handler is added
by this design document.

### Request flow

```mermaid
sequenceDiagram
    participant R as React renderer
    participant P as Narrow preload
    participant M as Electron main
    participant B as Electron-managed FastAPI child

    M->>B: spawn fixed executable with private stdio pipes
    B-->>M: bounded READY frame with protocol version and loopback port
    M->>M: Create per-workspace random token; retain raw token in memory
    M->>B: GRANT frame with token digest, workspace ID, ops, TTL
    R->>P: workspace operation with typed DTO (no token)
    P->>M: invoke fixed workspace IPC channel
    M->>M: Validate sender frame/origin and DTO; resolve fixed route
    M->>B: Loopback HTTP with scoped bearer in Authorization header
    B->>B: Validate digest, workspace, operation, expiry and replay state
    B-->>M: Validated response or explicit authorization error
    M-->>P: Return response DTO only
    P-->>R: Render result (capability never returned)
```

The HTTP `Origin` header may still be checked as defense in depth, but it is
not proof of process identity and is never the authorization decision. CORS
must not be used in place of the bearer check. Renderer-side direct requests
to workspace endpoints without a capability must fail closed.

### Existing API compatibility

- Keep the current FastAPI paths and response models for Chat, Voice, Tasks,
  Reminders, and History. They remain unauthenticated unless a separate,
  reviewed requirement changes them.
- The desktop should use the managed FastAPI instance for its normal API
  traffic when managed mode is enabled, so existing features share the same
  conversations, tasks, reminders, and SQLite database rather than creating a
  second backend instance.
- In managed mode, expose the child API's non-secret loopback base URL to the
  existing API client through a narrowly scoped preload value or equivalent
  main-owned configuration. The renderer may use that URL for existing
  endpoints; it never receives a capability. A custom external API URL must
  not redirect workspace IPC away from the owned child, and workspace
  operations stay disabled when the managed child is unavailable.
- A user-selected external loopback backend may continue to serve legacy APIs
  where currently supported. It must never be silently adopted as the
  trusted workspace backend. Workspace features are disabled if the main
  process cannot establish ownership of its child backend.
- Only workspace-sensitive calls go through workspace-specific IPC. The
  renderer does not receive or store capabilities. Do not add `Authorization`
  to CORS as a substitute for this design; main-process fetch is not subject
  to renderer CORS enforcement.

## Development compatibility

Development remains Windows-first and must have a clear single-owner mode:

1. `npm run electron:dev` continues to start Vite and Electron. Electron main
   then starts FastAPI using the absolute project virtual-environment
   interpreter (currently documented as `.venv\Scripts\python.exe`) and a
   fixed module/argument list with no shell.
2. Start the backend without Uvicorn reload in this mode. Source changes to
   backend code require restarting the managed child; losing the child also
   loses all capabilities.
3. The documented standalone `python -m uvicorn app.main:app --reload`
   workflow may remain available for API-only development and legacy desktop
   use. It has no authenticated Electron relationship, so its workspace
   endpoints remain disabled.
4. If a standalone server already occupies the managed endpoint, Electron
   must not treat it as trusted or silently attach. It should clearly report
   managed-backend unavailable and disable workspace features. A port chosen
   dynamically by the child may be reported to main over the control pipe; the
   port is not a secret.
5. Developer-selected interpreter paths must be explicit and validated. Do
   not resolve `python`, `uvicorn`, or a script through an uncontrolled `PATH`
   search.

## Packaged Windows compatibility

The current installer contains the Electron frontend only; it does not
package/start Python, FastAPI, Ollama, or model assets. Therefore this design
cannot be enabled in the current package as-is.

Before packaged workspace support:

- Produce a signed/verified backend executable or otherwise bundle a pinned
  Python runtime and backend dependencies under Electron resources. The
  selected approach must include the native dependencies used by the current
  backend and be tested on a clean Windows machine.
- Resolve the backend executable only from the installed application
  resources, not from `PATH`, the current working directory, or a renderer
  setting.
- Keep user database/model/voice data outside the read-only install bundle and
  preserve the existing configured database path or document a reviewed
  migration.
- Use the same inherited-pipe bootstrap and narrow IPC proxy as development;
  do not substitute an HTTP-origin bootstrap in production.
- Verify single-instance behavior, startup readiness, graceful shutdown,
  child crash/restart revocation, installer upgrade, and existing API
  regression.
- If bundling or signature/integrity verification is not ready, packaged
  workspace operations remain disabled. Legacy API use can retain the current
  separately started backend workflow.

## Same-user malware and residual risk

The proposed design is intended to protect against browser-originated CSRF,
untrusted renderer requests, and accidental or unauthorized access without a
capability. It does not create a security boundary against malware or a
debugger running as the same Windows user. Such a process may inspect process
memory, instrument the app, or act with the user's filesystem permissions.
Short TTLs, process-local storage, one-use apply grants, and revocation reduce
exposure but cannot eliminate that same-user risk.

An Electron XSS in the trusted renderer can invoke every IPC operation
deliberately exposed to that renderer. Preserve the restrictive CSP, do not
load remote code, validate all IPC senders and inputs, and keep the IPC surface
minimal. Workspace file content remains untrusted prompt input and never
changes capability scopes.

## Required security tests before implementation can pass

Use temporary test data and a disposable fake workspace only. No real user
workspace is needed.

### Bootstrap and process ownership

- A test child receives the bootstrap/control protocol only through inherited
  pipes; the capability/digest never appears in `argv`, environment variables,
  URL, SQLite, stdout/stderr logs, or renderer storage.
- An independently started fake FastAPI server on loopback is never accepted
  as the managed child. A port conflict causes workspace authorization to
  fail closed.
- Invalid protocol version, malformed/oversized frame, duplicate bootstrap,
  wrong child state, child exit, and control-pipe EOF issue no capability or
  revoke all outstanding grants.
- After child restart, every prior capability is rejected; no capability is
  restored from persistent state.
- Launch uses a fixed executable and argument allowlist, `shell: false`, and
  does not execute user or model input.

### Authorization, scope, replay, and CSRF

- Missing, malformed, random, expired, revoked, wrong-workspace, and
  wrong-operation credentials return the documented denial status and perform
  zero workspace operations.
- An apply capability bound to a change-set ID and diff hash succeeds at most
  once, including 100 concurrent replay attempts; exactly one can succeed.
- Read/propose/apply scope combinations are tested independently. A capability
  for workspace A never authorizes workspace B.
- Renderer-originated direct HTTP requests without a bearer are denied,
  including same-origin requests. An untrusted browser Origin, form-like
  request, and preflight attempt cannot read or mutate workspace data.
- A renderer cannot access capability values through `window`, localStorage,
  sessionStorage, navigation, URL, application logs, or SQLite.

### IPC and compatibility

- Only named workspace IPC channels are exposed. No raw `ipcRenderer`, generic
  fetch, arbitrary URL/method/header, shell, or filesystem API is exposed.
- IPC rejects wrong `webContents`, non-main frames, development pages on an
  unapproved origin, packaged pages outside `jarvis://app`, malformed DTOs,
  oversized payloads, and attempts to choose a different workspace through
  request text.
- Existing Electron security assertions continue to pass:
  `contextIsolation: true`, `sandbox: true`, `nodeIntegration: false`,
  `webSecurity: true`, restrictive navigation, CSP, and RunAsNode fuse.
- Existing Chat, Voice, Tasks, Reminders, and History API regression tests
  pass unchanged in both legacy and managed-backend modes.
- Development and packaged Windows integration tests show backend readiness,
  workspace-operation denial without a grant, allowed scoped request through
  IPC, and revocation on shutdown. They must not use the microphone or real
  user project data.
- A Windows named-pipe alternative, if reconsidered, must additionally prove
  the actual DACL excludes Everyone/anonymous/other logon sessions, rejects
  remote clients, prevents pipe squatting, and does not deserialize pickle
  data. Same-user access must be reported as a limitation, not as prevented.

### Measurable go/no-go criteria

- 100% of unauthorized, expired, revoked, replayed, malformed, wrong-origin,
  wrong-workspace, or wrong-operation test requests cause **zero** workspace
  reads/writes.
- No raw capability is found in any captured argv, environment, URL,
  localStorage/sessionStorage, SQLite, stdout, stderr, or renderer IPC response.
- 100 concurrent uses of a one-use apply grant result in exactly one success
  and 99 denials.
- Child loss or control-pipe closure revokes all grants before any later
  workspace request can succeed.
- All existing relevant backend/frontend regression tests pass; clean Windows
  development and packaged smoke tests both pass.

## Recommendation and stop condition

Proceed only with the **design** of an Electron-owned backend child,
inherited-pipe capability grants, and fixed workspace-only IPC. Do not
implement it in Phase 0B without approval, and do not enable workspace reads
or writes now. Phase 0B is **not passed** until an end-to-end development and
packaged bootstrap is implemented and all required tests pass. If backend
packaging or pipe ownership cannot be demonstrated, keep workspace
functionality disabled and retain only non-workspace APIs.

## References

- [Electron Security tutorial](https://www.electronjs.org/docs/latest/tutorial/security)
- [Electron IPC tutorial](https://www.electronjs.org/docs/latest/tutorial/ipc)
- [Node.js Child Process API](https://nodejs.org/api/child_process.html)
- [Node.js IPC support (`net`)](https://nodejs.org/api/net.html#ipc-support)
- [Windows named-pipe security and access rights](https://learn.microsoft.com/en-us/windows/win32/ipc/named-pipe-security-and-access-rights)
- [Python multiprocessing listeners and clients](https://docs.python.org/3/library/multiprocessing.html#listeners-and-clients)
