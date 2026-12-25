"""Structured task-intent extraction through the local Ollama model."""

import json
import logging
import re
from collections.abc import Sequence
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
from pydantic import ValidationError

from app.core.config import get_settings
from app.models.conversation import ConversationMessage
from app.models.task_intent import TaskAction, TaskIntent, TaskLanguage
from app.services.ai_service import OllamaResponseError, OllamaUnavailableError
from app.services.context_service import select_recent_context


logger = logging.getLogger(__name__)

TASK_INTENT_PROMPT = """
Classify the latest user message for a local task manager. Return only JSON
matching the supplied schema. Supported actions are none, create_task,
list_tasks, list_pending, list_upcoming, list_overdue, get_task, update_task,
complete_task, cancel_task, and delete_task.
Reminder actions are create_reminder, list_reminders, snooze_reminder, and
cancel_reminder. Use minutes_before for a reminder lead time and snooze_minutes
only as one of 5, 15, 30, or 60. Do not select or modify a reminder when its
target is ambiguous. For "this reminder", use reminder_reference=null and let
the application resolve it only when exactly one active reminder exists.

The user may write in Tamil, English, Hindi, Urdu, or Tanglish. Set language to
the best match. Creating, updating, completing, cancelling, and deleting
require an explicit, clear request; ordinary statements, questions, or
hypotheticals are not permission to change data. Set explicit_intent false and
action none when unsure. Read-only list/get requests are allowed when clear.
For example, "Macha, tomorrow Python study panna remind pannu" is an explicit
task-creation request; "Maybe I should study Python tomorrow" is not.

Extract only arguments grounded in the conversation. Never invent a task
reference, title, priority, or due date. Set priority to null unless the user
explicitly states a priority. For a relative date, copy the exact date
expression into due_date_expression; do not calculate it. For task references,
return the exact title or ID mentioned. For a task title, remove request words
such as "remind me", "panna", and "pannu"; keep only the task itself. Do not
output SQL, code, tool instructions, or confirmation tokens. A delete request
is only a request for confirmation; the application asks the user to confirm
separately. Use confidence from 0 to 1.
Set disable_auto_reminder only when the user explicitly asks not to receive
automatic reminders for the newly created task.
""".strip()


class TaskIntentError(Exception):
    """Raised when the model response cannot be safely interpreted."""


async def extract_task_intent(
    messages: Sequence[ConversationMessage],
) -> TaskIntent:
    latest_user_message = next(
        (message.content for message in reversed(messages) if message.role == "user"),
        "",
    )
    deterministic_reminder_intent = _extract_clear_reminder_intent(
        latest_user_message
    )
    if deterministic_reminder_intent is not None:
        return deterministic_reminder_intent

    settings = get_settings()
    local_now = datetime.now(ZoneInfo(settings.timezone_name)).isoformat()
    context = select_recent_context(messages, settings.history_char_limit)
    prompt = (
        f"{TASK_INTENT_PROMPT}\n\n"
        f"Required JSON schema:\n"
        f"{json.dumps(TaskIntent.model_json_schema(), ensure_ascii=False)}\n\n"
        f"Current local date/time: {local_now}\n"
        f"Configured timezone: {settings.timezone_name}"
    )
    payload = {
        "model": settings.ollama_model,
        "messages": [
            {"role": "system", "content": prompt},
            *(
                {"role": message.role, "content": message.content}
                for message in context
            ),
        ],
        "format": "json",
        "stream": False,
        "options": {"temperature": 0},
    }

    try:
        async with httpx.AsyncClient(
            timeout=settings.ollama_timeout_seconds
        ) as client:
            response = await client.post(settings.ollama_url, json=payload)
            response.raise_for_status()
    except httpx.RequestError as exc:
        logger.warning("Could not reach Ollama for task intent extraction: %s", exc)
        raise OllamaUnavailableError from exc
    except httpx.HTTPStatusError as exc:
        logger.warning(
            "Ollama task intent request returned HTTP %s",
            exc.response.status_code,
        )
        raise OllamaResponseError from exc

    try:
        response_data = response.json()
        content = response_data["message"]["content"]
        if not isinstance(content, str):
            raise TypeError("message content must be text")
        intent_data = json.loads(content)
        return TaskIntent.model_validate(intent_data)
    except (KeyError, TypeError, ValueError, ValidationError) as exc:
        raise TaskIntentError("Could not validate task intent response") from exc


def _extract_clear_reminder_intent(message: str) -> TaskIntent | None:
    text = message.casefold().strip()
    if re.search(r"\b(?:maybe|perhaps|should i|what if|how to|can i)\b", text):
        return None
    if re.search(
        r"\b(?:don't|do not|never|avoid|shouldn't|should not)\b.*"
        r"\b(?:remind|snooze|cancel)\b",
        text,
    ):
        return None
    common = {
        "five": 5,
        "fifteen": 15,
        "thirty": 30,
        "sixty": 60,
        "one": 1,
    }

    if re.search(r"\b(?:show|list)\s+(?:my\s+)?reminders\b", text):
        return TaskIntent(
            action=TaskAction.LIST_REMINDERS,
            confidence=1.0,
            explicit_intent=True,
            language=TaskLanguage.ENGLISH,
        )

    cancel_target = re.search(
        r"\bcancel\s+(?:(?:this|that|the)\s+)?reminder\s+for\s+"
        r"(?P<reference>.+)$",
        text,
    )
    if cancel_target is not None:
        return TaskIntent(
            action=TaskAction.CANCEL_REMINDER,
            confidence=1.0,
            explicit_intent=True,
            language=TaskLanguage.ENGLISH,
            reminder_reference=cancel_target.group("reference").strip(
                " .,:;-'\""
            ),
        )
    if re.search(r"\bcancel\s+(?:(?:this|that|the)\s+)?reminder\b", text):
        return TaskIntent(
            action=TaskAction.CANCEL_REMINDER,
            confidence=1.0,
            explicit_intent=True,
            language=TaskLanguage.ENGLISH,
        )

    if re.search(r"\bsnooze\b", text):
        duration_expression = (
            r"(?:\d+|five|fifteen|thirty|sixty|one)\s*"
            r"(?:minutes?|mins?|hours?)"
        )
        target_match = re.search(
            r"\bsnooze\s+(?:(?:this|that|the)\s+)?reminder\s+for\s+"
            rf"(?P<reference>.+?)\s+for\s+{duration_expression}\b",
            text,
        )
        match = re.search(
            rf"\b(?P<count>\d+|five|fifteen|thirty|sixty|one)\s*"
            r"(?P<unit>minutes?|mins?|hours?)\b",
            text,
        )
        has_direct_target = re.search(
            r"\b(?:this|that|the)\s+reminder\b", text
        )
        is_duration_only = re.fullmatch(
            rf"\s*(?:please\s+)?snooze\s+"
            rf"(?:(?:it|(?:the )?reminder)\s+)?(?:for\s+)?"
            rf"{duration_expression}[.!]?\s*",
            text,
        )
        if (
            target_match is None
            and has_direct_target is None
            and is_duration_only is None
        ):
            return None
        minutes = None
        if match is not None:
            count_text = match.group("count")
            count = int(count_text) if count_text.isdigit() else common[count_text]
            duration = count * 60 if match.group("unit").startswith("hour") else count
            if duration in {5, 15, 30, 60}:
                minutes = duration
        return TaskIntent(
            action=TaskAction.SNOOZE_REMINDER,
            confidence=1.0,
            explicit_intent=True,
            language=TaskLanguage.ENGLISH,
            snooze_minutes=minutes,
            reminder_reference=(
                target_match.group("reference").strip(" .,:;-'\"")
                if target_match is not None
                else None
            ),
        )

    if re.search(r"\bremind\s+me\b", text):
        match = re.search(
            r"\b(?P<count>\d+|five|fifteen|thirty|sixty)\s*"
            r"(?P<unit>minutes?|mins?)\s+before\b",
            text,
        )
        if match is not None:
            count_text = match.group("count")
            minutes = (
                int(count_text)
                if count_text.isdigit()
                else common[count_text]
            )
            if 1 <= minutes <= 525_600:
                target = text[match.end() :].strip(" .,:;-'\"")
                target = re.sub(r"^(?:about|for|the task)\s+", "", target)
                return TaskIntent(
                    action=TaskAction.CREATE_REMINDER,
                    confidence=1.0,
                    explicit_intent=True,
                    language=TaskLanguage.ENGLISH,
                    task_reference=target or None,
                    minutes_before=minutes,
                )
    return None
