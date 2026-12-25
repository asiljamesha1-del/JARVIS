"""FastAPI application entry point."""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agents.conversation_agent import ConversationAgent
from app.agents.planning_agent import PlanningAgent
from app.agents.registry import AgentRegistry
from app.agents.reminder_agent import REMINDER_CAPABILITIES, ReminderAgent
from app.agents.run_repository import AgentRunRepository
from app.agents.sqlite_run_repository import SQLiteAgentRunRepository
from app.agents.task_agent import TASK_CAPABILITIES, TaskAgent
from app.api.agents import router as agents_router
from app.api.chat import router as chat_router
from app.api.desktop_authorization import router as desktop_authorization_router
from app.api.reminders import router as reminders_router
from app.api.tasks import router as tasks_router
from app.api.voice import router as voice_router
from app.core.config import Settings, get_settings
from app.core.security import InMemoryWorkspaceCapabilities
from app.memory.repository import ConversationRepository
from app.models.agent import AgentDescriptor
from app.reminders.notifications import (
    NotificationProvider,
    default_notification_provider,
)
from app.reminders.repository import ReminderRepository
from app.reminders.scheduler import ReminderScheduler
from app.reminders.service import ReminderService
from app.reminders.sqlite_repository import SQLiteReminderRepository
from app.services.database_service import SQLiteConversationDatabase
from app.services.orchestrator import AgentOrchestrator
from app.services.task_service import TaskService
from app.tasks.repository import TaskRepository
from app.tasks.sqlite_repository import SQLiteTaskRepository
from app.tools.task_tool import TaskTool
from app.voice.audio import AudioProcessingService
from app.voice.protocols import SpeechToTextProvider, TextToSpeechProvider
from app.voice.providers import build_stt_provider, build_tts_provider
from app.voice.service import VoiceOrchestrator
from app.voice.wake_word import WakeWordService


def create_app(
    database: ConversationRepository | None = None,
    settings: Settings | None = None,
    task_repository: TaskRepository | None = None,
    reminder_repository: ReminderRepository | None = None,
    notification_provider: NotificationProvider | None = None,
    speech_to_text_provider: SpeechToTextProvider | None = None,
    text_to_speech_provider: TextToSpeechProvider | None = None,
    agent_run_repository: AgentRunRepository | None = None,
    wake_word_service: WakeWordService | None = None,
    workspace_capabilities: InMemoryWorkspaceCapabilities | None = None,
    enable_workspace_authorization: bool = False,
) -> FastAPI:
    application_settings = settings or get_settings()
    conversation_database = (
        database
        if database is not None
        else SQLiteConversationDatabase(application_settings.database_path)
    )
    tasks = (
        task_repository
        if task_repository is not None
        else SQLiteTaskRepository(application_settings.database_path)
    )
    reminders = (
        reminder_repository
        if reminder_repository is not None
        else SQLiteReminderRepository(application_settings.database_path)
    )
    reminder_service = ReminderService(
        reminders,
        tasks,
        default_reminder_minutes=application_settings.default_reminder_minutes,
        auto_reminders_enabled=application_settings.auto_reminders_enabled,
    )
    task_service = TaskService(tasks, reminder_service)
    notifier = notification_provider or default_notification_provider(
        application_settings.notification_base_url
    )
    scheduler = ReminderScheduler(
        reminders,
        tasks,
        notifier,
        poll_interval_seconds=application_settings.reminder_poll_interval_seconds,
        lease_seconds=application_settings.reminder_scheduler_lease_seconds,
    )
    voice_service = VoiceOrchestrator(
        AudioProcessingService(
            max_upload_bytes=application_settings.voice_max_upload_mb
            * 1024
            * 1024,
            max_duration_seconds=application_settings.voice_max_audio_seconds,
        ),
        speech_to_text_provider or build_stt_provider(application_settings),
        text_to_speech_provider or build_tts_provider(application_settings),
        max_transcript_chars=application_settings.voice_max_transcript_chars,
        max_upload_mb=application_settings.voice_max_upload_mb,
        max_audio_seconds=application_settings.voice_max_audio_seconds,
    )
    wake_word = wake_word_service or WakeWordService(
        application_settings.wake_word_model_dir
    )
    agent_runs = (
        agent_run_repository
        if agent_run_repository is not None
        else SQLiteAgentRunRepository(application_settings.database_path)
    )
    task_tool = TaskTool(
        tasks,
        timezone_name=application_settings.timezone_name,
        reminder_service=reminder_service,
        task_service=task_service,
    )
    agent_registry = AgentRegistry()
    request_schema: dict[str, object] = {
        "type": "object",
        "properties": {"request": {"type": "string"}},
        "required": ["request"],
    }
    response_schema: dict[str, object] = {
        "type": "object",
        "properties": {"result": {"type": "string"}},
        "required": ["result"],
    }
    agent_registry.register(
        AgentDescriptor(
            agent_id="conversation",
            name="Conversation Agent",
            description="Context-aware multilingual conversation through local Ollama.",
            capabilities=["intent:none"],
            input_schema=request_schema,
            output_schema=response_schema,
        ),
        ConversationAgent(),
    )
    agent_registry.register(
        AgentDescriptor(
            agent_id="task",
            name="Task Agent",
            description="Validated task operations using the existing task service.",
            capabilities=list(TASK_CAPABILITIES),
            input_schema=request_schema,
            output_schema=response_schema,
            permission_requirements=[
                "Explicit user intent is required for mutations.",
                "Task deletion requires agent approval and existing session confirmation.",
            ],
        ),
        TaskAgent(),
    )
    agent_registry.register(
        AgentDescriptor(
            agent_id="reminder",
            name="Reminder Agent",
            description="Validated reminder operations using the existing reminder engine.",
            capabilities=list(REMINDER_CAPABILITIES),
            input_schema=request_schema,
            output_schema=response_schema,
            permission_requirements=[
                "Explicit user intent is required for reminder mutations."
            ],
        ),
        ReminderAgent(),
    )
    planning_agent = PlanningAgent(agent_registry, application_settings)
    agent_registry.register(
        AgentDescriptor(
            agent_id="planning",
            name="Planning Agent",
            description="Creates bounded, registry-only plans and never executes arbitrary code.",
            capabilities=["request:multi_step"],
            input_schema=request_schema,
            output_schema={
                "type": "object",
                "properties": {
                    "steps": {"type": "array", "maxItems": 8}
                },
                "required": ["steps"],
            },
            permission_requirements=["Explicit approval is required before plan execution."],
        ),
        planning_agent,
    )
    agent_orchestrator = AgentOrchestrator(
        runs=agent_runs,
        conversations=conversation_database,
        registry=agent_registry,
        task_tool=task_tool,
        settings=application_settings,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
        await conversation_database.initialize()
        await tasks.initialize()
        await reminders.initialize()
        await agent_runs.initialize()
        scheduler_task = asyncio.create_task(
            scheduler.run(), name="jarvis-reminder-scheduler"
        )
        try:
            yield
        finally:
            scheduler.stop()
            await scheduler_task

    application = FastAPI(
        title="PROJECT JARVIS",
        description="Multilingual Personal AI Assistant",
        version="0.3.0",
        lifespan=lifespan,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "jarvis://app",
        ],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type"],
    )
    application.state.database = conversation_database
    application.state.settings = application_settings
    application.state.task_repository = tasks
    application.state.reminder_repository = reminders
    application.state.reminder_service = reminder_service
    application.state.task_service = task_service
    application.state.reminder_scheduler = scheduler
    application.state.voice_service = voice_service
    application.state.wake_word_service = wake_word
    application.state.wake_word_allowed_origins = {
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "jarvis://app",
    }
    application.state.task_tool = task_tool
    application.state.agent_run_repository = agent_runs
    application.state.agent_registry = agent_registry
    application.state.agent_orchestrator = agent_orchestrator
    application.state.workspace_capabilities = (
        workspace_capabilities or InMemoryWorkspaceCapabilities()
    )
    application.include_router(agents_router)
    application.include_router(chat_router)
    application.include_router(tasks_router)
    application.include_router(reminders_router)
    application.include_router(voice_router)
    if enable_workspace_authorization:
        application.include_router(desktop_authorization_router)

    @application.get("/")
    async def home() -> dict[str, str]:
        return {"assistant": "JARVIS", "status": "online"}

    return application


app = create_app()
