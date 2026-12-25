# PROJECT JARVIS

PROJECT JARVIS is a local-first multilingual assistant with a FastAPI backend,
Ollama chat completion, persistent SQLite conversation memory, and task
management.

## Install

From the project root in PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Ollama must be installed and running, with the configured model available:

```powershell
ollama pull qwen3:1.7b
```

## Configure and run

Configuration is read from environment variables:

- `JARVIS_DATABASE_PATH` — SQLite file path; defaults to `data/jarvis.sqlite3`
- `JARVIS_HISTORY_LIMIT` — maximum recent messages sent as model context; defaults to `20`
- `JARVIS_HISTORY_CHAR_LIMIT` — context character budget; defaults to `16000`
- `JARVIS_OLLAMA_TIMEOUT_SECONDS` — Ollama request timeout; defaults to `120`
- `JARVIS_TIMEZONE` — timezone for relative task dates; defaults to `Asia/Kolkata`
- `JARVIS_DEFAULT_REMINDER_MINUTES` — automatic reminder lead time; defaults to `15`
- `JARVIS_AUTO_REMINDERS_ENABLED` — enable default reminders for dated tasks; defaults to `true`
- `JARVIS_REMINDER_POLL_SECONDS` — scheduler polling interval; defaults to `30`
- `JARVIS_REMINDER_LEASE_SECONDS` — SQLite scheduler leader lease; defaults to `90`
- `JARVIS_NOTIFICATION_BASE_URL` — base URL used by the toast's Open task action
- `JARVIS_STT_PROVIDER` — local speech recognition provider; currently `faster-whisper`
- `JARVIS_STT_MODEL` — Whisper model; defaults to `small`
- `JARVIS_STT_LOCAL_FILES_ONLY` — use only an installed local Whisper model; defaults to `false`
- `JARVIS_STT_DEVICE` — `auto`, `cpu`, or `cuda`; `auto` falls back to CPU int8
- `JARVIS_STT_COMPUTE_TYPE` — faster-whisper compute type; defaults to `auto`
- `JARVIS_STT_MODEL_CACHE_DIR` — downloaded Whisper model directory
- `JARVIS_STT_CPU_THREADS` — CPU inference threads; defaults to `4`
- `JARVIS_TTS_PROVIDER` — local speech synthesis provider; currently `piper` (optional external executable)
- `JARVIS_PIPER_EXECUTABLE` — path to a user-installed external Piper executable (`piper.exe` on Windows); not bundled
- `JARVIS_PIPER_TIMEOUT_SECONDS` — maximum seconds to wait for external Piper synthesis; defaults to `30`
- `JARVIS_TTS_VOICE` — English Piper voice; defaults to `en_US-joe-medium`
- `JARVIS_TTS_VOICE_TAMIL` — Tamil Piper voice; defaults to `ta_IN-google-medium`
- `JARVIS_TTS_VOICE_HINDI` — Hindi Piper voice; defaults to `hi_IN-rohan-medium`
- `JARVIS_TTS_VOICE_URDU` — Urdu Piper voice; defaults to `ur_PK-fasih-medium`
- `JARVIS_TTS_VOICE_DIR` — Piper model directory; defaults to `data/voices/piper`
- `JARVIS_VOICE_MAX_UPLOAD_MB` — audio upload limit; defaults to `20`
- `JARVIS_VOICE_MAX_AUDIO_SECONDS` — audio duration limit; defaults to `300`
- `JARVIS_VOICE_MAX_TRANSCRIPT_CHARS` — voice command transcript limit; defaults to `12000`
- `JARVIS_WAKE_WORD_MODEL_DIR` — optional openWakeWord model directory; defaults to `data/models/openwakeword`
- `JARVIS_AGENT_EXECUTION_TIMEOUT_SECONDS` — maximum time for an agent run; defaults to `120`
- `OLLAMA_URL` — chat endpoint; defaults to `http://localhost:11434/api/chat`
- `OLLAMA_MODEL` — model name; defaults to `qwen3:1.7b`

Start the backend from the project root:

```powershell
python -m uvicorn app.main:app --reload
```

SQLite tables are initialized on startup. Conversations survive server restarts.
Tasks are stored in the same SQLite database and persist across restarts.
On Windows, `winotify` is installed from the requirements file and JARVIS uses
Windows toast notifications. The background reminder scheduler starts with
FastAPI and stops during graceful shutdown. A SQLite lease ensures only one
process dispatches reminders for a shared database.

## API

### Start or continue a conversation

`POST /api/chat` creates a session when `session_id` is omitted. Pass the
returned ID on later requests to continue that conversation.

```powershell
$first = Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/api/chat `
  -ContentType 'application/json' `
  -Body '{"message":"வணக்கம்"}'
$first

Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/api/chat `
  -ContentType 'application/json' `
  -Body (@{ message = 'How are you?'; session_id = $first.session_id } | ConvertTo-Json)
```

The assistant detects Tamil, English, Hindi, Urdu, or Tanglish from the latest
message and responds in that language. Tanglish is not the default.

### Read conversation history

`GET /api/history/{session_id}` returns all stored messages chronologically:

```powershell
Invoke-RestMethod "http://127.0.0.1:8000/api/history/$($first.session_id)"
```

### List sessions

`GET /api/sessions` returns session IDs and timestamps:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/sessions
```

### Delete a conversation

`DELETE /api/history/{session_id}` removes the session and its messages:

```powershell
Invoke-RestMethod -Method Delete `
  "http://127.0.0.1:8000/api/history/$($first.session_id)"
```

## Task management API

Tasks have a title, description, optional timezone-aware `due_date`, optional
`priority` (`low`, `medium`, or `high`), and a status (`pending`,
`in_progress`, `completed`, or `cancelled`; new tasks start as `pending`).
When automatic reminders are enabled, a task with a due date gets one default
reminder `JARVIS_DEFAULT_REMINDER_MINUTES` before its deadline. Set
`auto_reminder` to `false` on a task creation request to opt out for that task.
Supply due dates as ISO 8601 timestamps with an offset, for example
`2026-12-24T17:00:00+05:30`. They are stored in UTC. Upcoming tasks are active
tasks due now or later; overdue tasks are active tasks whose due date has
passed. Completed and cancelled tasks are excluded from both lists.

Create a task:

```powershell
$task = Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/api/tasks `
  -ContentType 'application/json' `
  -Body '{"title":"Review report","description":"Check the final draft","due_date":"2026-12-24T17:00:00+05:30","priority":"high","auto_reminder":false}'
```

List all tasks or retrieve one:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/tasks
Invoke-RestMethod "http://127.0.0.1:8000/api/tasks/$($task.task_id)"
```

Update task details or mark it complete:

```powershell
Invoke-RestMethod -Method Patch `
  -Uri "http://127.0.0.1:8000/api/tasks/$($task.task_id)" `
  -ContentType 'application/json' `
  -Body '{"status":"completed"}'
```

List upcoming/overdue tasks or delete a task:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/tasks/upcoming
Invoke-RestMethod http://127.0.0.1:8000/api/tasks/overdue
Invoke-RestMethod -Method Delete `
  "http://127.0.0.1:8000/api/tasks/$($task.task_id)"
```

### Manage tasks through chat

`POST /api/chat` can also interpret clear natural-language task requests using
the configured local Ollama model. For example:

```powershell
$chat = Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/api/chat `
  -ContentType 'application/json' `
  -Body '{"message":"Macha, tomorrow Python study panna remind pannu."}'
$chat

Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/api/chat `
  -ContentType 'application/json' `
  -Body (@{
    message = 'En pending tasks enna?'
    session_id = $chat.session_id
  } | ConvertTo-Json)
```

Chat supports requests to create tasks, list pending/upcoming/overdue tasks,
retrieve a task, update its details or priority, complete it, and cancel it.
Continue sending the returned `session_id` to preserve conversation continuity.
Task actions require a clear request; ambiguous requests are not executed.
Priority is only saved when explicitly specified. Relative dates such as
“tomorrow”, “next Monday”, and “in two days” use `JARVIS_TIMEZONE`; date-only
deadlines are set to 23:59 local time. Deletion is deliberately confirmation-
gated: JARVIS returns a short-lived code, and deletion occurs only after the
exact `DELETE <code>` reply in the same chat session.

Reminder chat commands include “Remind me 15 minutes before [task]”, “Show my
reminders”, “Snooze this reminder for 5 minutes”, and “Cancel this reminder”.
Pronouns such as “this reminder” are only resolved when exactly one eligible
reminder matches; otherwise JARVIS asks which one and makes no change.

Malformed task IDs and invalid task data return `422`; valid but unknown IDs
return `404`. Task persistence errors return a sanitized `503`. Chat does not
execute ambiguous or unconfirmed destructive task actions.

Malformed session IDs return `422`, unknown sessions return `404`, storage or
Ollama connection failures return `503`, and invalid Ollama responses return
`502`. Error responses do not include internal exception details.

## Tests

Run the complete unit and API test suite without connecting to Ollama:

```powershell
python -m unittest discover -s tests -v
```

The history context is bounded by both message count and character count; the
latest user message is always included. The Ollama service test uses
`httpx.MockTransport`, so no Ollama server is needed for tests.

## Reminder management

Create a reminder at a specific timezone-aware instant or a number of minutes
before a task's due date:

```powershell
$reminder = Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/api/reminders `
  -ContentType 'application/json' `
  -Body (@{
    task_id = $task.task_id
    minutes_before = 15
    message = 'Review the report before the deadline.'
  } | ConvertTo-Json)
```

List, retrieve, snooze, cancel, and inspect reminder history:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/reminders
Invoke-RestMethod "http://127.0.0.1:8000/api/reminders/$($reminder.reminder_id)"

Invoke-RestMethod -Method Post `
  -Uri "http://127.0.0.1:8000/api/reminders/$($reminder.reminder_id)/snooze" `
  -ContentType 'application/json' `
  -Body '{"minutes":15}'

Invoke-RestMethod -Method Post `
  "http://127.0.0.1:8000/api/reminders/$($reminder.reminder_id)/cancel"
Invoke-RestMethod http://127.0.0.1:8000/api/reminders/history
```

Allowed snooze values are 5, 15, 30, or 60 minutes. `GET /api/reminders`
returns scheduled reminders by default; pass `?status=delivered` or
`?status=cancelled` to filter other states. All reminder times are stored and
returned as timezone-aware UTC instants; input times must include an offset.
`GET /api/reminders/history` returns creation, snooze, cancellation, delivery,
and failure events.

The scheduler checks due reminders on its configured polling interval. It
records notification attempts before displaying a toast and marks successful
deliveries in SQLite. An interrupted in-flight delivery is marked failed and
is not resent automatically after restart, avoiding duplicate toasts; it
remains visible in reminder history and can be snoozed to retry. When a
reminder becomes due, tasks that were deleted or made inactive are recorded
and their reminders are cancelled rather than displayed.

On Windows, allow notifications for JARVIS in **Settings → System →
Notifications** and ensure PowerShell is available. The toast includes an
**Open task** action that opens the local task API. JARVIS does not send
external messages or make calls. Linux/macOS desktop notification providers
are not implemented yet.

## Local voice assistant

Voice routes use local models only. faster-whisper transcribes audio and detects
English, Tamil, Hindi, or Urdu. Piper synthesizes those languages only when the
corresponding voice is installed; Tanglish responses intentionally do not fall
back to an unrelated language voice. Voice commands call the existing `/api/chat`
pipeline, so they use the same conversation session, task/reminder tools, and
confirmation safeguards as typed chat.

### Optional External Piper TTS (Windows)

JARVIS does not bundle Piper (`GPL-3.0-or-later`), `espeak-ng-data`, or any
voice models. To enable local speech synthesis:

1. Download and extract a Piper Windows release into a folder of your choice
   (after reviewing Piper's license).
2. Download compatible `.onnx` + `.onnx.json` voice files for English (`en`),
   Tamil (`ta`), Hindi (`hi`), and/or Urdu (`ur`) into `data/voices/piper` (or
   `<Electron userData>\voices\piper` for packaged builds) after reviewing each
   voice model's license.
3. Set `JARVIS_PIPER_EXECUTABLE` to the full path of `piper.exe`:

```powershell
$env:JARVIS_PIPER_EXECUTABLE = "C:\path\to\piper\piper.exe"
$env:JARVIS_TTS_VOICE_DIR = "data\voices\piper"
```

When `JARVIS_PIPER_EXECUTABLE` is not set or the executable is missing, chat,
tasks, reminders, and speech recognition continue working normally and
`/api/voice/speak` returns HTTP `503` with a clear configuration message.

The faster-whisper `small` model downloads on the first transcription and is
cached under `data/models/whisper` by default. This initial download requires
internet access; inference and audio generation run locally afterward. Set
`JARVIS_STT_MODEL` to another faster-whisper model name if a smaller/faster model
is preferred. With `JARVIS_STT_DEVICE=auto`, JARVIS tries CUDA and falls back to
CPU int8 if the CUDA runtime cannot perform inference. Explicit `cpu` avoids the
GPU attempt. On a 4 GB RTX 2050, `small` may require this CPU fallback depending
on the installed CUDA libraries; initial model loading also adds latency.
Packaged Electron sets `JARVIS_STT_LOCAL_FILES_ONLY=true` and stores the model
cache under Electron `userData`; a missing model reports an error instead of
downloading it. Development keeps the existing first-use download behavior.

Voice API examples (replace `sample.wav` with a supported audio recording):

```powershell
curl.exe -F "file=@sample.wav;type=audio/wav" http://127.0.0.1:8000/api/voice/transcribe

curl.exe -X POST http://127.0.0.1:8000/api/voice/speak `
  -H "Content-Type: application/json" `
  -d '{"text":"வணக்கம்","language":"ta"}' `
  --output response.wav

curl.exe -F "file=@sample.wav;type=audio/wav" `
  -F "include_audio=true" `
  http://127.0.0.1:8000/api/voice/command

curl.exe http://127.0.0.1:8000/api/voice/status
```

Pass `-F "session_id=<UUID>"` on later `/api/voice/command` requests to
continue a conversation. `include_audio=true` asks JARVIS to synthesize the
chat response; the JSON response contains base64 WAV data and reports an
unavailable TTS voice without substituting a different language. `/transcribe`
and `/command` accept common WAV, MP3, FLAC, AAC, M4A, OGG, and WebM audio
containers, subject to the configured upload and duration limits. `/speak`
returns a WAV file directly.

`GET /api/voice/status` reports the configured providers, model-loading state,
device state, and whether each Piper voice's model files are present. It does
not download models or guarantee that a model can initialize successfully;
the first real request verifies that.

### Optional always-on wake word

The desktop Settings page has explicit **Enable/Disable Wake Word** and global
microphone mute controls. Wake-word listening is off by default. Enabling it
requests microphone permission; a previously enabled setting resumes
automatically only if permission is already granted. Audio is held in memory,
processed locally by openWakeWord over a loopback WebSocket, and never written
to disk or sent to a cloud service. The existing microphone stream is reused
for command recording. After activation, JARVIS records until about 1.2 seconds
of silence after speech, 5 seconds without speech, or a 12-second maximum.
Wake detection pauses while processing and playing JARVIS's response. The
global **Interrupt** control stops speech playback.

The openWakeWord source code is Apache-2.0, but its included pretrained models
are **CC BY-NC-SA 4.0** due to their training data. The upstream Hey JARVIS
classifier is non-commercial; review the [upstream license and model
notes](https://github.com/dscripka/openWakeWord#license) before use or
redistribution. Settings requires acknowledging the non-commercial license
before it downloads upstream assets. These pretrained assets are not bundled.
The app reports a model as ready only after openWakeWord loads the expected
ONNX files and returns a valid score for a local 80 ms PCM frame. This runtime
check does not establish the files' licensing, detection accuracy, or real
microphone operation.

No license-cleared custom model is bundled. A user who needs a model with
different terms can follow the [upstream custom-model training
workflow](https://github.com/dscripka/openWakeWord#training-new-models), using
only speech, noise, synthesis tools, and feature-model artifacts for which
they have verified the applicable rights. Every model component needs its own
license review; a license on the training code or source data does not by
itself establish rights to exported weights. The current JARVIS loader accepts
only a compatible openWakeWord ONNX model set in
`JARVIS_WAKE_WORD_MODEL_DIR` (by default,
`data/models/openwakeword`): `hey_jarvis_v0.1.onnx`, `embedding_model.onnx`,
and `melspectrogram.onnx`. A custom classifier must produce the expected
`hey_jarvis_v0.1` score. There is no in-app custom-model importer or training
tool; after placing a compatible set there, check `/api/voice/wake/status` to
confirm it loads and runs inference, then separately test genuine wake and
non-wake audio to evaluate detection quality.

The wake model is English-only; Tamil, Hindi, Urdu, and Tanglish remain
supported for the captured voice command through the existing STT/chat/TTS
pipeline.

Mock-based wake service and permission-flow checks do not prove microphone
operation. No real microphone, wake-word, minimized-window, CPU/memory, or
packaged Electron verification is claimed until tested on the target machine.
See [AGENT_ARCHITECTURE.md](AGENT_ARCHITECTURE.md) for backend wake-word
transport and privacy boundaries.

## Agent system

Milestone 7 adds registry-based conversation, task, reminder, and planning
agents while reusing the existing Ollama, conversation memory, task, and
reminder services. Agent runs are persisted in the configured SQLite database.
Multi-step plans and task deletion require explicit approval; deletion also
retains the existing chat confirmation code.

See [AGENT_ARCHITECTURE.md](AGENT_ARCHITECTURE.md) for agent discovery, run
history, approval/cancellation endpoints, security boundaries, and API examples.
The agent routes are `GET /api/agents`,
`GET /api/agents/{agent_id}`, `POST /api/agent/execute`,
`GET /api/agent/runs`, `GET /api/agent/runs/{run_id}`, and the run
`/cancel`, `/approve`, and `/reject` actions.

The faster-whisper software is MIT-licensed. Piper's engine is GPL-3.0-or-later.
Voice models are separate assets with their own terms, which may be more
restrictive than the engine license. Check the upstream model card/license for
each voice before redistribution or commercial use. Model files, generated
audio, and recordings are stored locally under ignored `data/` paths or
temporary files; they are not committed.

Hardware and language support depend on the selected models. No real user
recordings are required for tests; automated tests mock model inference. See
the final verification report for the languages and hardware actually smoke
tested in this environment.

Troubleshooting:

- If no toast appears, check Windows notification permissions, Focus Assist /
  Do not disturb, and that the app is running in an interactive Windows user
  session.
- Check `/api/reminders/history` for `failed` or `interrupted` events.
- If the task is already completed, cancelled, or deleted, its pending
  reminder is cancelled instead of displayed.
- If a voice endpoint returns `503`, install the Python requirements and the
  selected Piper voice files. The Whisper model downloads when first used.
- If `/api/voice/command` reports TTS unavailable, check that the detected
  response language has a configured, downloaded voice; JARVIS will not use a
  voice for another language as a fallback.
- If transcription is slow on Windows, set `JARVIS_STT_DEVICE=cpu`, or install
  CUDA/cuBLAS libraries compatible with CTranslate2 and use `auto`.

## Desktop interface

The separate `frontend/` project is a React + TypeScript + Vite application
styled with Tailwind CSS. Its service layer talks directly to the existing
FastAPI chat, conversation, voice, task, and reminder endpoints. The desktop
client does not store task or conversation data locally; only preferences such
as the backend URL, theme, audio playback choice, and selected session are
stored in browser/Electron local storage.

The renderer's existing Chat, Voice, Tasks, Reminders, and History APIs still
use the loopback URL configured in Settings (default
`http://127.0.0.1:8000`). In Electron development, the main process starts
FastAPI from the repository `.venv` on port 8000 when that port is available;
do not start a second `uvicorn --reload` process for the Electron workflow.
Browser-only development continues to start FastAPI separately. If the
managed child cannot start, workspace authorization stays disabled and the
existing renderer can still connect to a separately started backend. The
backend reports API availability
and voice provider status, but it does not expose an Ollama health endpoint;
the interface therefore labels Ollama status as unreported instead of probing
or assuming it is online. FastAPI permits CORS only from the Vite development
origins and the packaged `jarvis://app` origin.

Install the JavaScript dependencies from the frontend folder:

```powershell
cd frontend
npm ci
```

For browser-only development, run the backend from the repository root:

```powershell
cd ..
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload
```

For browser development, open another window:

```powershell
cd frontend
npm run dev
```

For the Electron desktop development window (which starts Vite and manages its
own FastAPI child):

```powershell
cd frontend
npm run electron:dev
```

Frontend checks and the production renderer build:

```powershell
cd frontend
npm test
npm run build
npm run lint
```

Package a Windows NSIS installer after the build:

```powershell
cd frontend
npm run dist:win
```

The installer is written to `frontend/release/`. Build the backend separately
as a PyInstaller one-folder runtime from the project root:

```powershell
.\packaging\setup.ps1
.\packaging\build.ps1
```

For validation, create a separate non-installer artifact from `frontend/`:

```powershell
npx electron-builder --win dir --config.directories.output=packaging-test-release
```

The packaged app includes the backend under `resources/backend/` and launches
it from Electron Main. Mutable data remains under Electron `userData`:
`data/jarvis.sqlite3`, `models/whisper`, `models/openwakeword`, and
`voices/piper`. Upgrades do not copy or overwrite these files. The app does not
bundle Ollama, voice models, user databases, recordings, or secrets. Packaging
uses pinned runtime/build inputs in an isolated environment at
`packaging/.venv`, separate from the application development environment.

No Hey JARVIS weights are included. See
`packaging/THIRD_PARTY_LICENSES.md`: the local test bundle is not approved for
redistribution until its PyAV/FFmpeg codec set, Piper GPL obligations, full
transitive notices, and the project's own application license are reviewed.
Packaged startup is not verified until the
`MILESTONE_8_PHASE_0C_IMPLEMENTATION_REPORT.md` records test-artifact results.

The desktop authorization bridge uses a private inherited process pipe and a
single, fixed IPC method. The renderer never receives a capability. No
workspace selection or file access is implemented, so requests for workspace
authorization are denied until a later approved phase adds explicit workspace
approval.

Electron uses a dedicated `jarvis://app` origin, a narrow preload bridge,
context isolation, sandboxing, and disabled renderer Node integration. Window
creation is blocked and renderer navigation is restricted to the app origin.
The frontend API client accepts only HTTP(S) localhost/loopback URLs, preventing
conversation or voice data from being redirected to a remote host.

The dashboard derives task, reminder, session, backend, and voice data from
real API responses. Manual recording requests microphone permission only after
the user presses the record button. Optional wake-word mode requests permission
only after the user enables it in Settings, then keeps a single local stream
for minimized/background listening. Uploads and manual recordings use the
existing voice endpoints. A browser without microphone support can still upload
recordings. On Windows, allow microphone access in Windows privacy settings and
select the appropriate input device.
