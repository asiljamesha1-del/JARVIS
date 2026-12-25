# JARVIS Agent Architecture

## Components

- **Agent registry** (`app/agents/registry.py`) publishes typed descriptors and
  maps capabilities to registered handlers. The orchestrator dispatches by
  capability rather than a hard-coded agent chain.
- **Conversation agent** sends bounded session history to the existing local
  Ollama chat service. Its user and assistant messages are stored through the
  existing conversation repository.
- **Task and reminder agents** use the existing `TaskTool`, task repository,
  `TaskService`, and `ReminderService`. They do not create a second task or
  reminder implementation.
- **Planning agent** asks the configured local Ollama model for a small JSON
  plan. The plan is validated against registered agent IDs, request/step
  limits, and earlier-step dependencies. It cannot run code, shell commands,
  SQL, or unregistered tools.
- **Agent orchestrator** assigns each request a run ID, tracks lifecycle
  stages/status, routes supported task intent, applies approval checks, applies
  a configurable timeout, validates results, and stores safe run history.
- **SQLite run repository** adds an `agent_runs` table to the existing
  `JARVIS_DATABASE_PATH` database. It does not modify existing conversation,
  task, or reminder tables.

The agent registry's `available` field means that a handler is registered and
enabled. It does not probe Ollama or guarantee a model is currently reachable.

## Agents and capability routing

| ID | Capabilities | Execution |
|---|---|---|
| `conversation` | `intent:none` | Existing context-aware Ollama chat |
| `task` | Task intent actions | Existing `TaskTool` and `TaskService` |
| `reminder` | Reminder intent actions | Existing `TaskTool` and reminder engine |
| `planning` | `request:multi_step` | Plan generation only; plan steps execute through other registered agents |

Task intent is extracted from the run's conversation context using the existing
structured Ollama intent service. Tamil, English, Hindi, Urdu, and Tanglish
language handling remains in the existing prompt, task tool, and chat service.
Planning is conservatively triggered by explicit sequencing phrases. A plan
must be approved before any of its steps run.

## Lifecycle and status

Stages: `request_received`, `intent_analysis`, `plan_generation`,
`agent_selection`, `permission_check`, `execution`, `result_validation`,
`awaiting_approval`, `completed`, `failed`, `cancelled`.

Run statuses: `pending`, `running`, `awaiting_approval`, `completed`, `failed`,
`cancelled`. Approval status is tracked separately as `not_required`, `pending`,
`approved`, or `rejected`.

Runs are asynchronous. `POST /api/agent/execute` returns `202 Accepted`; poll
`GET /api/agent/runs/{run_id}` for completion. Pending/running records left by
a process restart are marked failed; approval-pending runs are retained.
Cancellation is supported before an agent action begins and while awaiting
approval. It is rejected during agent execution/result validation because
interrupting a task/reminder write could leave its outcome uncertain.

## API

### Discover agents

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/agents
Invoke-RestMethod http://127.0.0.1:8000/api/agents/task
```

### Submit and poll a request

```powershell
$run = Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/api/agent/execute `
  -ContentType 'application/json' `
  -Body '{"request":"Show my pending tasks."}'

Invoke-RestMethod "http://127.0.0.1:8000/api/agent/runs/$($run.run_id)"
```

Pass `"session_id":"<UUID>"` in the execute body to continue an existing
conversation. Omit it to create a session. The user request and final assistant
response are added to the same conversation history used by `/api/chat`.

### List execution history

```powershell
Invoke-RestMethod 'http://127.0.0.1:8000/api/agent/runs?limit=20'
Invoke-RestMethod 'http://127.0.0.1:8000/api/agent/runs?status=failed'
```

### Approve, reject, or cancel

Multi-step plans and explicit task deletion requests enter
`awaiting_approval`. Approve a run with an explicit true value:

```powershell
Invoke-RestMethod -Method Post `
  -Uri "http://127.0.0.1:8000/api/agent/runs/$($run.run_id)/approve" `
  -ContentType 'application/json' `
  -Body '{"approved":true}'
```

For deletion, approval authorizes the task agent to proceed to the existing
session-bound confirmation prompt. Actual deletion still requires the exact
`DELETE <code>` confirmation through the same conversation session, retaining
the current `/api/chat` safety behavior.

Reject or cancel a run without executing its pending plan:

```powershell
Invoke-RestMethod -Method Post `
  "http://127.0.0.1:8000/api/agent/runs/$($run.run_id)/reject"

Invoke-RestMethod -Method Post `
  "http://127.0.0.1:8000/api/agent/runs/$($run.run_id)/cancel"
```

## Security boundaries

- LLM responses are untrusted. Pydantic validation and registry allowlisting
  happen before plan execution.
- No agent receives environment variables, Ollama credentials, or secrets.
- No arbitrary SQL, shell, Python, file, payment, publishing, or deployment
  executor is registered.
- Task mutations continue to use validated `TaskIntent` and existing
  `TaskTool` checks. A task delete additionally requires run approval and the
  existing one-time session confirmation code.
- Plan steps are limited to eight and are all preflight-routed before the first
  step executes. An approved plan can still have partial effects if a later
  registered service fails; completed step results remain in run history.
- User request text is persisted because execution history requires it. It is
  length-bounded; secrets should not be included in assistant requests.
- Run errors returned by the API are sanitized and do not include exception
  messages, settings, or credentials.

## Configuration and verification

`JARVIS_AGENT_EXECUTION_TIMEOUT_SECONDS` sets the per-run timeout (default
`120`). No new package is required.

Run the backend tests and compile check:

```powershell
python -m unittest discover -s tests -v
python -m compileall -q app tests
```

Planner and routing tests use mocked Ollama responses. They do not prove that a
real local model is installed, reachable, or returns usable plans. A live
Ollama check is reported separately only when run.

## Optional always-on voice activation

The app-wide wake listener is separate from the page-scoped manual recording
controls. It is disabled by default and starts only after the user enables it
in Settings and grants microphone permission. Electron limits media permission
to audio requests from the JARVIS origin and displays a confirmation prompt.
Global mute stops the microphone tracks; Settings also allows wake listening to
be disabled.

The renderer's single `MediaStream` is consumed by an `AudioWorklet`, converted
to 16 kHz signed 16-bit PCM, and sent in 80 ms frames over a loopback-only
WebSocket (`/api/voice/wake/listen`). FastAPI validates the app origin, permits
one active listener, and passes frames to the local `WakeWordService`. Raw
frames are not stored. On detection, the same stream is reused by `MediaRecorder`
for a bounded command capture; existing `/api/voice/command` performs local
faster-whisper transcription, existing chat/agent services, and Piper output.
The listener is paused while recording, processing, or speaking. The global
Interrupt button stops synthesized playback. A short silence after speech,
five seconds without speech, and a twelve-second maximum return capture to
standby; a disconnected microphone is retried with bounded backoff.

Configure `JARVIS_WAKE_WORD_MODEL_DIR` to change the default
`data/models/openwakeword` asset directory. `GET /api/voice/wake/status` reports
dependency/model availability. A model is reported ready only after it loads
and returns a finite score in range for an 80 ms silent PCM frame. This is a
runtime sanity check, not a license check or a measure of wake-word accuracy.
`POST /api/voice/wake/model` downloads upstream model files only after the user
acknowledges their license in Settings; audio is never sent to the download
host. The openWakeWord implementation is Apache-2.0, while its included
pretrained models are **CC BY-NC-SA 4.0** because of their training data.
They are not bundled or redistributed. That license restricts commercial use;
users must review attribution/share-alike requirements before use or
redistribution.

There is no custom-model importer or trainer in JARVIS. A user needing
different terms can follow the [upstream custom-model training
workflow](https://github.com/dscripka/openWakeWord#training-new-models) using
only data, synthesis tools, and feature assets for which they have verified
the rights. The current loader requires a compatible openWakeWord ONNX set
named `hey_jarvis_v0.1.onnx`, `embedding_model.onnx`, and
`melspectrogram.onnx` in the configured model directory; the classifier must
return the `hey_jarvis_v0.1` score. Each model component's license must be
checked independently. After placing a compatible model set, status verifies
load and inference; detection quality still requires separate tests with
wake and non-wake audio. The wake-word model is English-only.

The wake-word API and frontend tests are mocked and do not establish real
model inference with genuine audio, microphone operation, device
reconnection, false-activation rate, minimized-window, CPU/memory, or packaged
Electron behavior. Those require target-device verification.
