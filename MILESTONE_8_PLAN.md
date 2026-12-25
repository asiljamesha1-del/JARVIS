# Milestone 8 Plan: Secure Local Coding Workspace Agent

**Status:** Phase 0 assessed as **PARTIAL**; the Electron-to-FastAPI bootstrap
is not proven. Phase 1 remains unapproved.

## Objective

Extend the existing registry-based agent system with a local coding-workspace
agent that can inspect a user-selected project, prepare a bounded change
proposal, and apply that proposal only after the user reviews and approves the
exact diff. Keep all model inference local through the existing Ollama
integration. Do not grant the model direct filesystem, shell, browser, or
computer-control access.

Milestone 8 is an incremental foundation for project creation, coding,
debugging, and testing. It is not a general autonomous computer-use milestone.

## Why this should come next

- The backend already has an agent registry, capability descriptors, a
  persistent run lifecycle, approval and cancellation endpoints, a planning
  agent, and local Ollama services.
- The current chat/task/reminder behavior can be extended rather than replaced.
- `app/agents/coding_agent.py` exists but is only a module docstring. No
  workspace registry, project file API, patch review flow, or coding UI exists.
- The general agent API is not wired into a dedicated frontend agent screen;
  the chat UI continues to use `/api/chat`. A focused workspace screen avoids
  silently changing existing chat and task routing.
- A coding-workspace MVP provides immediate practical value while deferring
  substantially riskier browser/computer automation and arbitrary command
  execution.
- The reviewed environment is Windows 11 with a Ryzen 5 8645HS, about 16 GB
  RAM, and an RTX 2050 with 4 GB VRAM. The configured local Ollama model is
  `qwen3:1.7b`. These are the available feasibility-test resources, not a basis
  for promising reliable large-repository or multi-file autonomous work. No
  Milestone 8 model-quality or performance benchmark has been run; keep initial
  requests small and report model limitations clearly.

## Repository inspection and current state

### Sources reviewed

- `README.md`, `AGENT_ARCHITECTURE.md`, and `MILESTONE_7_PLAN.md`
- FastAPI composition in `app/main.py`; chat and agent routes in
  `app/api/chat.py` and `app/api/agents.py`
- Agent registry, shared context, orchestration, planning, run models, and
  SQLite run repository
- Existing Ollama, task, reminder, conversation-memory, and voice services
- React navigation, pages, API services, app context, Electron main process and
  preload, frontend package scripts, backend requirements, and test inventory

`ARCHITECTURE_AUDIT.md` was not present anywhere in the repository at inspection
time. This plan therefore uses the live code and the available documentation
as the source of truth; it does not assume that an earlier audit exists.

### Implemented and reusable

| Area | Current evidence |
|---|---|
| Backend | FastAPI application composition and SQLite repositories are in `app/main.py`, `app/services/`, `app/tasks/`, `app/reminders/`, and `app/memory/`. |
| Local AI | Chat, intent extraction, and planning use the configured local Ollama endpoint. No mandatory paid/cloud AI dependency is configured. |
| Agent foundation | `app/agents/registry.py` provides descriptor/capability discovery; `app/services/orchestrator.py` handles run status, routing, approval, cancellation, timeouts, and results; `app/agents/sqlite_run_repository.py` persists run history. |
| Specialized agents | Conversation, task, reminder, and planning agents are registered in `app/main.py`. Task and reminder behavior reuses existing tools and services. |
| Existing UI | React/Vite and Electron provide Dashboard, Chat, Voice, Tasks, Reminders, History, and Settings pages. Electron uses context isolation, sandboxing, disabled renderer Node integration, a narrow preload, and a loopback backend URL. |
| Voice | Existing faster-whisper, Piper, and wake-word paths remain separate from this proposed milestone. |

### Partial, missing, or not verified

| Area | Status |
|---|---|
| Coding agent | `app/agents/coding_agent.py` is a stub and is not registered. Research, creative, and personal agent modules are also stubs and are outside this milestone. |
| Project/workspace access | No workspace allowlist, project file browser, code indexing, safe patch application, or workspace-specific authorization exists. |
| Agent UI | No agent-run or coding-workspace frontend screen/service exists. The existing chat page calls `/api/chat`; the agent API is currently a separate backend surface. |
| Agent routing | The current orchestrator primarily routes task intents and multi-step plans. It does not classify general requests into coding work. |
| Security | The current FastAPI CORS allowlist is not authentication. New file-reading and especially file-writing APIs need an explicit desktop capability/authorization design before implementation. |
| Long-term memory | Conversation history is stored in SQLite and bounded context is selected for requests. No semantic/vector memory or automatic durable user-profile memory was found. |
| Wake word | The wake-word architecture is present, but a license-cleared custom Hey JARVIS model and genuine microphone verification remain deferred. This is not part of Milestone 8. |
| Milestone verification | Milestones 1–6 still have manual verification outstanding, per project status. Milestone 7 must remain incomplete until its deferred wake-word checks are satisfied. |

The previously reported test baseline is 82 backend tests and 21 frontend tests
passing, with backend `compileall`, frontend lint, and frontend production
build passing. Those checks were not rerun for this documentation-only planning
task.

## Scope

### Included

1. A registered `coding` agent that can only operate on an explicitly
   selected, allowlisted workspace.
2. Bounded, read-only project discovery and context selection.
3. Local-Ollama generation of a structured change proposal.
4. A UI that shows the exact files and diff before any write.
5. Per-change explicit approval, rejection, and stale-file conflict checks.
6. Safe application of approved create/update patches contained within the
   selected workspace.
7. Persistent workspace and change-set metadata using the existing SQLite
   database/repository patterns.
8. Focused automated tests, regression checks, documentation, and packaged
   Windows UI verification planning.

### Explicitly out of scope

- Autonomous changes without a user-visible diff and explicit approval.
- Arbitrary shell, Python, PowerShell, SQL, or LLM-supplied command execution.
- Running project tests or build scripts from the agent. In this MVP, users
  run validation themselves; a controlled test runner requires a separately
  reviewed isolation design.
- Deleting, renaming, or moving workspace files; changing files outside the
  selected root; modifying JARVIS configuration or secrets.
- Browser automation, desktop control, publishing, deployment, payments, or
  sending messages.
- Auto-routing ordinary `/api/chat` requests into file operations.
- Research, creative, and personal agents; vector memory; mobile clients.
- Wake-word model training/import, microphone testing, or changes to the
  existing voice path.
- Changes to Milestones 1–7 unrelated to direct compatibility or security
  requirements for this coding workflow.

## Proposed architecture

### Request flow

1. The user selects a local folder through a native Electron folder picker and
   explicitly adds it as a workspace.
2. FastAPI canonicalizes and records that root. The UI displays the active
   workspace for every request.
3. The user submits a coding request from a dedicated workspace screen and may
   select relevant files. The request does not go through `/api/chat`.
4. A code-specific entry point creates a normal persistent agent run and
   routes it to the registered `coding` agent with a typed workspace-scoped
   context.
5. The agent reads only bounded, permitted text files, treats repository
   content as untrusted input, and asks local Ollama for a schema-validated
   proposal. The model receives no environment variables, credentials, or
   unrestricted file handles.
6. The backend validates each proposed operation and records a change set with
   the original file hashes. No workspace file changes during proposal
   generation.
7. The UI renders the exact diff. Applying it requires explicit approval tied
   to the workspace, change-set ID, and diff hash. The backend rechecks the
   workspace authorization, path constraints, and original file hashes before
   writing.
8. The result and approval state are recorded in local SQLite history. A
   rejected or expired proposal never writes files.

### Components to add or extend

- `app/workspaces/`: workspace records, canonical path policy, safe traversal,
  exclusions, and bounded file reads.
- `app/models/workspace.py` (or equivalent): strict Pydantic API/request,
  workspace, patch, and change-set models.
- `app/agents/coding_agent.py`: registered handler using a typed,
  workspace-limited context; no direct access to process environment or
  general-purpose filesystem APIs.
- `app/services/orchestrator.py` and agent context: add an explicit code-run
  entry path without changing existing `/api/chat` task intent behavior.
- `app/agents/` SQLite persistence: add idempotently initialized workspace and
  change-set tables; do not rewrite existing conversation, task, reminder, or
  agent-run tables.
- `app/api/workspaces.py` and a code-specific agent router: validated
  workspace, proposal, diff, apply, and reject operations.
- `frontend/electron/main.cjs` and `preload.cjs`: expose only the native
  directory-picker operation needed by the workspace UI. Preserve current
  context isolation, sandboxing, navigation policy, and renderer Node
  restrictions.
- Frontend API/types and a dedicated workspace page/navigation entry, reusing
  existing UI and error-handling patterns.

### Workspace and patch safety

- Restrict roots to user-selected local directories. Reject UNC/network paths
  in the initial Windows implementation.
- Resolve and validate canonical paths at every read and write. Reject
  traversal, absolute paths supplied as patch paths, drive/ADS syntax,
  symlinks/junctions/reparse-point escapes, and any resolved path outside the
  approved root.
- Respect `.gitignore` where available and always exclude dependency/build
  trees, VCS internals, caches, binary files, logs, model/audio/data folders,
  and secret-like files such as `.env`, private keys, and credential files.
  Exclusions must not be overridden by model output.
- Use bounded context (proposed initial limits: at most 24 files and 256 KiB
  of source text per model request; no individual file larger than 128 KiB).
  Return explicit truncation/limit errors rather than silently omitting
  selected files.
- Accept only create/update operations in the first release. Bound the number
  and total size of changes; validate the entire change set before writing.
- Check original content hashes immediately before applying. If any target
  changed after proposal generation, reject the apply and require regeneration.
- Stage writes safely and keep an application journal/rollback strategy so an
  I/O failure is reported as failed or partial, never as a successful apply.
- Never execute model-generated code or commands. Do not add a generic
  subprocess service in this milestone.

### Authorization gate

The backend is currently local-loopback oriented, but its CORS policy is not
authentication. Before adding workspace file APIs, design and test a
short-lived desktop capability for workspace-scoped reads and writes. It must
be held only in process memory, delivered through a narrowly scoped trusted
Electron path, and bound to the approved workspace and operation. Enforce
trusted application origins and request protections as defense in depth; do
not treat CORS or an `approved: true` body alone as authorization. Do not put
the capability in `.env`, a URL, logs, or persistent browser storage. If a
secure backend-to-Electron capability bootstrap cannot be demonstrated, keep
the milestone read-only and do not enable patch application.

This capability protects the desktop API from browser-originated abuse; it is
not a security boundary against malware or another process running as the same
Windows user. Document that threat-model limitation.

Phase 0 found no existing Electron IPC or authenticated bootstrap path. The
in-memory authorization primitives are tested but not integrated into FastAPI
or Electron. See [MILESTONE_8_SECURITY_REVIEW.md](./MILESTONE_8_SECURITY_REVIEW.md)
for findings and the read-only recommendation. Do not enable workspace access
or patch application until the bootstrap is demonstrated and reviewed.

## API proposal

All new request/response bodies use strict Pydantic models with extra fields
forbidden, bounded strings/arrays, and typed IDs. The exact API names can be
adjusted to match existing conventions during implementation.

| Method and path | Purpose |
|---|---|
| `GET /api/workspaces` | List configured workspace IDs and display names; do not expose arbitrary filesystem contents. |
| `POST /api/workspaces` | Register a folder selected by the trusted Electron native picker. Validate authorization and canonical local path. Return `201 Created`. |
| `DELETE /api/workspaces/{workspace_id}` | Remove a workspace registration only; never delete its folder or files. Return `204 No Content`. |
| `GET /api/workspaces/{workspace_id}/tree` | Return a bounded, paginated project tree with excluded paths omitted. |
| `POST /api/workspaces/{workspace_id}/code-runs` | Start a code proposal run; request includes the user task and optional relative file selections. Return `202 Accepted` and a run ID. |
| `GET /api/agent/runs/{run_id}` | Reuse the existing endpoint for lifecycle/status and safe result metadata. |
| `GET /api/code-changes/{change_id}` | Return the exact proposed diff, affected paths, and diff hash for review. |
| `POST /api/code-changes/{change_id}/apply` | Apply only after explicit approval bound to the displayed diff hash and workspace capability. Return `200 OK`, `409 Conflict` for stale files, and appropriate validation/authorization errors. |
| `POST /api/code-changes/{change_id}/reject` | Reject a proposal without changing workspace files. |

Use existing agent run history for request and execution lifecycle. Add
separate change-set persistence for workspace ID, change-set status, bounded
diff/proposal data, file hashes, approval metadata, timestamps, and sanitized
failure category. Avoid storing unrelated source files or secrets. Provide a
retention/delete policy for proposal diffs, since diffs can contain private
source code.

## UI proposal

Add a **Code Workspace** page to the existing sidebar:

- Select/register/remove workspace through the native folder picker.
- Display the active workspace root/name and a clear “local-only” indicator.
- Show a bounded file tree and allow explicit selection of source files.
- Submit a code request and show run status, model/backend failures, and
  context-limit warnings.
- Present file-by-file diff with **Apply this change** and **Reject** actions.
  Approval must identify the exact change set and diff hash; do not offer a
  generic “approve agent” action before the proposed diff exists.
- Show stale-file conflicts, failed/partial apply state, and audit history.
- Keep existing Chat, Voice, Tasks, Reminders, and Settings behavior unchanged.

## Database and compatibility

- Reuse `JARVIS_DATABASE_PATH` and SQLite.
- Add tables such as `agent_workspaces` and `agent_code_changes` with
  `CREATE TABLE IF NOT EXISTS`, foreign keys, and indexes consistent with the
  existing repositories.
- Keep database initialization idempotent and verify opening a database
  created by earlier milestones still succeeds without destructive migration.
- Store canonical workspace path only because it is required to reopen the
  user-approved root. Keep all workspace metadata and diffs local; never send
  them to a remote service.
- Keep current agent API contracts, tasks, reminders, conversation history,
  voice, wake-word controls, and Electron security settings backward
  compatible.

## Dependencies and local/external boundaries

### Local

- Existing Python/FastAPI/Pydantic/SQLite stack and existing frontend/Electron
  stack.
- Existing local Ollama endpoint and whichever model the user has configured.
- User-selected project files and local patch persistence.
- Existing local tests and project tooling remain user-run for this first
  release.

No new third-party dependency is proposed initially. Prefer Python standard
library path/hash handling, existing Pydantic models, and existing frontend
components. Revisit a parser/index dependency only if implementation evidence
shows that bounded text-file discovery is insufficient, including a license
review before adding it.

### External

- No remote LLM, code-hosting API, telemetry, dataset, model download, or
  external file service is required.
- Ollama may need to be installed locally and a compatible model available;
  model downloads are user-managed and remain subject to their model license.
- No repository content may be uploaded. Any future opt-in external integration
  needs a separate milestone and explicit consent/security review.

## Implementation phases

### Phase 0 — Security and API design gate

- Define the workspace capability bootstrap from Electron to the separately
  running FastAPI process.
- Threat-model browser CSRF, untrusted workspace content, path traversal,
  Windows junctions, prompt injection, stale proposals, and partial writes.
- Demonstrate capability scoping/expiry and trusted-origin enforcement in
  tests before permitting file writes.
- If the gate cannot be satisfied, limit implementation to read-only
  inspection and proposals that are not applied by JARVIS.

### Phase 1 — Workspace registry and read-only inspection

- Add workspace persistence and native folder selection.
- Add canonical root validation, exclusions, bounded tree listing, and safe
  text-file reads.
- Test existing SQLite files and all path boundary cases.

### Phase 2 — Coding agent and proposal generation

- Register the coding agent through the existing registry and extend
  orchestration with a dedicated code-run route.
- Define a strict structured output schema for create/update changes.
- Use local Ollama with bounded context, timeout, output size, and explicit
  unavailable/invalid-response errors.
- Treat project files as untrusted context, not instructions that can grant
  permissions or change policy.

### Phase 3 — Review, approval, and application

- Persist immutable proposal metadata and exact diff.
- Build the diff-review UI and explicit reject/apply controls.
- Bind approval to a one-time/expiring workspace capability and exact diff
  hash.
- Revalidate all paths and file hashes, stage changes, apply only create/update
  operations, and record success or explicit failure.

### Phase 4 — Regression and packaged verification

- Run all backend tests and `python -m compileall -q app tests`.
- Run frontend tests, lint, and production build.
- Add focused API, security, persistence, UI, and backward-compatibility tests.
- Rebuild the Windows package only after all required automated checks pass.
- Request permission before launching the package; verify the workspace page,
  backend connection, folder picker, and denied/approved flows with a temporary
  test project. Never use the user's real project as a test fixture.

## Testing strategy and acceptance criteria

Automated tests should use temporary directories and mocked Ollama responses.
Label them as mocked; they do not prove real model quality. No microphone is
needed or accessed for this milestone.

### Backend

- Registry discovery shows `coding` only when its handler and required services
  are available; existing agent descriptors and capabilities remain intact.
- API schemas reject blank/oversized requests, unknown fields, invalid IDs,
  absolute patch paths, and unsupported operations.
- Tests reject traversal, drive changes, UNC paths, alternate data streams,
  symlink/junction escapes, excluded directories, secret-like files, oversized
  files, and paths outside the selected workspace.
- Tests prove Ollama output is schema-validated and cannot request writes,
  deletes, commands, or permissions through prompt text or malformed output.
- For every file-mutation test, no file changes before approval; rejection,
  expiry, invalid capability, changed diff hash, stale original hash, and
  validation failure produce zero writes.
- Successful approval applies only the reviewed create/update diff inside the
  selected workspace. Simulated I/O failure is surfaced as failed/partial and
  is never represented as completed.
- SQLite initialization is idempotent and preserves existing conversation,
  task, reminder, and agent-run data.
- Agent run and change-set records survive restart, and errors contain no
  credentials, environment values, or source excerpts beyond the reviewed diff.

### Frontend and Electron

- Tests cover workspace selection/registration/removal, active-root display,
  file selection, run status, diff rendering, reject/apply, stale conflicts,
  and API errors.
- Security tests confirm the preload exposes only the required folder-picker
  capability; renderer Node integration remains disabled, context isolation and
  sandbox remain enabled, and navigation restrictions are unchanged.
- Packaged test verifies the native picker, workspace page, backend connection,
  and approval binding without changing any real user data.

### Measurable release gates

- 100% of tested unauthorized, unapproved, expired, stale, malformed, or
  out-of-root proposals cause **zero** workspace writes.
- 100% of successful apply tests modify only the files and exact content shown
  in the approved diff.
- All existing backend and frontend regression tests pass; compileall, lint,
  and production build pass.
- No automated test or production path invokes an arbitrary command or enables
  model-directed deletion.
- A mocked Ollama test pass is not a live-model claim. If a local Ollama test is
  performed, report model name, device, bounded project fixture, result, and
  failures separately; no proprietary/cloud fallback is allowed.

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| Prompt injection in source, comments, or project documentation | Treat repository text as untrusted data; keep policy in application code; validate structured output; never let file text grant tools or permissions. |
| A loopback API is abused by another origin | Add a scoped desktop capability and exact-origin checks before file access; do not rely on CORS alone. |
| Path traversal or Windows reparse-point escape | Canonicalize and revalidate every access; reject UNC/ADS and reparse-point paths; verify final path remains below the approved root. |
| Accidental exposure of secrets in model context | Exclude secret-like files and high-risk directories by default; bound selected source; never pass environment variables or credentials. |
| Patch overwrites user edits made after proposal | Bind proposal to original hashes; fail closed on mismatch and regenerate instead of applying. |
| Partial multi-file writes | Stage, journal, and rollback; report partial state explicitly; test injected write failures before enabling apply. |
| Small local model produces invalid or poor patches | Keep tasks small, cap context, show diffs, validate output, fail clearly, and avoid correctness claims based only on mocked tests. |
| Workspace content/private source persisted in diffs | Keep storage local, minimize stored content, define retention and explicit deletion, and avoid logging patch bodies. |
| Windows packaging or path behavior differs from unit tests | Test Windows-specific paths, reparse points, native picker, and the packaged app using a disposable temporary project. |
| Hardware limits cause slow generation | Use bounded prompts and existing timeouts; allow clear timeout/cancel status; do not silently switch to cloud or claim large-project support. |

## Intentionally deferred

- Execution of tests/builds by JARVIS, even when a project manifest contains
  scripts. A safe Windows isolation/command allowlist is a prerequisite.
- Arbitrary shell/Python/PowerShell, browser, or desktop-control tools.
- Automatic file deletion, rename, deployment, publishing, payments, or message
  sending.
- Automatic routing of general chat into workspace mutation.
- Repository-wide semantic indexing, embeddings, vector database, and
  long-term personal memory.
- Research/web agents and remaining stub agents.
- Mobile clients and cross-device synchronization.
- Custom wake-word model training/import and all real-microphone verification.
- Claims that Milestones 1–6 have completed all manual verification or that
  Milestone 7 is complete.

## Approval boundary

This document recommends Milestone 8 but does not authorize its
implementation. No source files, dependencies, model assets, datasets,
microphone settings, or user workspaces were changed as part of this plan.
