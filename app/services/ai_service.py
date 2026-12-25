"""Ollama chat integration."""

import logging
from collections.abc import Sequence
from typing import Any

import httpx

from app.core.config import get_settings
from app.models.conversation import ConversationMessage
from app.services.context_service import select_recent_context


logger = logging.getLogger(__name__)


SYSTEM_PROMPT = """
You are JARVIS, a helpful multilingual personal AI assistant.

Support Tamil, English, Hindi, Urdu, and Tanglish. Detect the language of the
latest user message and reply in that same language. Do not restrict replies
to Tanglish; use Tanglish only when the user writes in Tanglish or asks for it.
Users may switch languages at any time.

Help with software development, research, automation, video editing, 3D design,
and personal productivity. Be clear, helpful, and professional.
Do not claim to create, update, complete, cancel, or delete tasks. Task actions
are handled separately by the application and are not available to you here.
""".strip()


class OllamaUnavailableError(Exception):
    """Raised when Ollama cannot be reached."""


class OllamaResponseError(Exception):
    """Raised when Ollama returns an unsuccessful or invalid response."""


async def chat_with_jarvis(messages: Sequence[ConversationMessage]) -> str:
    settings = get_settings()
    context = select_recent_context(messages, settings.history_char_limit)
    payload: dict[str, Any] = {
        "model": settings.ollama_model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            *(
                {"role": message.role, "content": message.content}
                for message in context
            ),
        ],
        "stream": False,
    }

    try:
        async with httpx.AsyncClient(
            timeout=settings.ollama_timeout_seconds
        ) as client:
            response = await client.post(settings.ollama_url, json=payload)
            response.raise_for_status()
    except httpx.RequestError as exc:
        logger.warning("Could not connect to Ollama: %s", exc)
        raise OllamaUnavailableError from exc
    except httpx.HTTPStatusError as exc:
        logger.warning("Ollama returned HTTP status %s", exc.response.status_code)
        raise OllamaResponseError from exc

    try:
        result = response.json()
    except ValueError as exc:
        raise OllamaResponseError("Ollama returned invalid JSON") from exc

    if not isinstance(result, dict):
        raise OllamaResponseError("Ollama returned an invalid response")
    message = result.get("message")
    if not isinstance(message, dict):
        raise OllamaResponseError("Ollama response did not contain a message")
    content = message.get("content")
    if not isinstance(content, str):
        raise OllamaResponseError("Ollama response did not contain message text")
    return content
