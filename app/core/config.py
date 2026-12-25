"""Environment-backed application settings."""

from dataclasses import dataclass
from functools import lru_cache
import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True, slots=True)
class Settings:
    database_path: Path
    ollama_url: str
    ollama_model: str
    ollama_timeout_seconds: float
    history_limit: int
    history_char_limit: int
    timezone_name: str
    default_reminder_minutes: int = 15
    auto_reminders_enabled: bool = True
    reminder_poll_interval_seconds: float = 30.0
    reminder_scheduler_lease_seconds: int = 90
    notification_base_url: str = "http://127.0.0.1:8000"
    stt_provider: str = "faster-whisper"
    stt_model: str = "small"
    stt_local_files_only: bool = False
    stt_device: str = "auto"
    stt_compute_type: str = "auto"
    stt_model_cache_dir: Path = PROJECT_ROOT / "data" / "models" / "whisper"
    stt_cpu_threads: int = 4
    tts_provider: str = "piper"
    tts_voice: str = "en_US-joe-medium"
    tts_voice_tamil: str = "ta_IN-google-medium"
    tts_voice_hindi: str = "hi_IN-rohan-medium"
    tts_voice_urdu: str = "ur_PK-fasih-medium"
    tts_voice_dir: Path = PROJECT_ROOT / "data" / "voices" / "piper"
    piper_executable: Path | None = None
    piper_timeout_seconds: float = 30.0
    voice_max_upload_mb: int = 20
    voice_max_audio_seconds: int = 300
    voice_max_transcript_chars: int = 12_000
    agent_execution_timeout_seconds: float = 120.0
    wake_word_model_dir: Path = PROJECT_ROOT / "data" / "models" / "openwakeword"


def _positive_int(name: str, default: int) -> int:
    value = int(os.getenv(name, str(default)))
    if value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


def _positive_float(name: str, default: float) -> float:
    value = float(os.getenv(name, str(default)))
    if value <= 0:
        raise ValueError(f"{name} must be positive")
    return value


def _boolean(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    normalized = value.strip().casefold()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be a boolean")


def _configured_path(name: str, default: Path) -> Path:
    value = os.getenv(name)
    path = Path(value).expanduser() if value else default
    return path if path.is_absolute() else PROJECT_ROOT / path


def _optional_path(name: str) -> Path | None:
    value = os.getenv(name)
    if value is None or not value.strip():
        return None
    return Path(value.strip()).expanduser()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    configured_database_path = os.getenv("JARVIS_DATABASE_PATH")
    database_path = (
        Path(configured_database_path).expanduser()
        if configured_database_path
        else PROJECT_ROOT / "data" / "jarvis.sqlite3"
    )
    if not database_path.is_absolute():
        database_path = PROJECT_ROOT / database_path

    return Settings(
        database_path=database_path,
        ollama_url=os.getenv(
            "OLLAMA_URL", "http://localhost:11434/api/chat"
        ),
        ollama_model=os.getenv("OLLAMA_MODEL", "qwen3:1.7b"),
        ollama_timeout_seconds=_positive_float(
            "JARVIS_OLLAMA_TIMEOUT_SECONDS", 120.0
        ),
        history_limit=_positive_int("JARVIS_HISTORY_LIMIT", 20),
        history_char_limit=_positive_int(
            "JARVIS_HISTORY_CHAR_LIMIT", 16_000
        ),
        timezone_name=os.getenv("JARVIS_TIMEZONE", "Asia/Kolkata"),
        default_reminder_minutes=_positive_int(
            "JARVIS_DEFAULT_REMINDER_MINUTES", 15
        ),
        auto_reminders_enabled=_boolean("JARVIS_AUTO_REMINDERS_ENABLED", True),
        reminder_poll_interval_seconds=_positive_float(
            "JARVIS_REMINDER_POLL_SECONDS", 30.0
        ),
        reminder_scheduler_lease_seconds=_positive_int(
            "JARVIS_REMINDER_LEASE_SECONDS", 90
        ),
        notification_base_url=os.getenv(
            "JARVIS_NOTIFICATION_BASE_URL", "http://127.0.0.1:8000"
        ),
        stt_provider=os.getenv(
            "JARVIS_STT_PROVIDER", "faster-whisper"
        ).strip().casefold(),
        stt_model=os.getenv("JARVIS_STT_MODEL", "small").strip(),
        stt_local_files_only=_boolean(
            "JARVIS_STT_LOCAL_FILES_ONLY", False
        ),
        stt_device=os.getenv(
            "JARVIS_STT_DEVICE", "auto"
        ).strip().casefold(),
        stt_compute_type=os.getenv(
            "JARVIS_STT_COMPUTE_TYPE", "auto"
        ).strip().casefold(),
        stt_model_cache_dir=_configured_path(
            "JARVIS_STT_MODEL_CACHE_DIR",
            PROJECT_ROOT / "data" / "models" / "whisper",
        ),
        stt_cpu_threads=_positive_int("JARVIS_STT_CPU_THREADS", 4),
        tts_provider=os.getenv("JARVIS_TTS_PROVIDER", "piper")
        .strip()
        .casefold(),
        tts_voice=os.getenv("JARVIS_TTS_VOICE", "en_US-joe-medium").strip(),
        tts_voice_tamil=os.getenv(
            "JARVIS_TTS_VOICE_TAMIL", "ta_IN-google-medium"
        ).strip(),
        tts_voice_hindi=os.getenv(
            "JARVIS_TTS_VOICE_HINDI", "hi_IN-rohan-medium"
        ).strip(),
        tts_voice_urdu=os.getenv(
            "JARVIS_TTS_VOICE_URDU", "ur_PK-fasih-medium"
        ).strip(),
        tts_voice_dir=_configured_path(
            "JARVIS_TTS_VOICE_DIR",
            PROJECT_ROOT / "data" / "voices" / "piper",
        ),
        piper_executable=_optional_path("JARVIS_PIPER_EXECUTABLE"),
        piper_timeout_seconds=_positive_float(
            "JARVIS_PIPER_TIMEOUT_SECONDS", 30.0
        ),
        voice_max_upload_mb=_positive_int(
            "JARVIS_VOICE_MAX_UPLOAD_MB", 20
        ),
        voice_max_audio_seconds=_positive_int(
            "JARVIS_VOICE_MAX_AUDIO_SECONDS", 300
        ),
        voice_max_transcript_chars=_positive_int(
            "JARVIS_VOICE_MAX_TRANSCRIPT_CHARS", 12_000
        ),
        agent_execution_timeout_seconds=_positive_float(
            "JARVIS_AGENT_EXECUTION_TIMEOUT_SECONDS", 120.0
        ),
        wake_word_model_dir=_configured_path(
            "JARVIS_WAKE_WORD_MODEL_DIR",
            PROJECT_ROOT / "data" / "models" / "openwakeword",
        ),
    )
