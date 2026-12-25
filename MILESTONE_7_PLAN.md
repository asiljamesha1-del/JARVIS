# Milestone 7 Plan: Advanced AI Agent System

## Existing architecture

- `app/main.py` builds the FastAPI application and wires shared conversation,
  task, reminder, and voice services into `application.state`.
- `app/api/chat.py` owns the existing chat pipeline: it validates or creates a
  conversation session, stores user/assistant messages, extracts a validated
  `TaskIntent`, delegates task/reminder operations to `TaskTool`, and otherwise
  calls `chat_with_jarvis`.
- `app/services/ai_service.py` calls local Ollama using the configured model,
  bounded conversation history, and a multilingual system prompt.
- `app/services/task_intent_service.py` asks Ollama for validated task/reminder
  intent and includes deterministic handling for selected reminder phrases.
- `app/tools/task_tool.py` is the shared task/reminder command handler. It
  reuses `TaskRepository`, `TaskService`, and `ReminderService`; task deletion
  already uses a session-bound, expiring confirmation code.
- `app/tasks/` and `app/reminders/` define repository protocols and SQLite
  implementations. Both share the configured SQLite database with conversation
  storage. Reminder dispatch is handled by `ReminderScheduler`.
- `app/voice/` provides provider protocols and a `VoiceOrchestrator`; voice
  commands call the existing `/api/chat` route rather than creating a parallel
  task or conversation path.
- The agent orchestrator, planner, registry, four specialized agents, and
  SQLite execution-history repository are implemented.
- Tests use `unittest`, FastAPI `TestClient`, temporary SQLite databases, and
  mocked Ollama/provider responses. The backend suite had 74 tests passing
  before wake-word API tests were added; rerun the full suite for the current
  count.

## Proposed agent architecture

1. Define typed run, lifecycle, plan-step, request, and response models.
2. Add an `AgentRegistry` that owns descriptors and handlers. Routing resolves
   an intent capability from the registry; the central orchestrator does not
   contain a per-agent dispatch chain.
3. Implement conversation, task, reminder, and planning agents:
   - Conversation delegates to the existing Ollama chat service and shared
     conversation repository.
   - Task and reminder agents delegate to the existing validated
     `TaskIntent`/`TaskTool` behavior and repositories/services.
   - Planning asks the configured local Ollama model for a bounded JSON plan.
     Pydantic validation and registry allowlisting reject unknown agents,
     invalid dependencies, and oversized plans. Plans cannot contain code or
     shell commands.
4. Implement a central asynchronous run orchestrator. Each run has a UUID,
   lifecycle stage/status, timeout, cancellation handling, and result/error
   validation. Multi-step plans and destructive task deletion wait for
   approval before execution.
5. Add a SQLite execution-history repository using the existing database path.
   Persist only the requested run fields and bounded plan/result data. Mark
   interrupted pending/running runs failed on startup; leave approval-pending
   runs available for an explicit decision.
6. Add `/api/agents` and `/api/agent/*` routes without modifying existing chat,
   task, reminder, or voice endpoint contracts.

## Files to create or modify

### Create

- `app/models/agent.py` — Pydantic API/lifecycle models.
- `app/agents/base.py` — agent protocol and execution context.
- `app/agents/registry.py` — typed registry and discovery.
- `app/agents/conversation_agent.py`
- `app/agents/task_agent.py`
- `app/agents/reminder_agent.py`
- `app/agents/planning_agent.py`
- `app/agents/run_repository.py` — persistence protocol.
- `app/agents/sqlite_run_repository.py` — SQLite implementation.
- `app/api/agents.py` — discovery and run endpoints.
- `tests/test_agents_api.py` and focused agent/repository tests — lifecycle,
  routing, approvals, cancellation, persistence, invalid input, and regression.
- `AGENT_ARCHITECTURE.md` — architecture and API usage/security reference.
- `app/voice/wake_word.py` and `tests/test_wake_word.py` — optional local
  openWakeWord model management and loopback inference transport tests.
- `frontend/src/services/wakeWord.ts`, `frontend/src/hooks/useWakeWord.ts`,
  and `frontend/public/wake-capture-processor.js` — user-opt-in microphone
  capture, background PCM processing, and voice command lifecycle.

### Modify

- `app/services/orchestrator.py` — central routing and run lifecycle.
- `app/services/planner.py` — bounded Ollama plan generation and validation.
- `app/main.py` — construct and expose registry, run repository, and
  orchestrator; initialize the new table during the existing lifespan.
- `README.md` — link the agent API/architecture documentation and test/run
  commands.
- `.env.example` — document the optional agent execution timeout if present.
- `app/core/config.py`, `app/api/voice.py`, and `app/main.py` — model path,
  local wake-word status/download/WebSocket routes, and service wiring.
- `frontend/src/context/AppContext.tsx`, `frontend/src/pages/SettingsPage.tsx`,
  and `frontend/electron/main.cjs` — app-wide opt-in controls and restricted
  Electron microphone permission handling.

The backend adds `openwakeword` for offline inference. Audio stays in-process
or on the loopback connection; no cloud inference dependency is introduced.
The optional model files are fetched only after a Settings action and license
acknowledgment.

## API design

- `GET /api/agents` lists registered agent descriptors.
- `GET /api/agents/{agent_id}` returns one descriptor or `404`.
- `POST /api/agent/execute` creates a run and returns `202 Accepted` with its
  run/session IDs and initial status.
- `GET /api/agent/runs` returns bounded recent history and optional status
  filtering.
- `GET /api/agent/runs/{run_id}` returns persisted status and result or `404`.
- `POST /api/agent/runs/{run_id}/cancel` cancels work before the execution
  phase, or an approval-pending run; it refuses unsafe interruption once an
  action is executing.
- `POST /api/agent/runs/{run_id}/approve` requires an explicit approval body,
  then queues the approved run for execution.
- `POST /api/agent/runs/{run_id}/reject` records rejection and cancels the
  pending run.

Request and response bodies use Pydantic. Chat sessions are preserved and
created through the existing conversation repository. Existing `/api/chat`,
task, reminder, and voice routes remain unchanged.

## Database changes

Add one `agent_runs` table to the configured SQLite database. It stores a run
UUID, session UUID, bounded user request, selected agent, serialized validated
plan/route state, lifecycle status/stage, approval status, timestamps, result,
and sanitized error information. Add indexes for creation time and status.
Use parameterized SQL and JSON serialization; no LLM-generated SQL is accepted.
On initialization, mark stale pending/running records as failed after a process
restart. Do not alter conversation, task, reminder, or voice tables.

## Security considerations

- Agent discovery uses a registry allowlist; plans cannot select unregistered
  handlers.
- LLM output is untrusted input. Validate plan shape, step count, agent IDs,
  dependencies, and request lengths before execution.
- Only fixed application handlers run. No arbitrary shell, Python, SQL, file,
  payment, publishing, or deployment tool is registered.
- Task operations continue through `TaskTool` and existing repository/service
  validation. Destructive task deletion additionally waits for the agent-run
  approval endpoint and retains the existing session-bound chat confirmation.
- Multi-step plans require explicit approval before any step executes.
- Never pass settings, environment variables, credentials, or secrets into
  agent contexts or Ollama prompts.
- Apply bounded request sizes, run timeouts, safe error responses, and
  cancellation restrictions for the active execution phase.
- Wake-word listening is disabled by default, requires a user action and
  microphone permission, accepts one approved app-origin WebSocket listener,
  rejects non-PCM frames, and never persists raw audio.
- Electron permits audio-only media access from the JARVIS application origin
  after a user-confirmed prompt. Camera access and untrusted origins are denied.
- The upstream openWakeWord code is Apache-2.0, but pretrained model assets
  (including “Hey JARVIS”) are CC BY-NC-SA 4.0 and are not redistributed by
  this project. Users must review those restrictions before downloading.

## Testing strategy

- Unit-test registry uniqueness, descriptor lookup, capability-based routing,
  plan validation, dependency rules, lifecycle transitions, and permission
  gates.
- Use temporary SQLite databases to verify run history, status updates,
  filtering, recovery of interrupted runs, cancellation, approval, and
  rejection.
- Use mocked Ollama responses for intent and plan generation; clearly label
  these as mock-based tests.
- Exercise the new API with FastAPI `TestClient`, including invalid IDs,
  invalid bodies, unavailable providers, and existing session continuity.
- Run all existing and new tests with
  `python -m unittest discover -s tests -v`, plus
  `python -m compileall -q app tests`.
- A real Ollama smoke test is optional and will only be reported if actually
  run; mocked tests are not evidence of live model execution.
