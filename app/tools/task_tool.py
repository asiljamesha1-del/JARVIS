"""Validated task actions, separated from LLM intent extraction."""

from datetime import datetime, timedelta, timezone
import re
import secrets
from uuid import UUID
from zoneinfo import ZoneInfo

from app.models.reminder import ReminderRecord, ReminderStatus
from app.models.task import TaskPriority, TaskRecord, TaskStatus
from app.models.task_intent import TaskAction, TaskIntent, TaskLanguage
from app.reminders.service import (
    ReminderConflictError,
    ReminderService,
    ReminderServiceError,
)
from app.services.task_service import TaskService
from app.tasks.repository import TaskRepository
from app.tools.date_parser import parse_due_date


_MIN_CONFIDENCE = 0.65
_DELETE_CODE_PATTERN = re.compile(r"DELETE\s+([0-9A-F]{6})", re.IGNORECASE)
_DELETE_LIKE_PATTERN = re.compile(r"DELETE\s+\S+", re.IGNORECASE)
_TITLE_COMMAND_SUFFIX = re.compile(
    r"(?:\s+(?:panna|pannu|pannunga|pannidu|remind(?:\s+me)?))+$",
    re.IGNORECASE,
)
_GREETING_PREFIX = re.compile(
    r"^(?:macha|machan|machi|hey|hi|hello|jarvis)\b[\s,:!-]*",
    re.IGNORECASE,
)
_MUTATING_ACTIONS = {
    TaskAction.CREATE,
    TaskAction.UPDATE,
    TaskAction.COMPLETE,
    TaskAction.CANCEL,
    TaskAction.DELETE,
    TaskAction.CREATE_REMINDER,
    TaskAction.SNOOZE_REMINDER,
    TaskAction.CANCEL_REMINDER,
}

_MESSAGES: dict[TaskLanguage, dict[str, str]] = {
    TaskLanguage.ENGLISH: {
        "clarify": "I couldn't safely determine the task action. Please clarify.",
        "need_title": "What should the task be called?",
        "need_task": "Which task do you mean? Please provide its exact title.",
        "not_found": "I couldn't find a matching task.",
        "ambiguous": "I found multiple matching tasks. Please specify one:",
        "need_update": "What would you like to change about this task?",
        "bad_date": "I couldn't understand that due date. Please give a clear date.",
        "created": "Created task: {title}{due_suffix}.",
        "updated": "Updated task: {title}.",
        "completed": "Marked complete: {title}.",
        "cancelled": "Cancelled task: {title}.",
        "delete_prompt": (
            "Please confirm deleting '{title}' by replying exactly "
            "`DELETE {code}` within five minutes."
        ),
        "deleted": "Deleted task: {title}.",
        "delete_missing": "That task no longer exists; nothing was deleted.",
        "delete_mismatch": "Confirmation did not match; nothing was deleted.",
        "delete_cancelled": "Deletion was not confirmed; the task was not deleted.",
        "empty": "No matching tasks.",
        "list_all": "Tasks",
        "list_pending": "Pending tasks",
        "list_upcoming": "Upcoming tasks",
        "list_overdue": "Overdue tasks",
        "task_detail": "Task details",
        "need_reminder": "Which reminder do you mean? Please specify its task.",
        "ambiguous_reminder": "There are multiple active reminders. Please specify one.",
        "no_reminders": "No active reminders.",
        "list_reminders": "Active reminders",
        "reminder_created": "Created reminder for {title}.",
        "reminder_snoozed": "Snoozed the reminder for {minutes} minutes.",
        "reminder_cancelled": "Cancelled the reminder for {title}.",
        "reminder_conflict": "I couldn't set that reminder; check the task due date or existing reminders.",
        "need_reminder_duration": "How long before the task should I remind you?",
        "need_snooze_duration": "Choose a snooze duration: 5, 15, 30, or 60 minutes.",
    },
    TaskLanguage.TANGLISH: {
        "clarify": "Task request clear-a sollunga; naan safe-a act pannala.",
        "need_title": "Task-ku enna title venum?",
        "need_task": "Endha task? Exact title sollunga.",
        "not_found": "Andha task kidaikkala.",
        "ambiguous": "Indha tasks-la edhu-nu specify pannunga:",
        "need_update": "Indha task-la enna change pannanum?",
        "bad_date": "Due date puriyala. Konjam clear-a date sollunga.",
        "created": "{due_prefix}{title} task create panniten.",
        "updated": "Task update panniten: {title}.",
        "completed": "Task complete panniten: {title}.",
        "cancelled": "Task cancel panniten: {title}.",
        "delete_prompt": (
            "'{title}' task delete panna, five minutes-kulla "
            "`DELETE {code}` nu exact-a reply pannunga."
        ),
        "deleted": "Task delete panniten: {title}.",
        "delete_missing": "Andha task illa; edhuvum delete pannala.",
        "delete_mismatch": "Confirmation code match aagala; task delete aagala.",
        "delete_cancelled": "Confirmation varala; task delete pannala.",
        "empty": "Matching tasks edhuvum illa.",
        "list_all": "Tasks",
        "list_pending": "Pending tasks",
        "list_upcoming": "Upcoming tasks",
        "list_overdue": "Overdue tasks",
        "task_detail": "Task details",
        "need_reminder": "Endha reminder-nu sollunga.",
        "ambiguous_reminder": "Pala reminders irukku; edhu-nu specify pannunga.",
        "no_reminders": "Active reminders edhuvum illa.",
        "list_reminders": "Active reminders",
        "reminder_created": "{title}-ku reminder set panniten.",
        "reminder_snoozed": "Reminder-a {minutes} minutes snooze panniten.",
        "reminder_cancelled": "{title} reminder cancel panniten.",
        "reminder_conflict": "Reminder set panna mudiyala; due date illa existing reminder-a check pannunga.",
        "need_reminder_duration": "Evlo neram munnaadi reminder venum?",
        "need_snooze_duration": "5, 15, 30, illa 60 minutes-la snooze duration sollunga.",
    },
    TaskLanguage.TAMIL: {
        "clarify": "பணிக்கான கோரிக்கை தெளிவாக இல்லை. தெளிவுபடுத்துங்கள்.",
        "need_title": "பணிக்கு என்ன தலைப்பு வேண்டும்?",
        "need_task": "எந்தப் பணி? அதன் சரியான தலைப்பைக் கூறுங்கள்.",
        "not_found": "பொருந்தும் பணி கிடைக்கவில்லை.",
        "ambiguous": "பல பணிகள் பொருந்துகின்றன. ஒன்றைத் தேர்ந்தெடுக்கவும்:",
        "need_update": "இந்தப் பணியில் என்ன மாற்ற வேண்டும்?",
        "bad_date": "காலக்கெடு புரியவில்லை. தெளிவான தேதியைக் கூறுங்கள்.",
        "created": "{due_prefix}{title} பணி உருவாக்கப்பட்டது.",
        "updated": "பணி புதுப்பிக்கப்பட்டது: {title}.",
        "completed": "பணி முடிக்கப்பட்டது: {title}.",
        "cancelled": "பணி ரத்து செய்யப்பட்டது: {title}.",
        "delete_prompt": (
            "'{title}' பணியை நீக்க, ஐந்து நிமிடங்களுக்குள் "
            "`DELETE {code}` என்று பதிலளிக்கவும்."
        ),
        "deleted": "பணி நீக்கப்பட்டது: {title}.",
        "delete_missing": "அந்தப் பணி இல்லை; எதுவும் நீக்கப்படவில்லை.",
        "delete_mismatch": "உறுதிப்படுத்தல் குறியீடு பொருந்தவில்லை; பணி நீக்கப்படவில்லை.",
        "delete_cancelled": "உறுதிப்படுத்தல் இல்லை; பணி நீக்கப்படவில்லை.",
        "empty": "பொருந்தும் பணிகள் எதுவும் இல்லை.",
        "list_all": "பணிகள்",
        "list_pending": "நிலுவையில் உள்ள பணிகள்",
        "list_upcoming": "வரவிருக்கும் பணிகள்",
        "list_overdue": "காலக்கெடு கடந்த பணிகள்",
        "task_detail": "பணி விவரங்கள்",
        "need_reminder": "எந்த நினைவூட்டல் என்று குறிப்பிடுங்கள்.",
        "ambiguous_reminder": "பல நினைவூட்டல்கள் உள்ளன; ஒன்றைக் குறிப்பிடுங்கள்.",
        "no_reminders": "செயலில் உள்ள நினைவூட்டல்கள் இல்லை.",
        "list_reminders": "செயலில் உள்ள நினைவூட்டல்கள்",
        "reminder_created": "{title}-க்கு நினைவூட்டல் அமைக்கப்பட்டது.",
        "reminder_snoozed": "நினைவூட்டல் {minutes} நிமிடங்கள் ஒத்திவைக்கப்பட்டது.",
        "reminder_cancelled": "{title} நினைவூட்டல் ரத்து செய்யப்பட்டது.",
        "reminder_conflict": "நினைவூட்டலை அமைக்க முடியவில்லை; காலக்கெடு அல்லது ஏற்கனவே உள்ளதைச் சரிபார்க்கவும்.",
        "need_reminder_duration": "எவ்வளவு நேரத்திற்கு முன் நினைவூட்ட வேண்டும்?",
        "need_snooze_duration": "5, 15, 30 அல்லது 60 நிமிடங்களில் ஒன்றைத் தேர்ந்தெடுக்கவும்.",
    },
    TaskLanguage.HINDI: {
        "clarify": "कार्य का अनुरोध स्पष्ट नहीं है। कृपया स्पष्ट करें।",
        "need_title": "कार्य का शीर्षक क्या रखें?",
        "need_task": "कौन-सा कार्य? कृपया उसका सटीक शीर्षक बताएं।",
        "not_found": "मिलता-जुलता कार्य नहीं मिला।",
        "ambiguous": "कई कार्य मिले। कृपया एक चुनें:",
        "need_update": "इस कार्य में क्या बदलना है?",
        "bad_date": "समय-सीमा समझ नहीं आई। कृपया स्पष्ट तारीख बताएं।",
        "created": "{due_prefix}{title} कार्य बनाया गया।",
        "updated": "कार्य अपडेट किया गया: {title}।",
        "completed": "कार्य पूरा किया गया: {title}।",
        "cancelled": "कार्य रद्द किया गया: {title}।",
        "delete_prompt": (
            "'{title}' हटाने के लिए पाँच मिनट में "
            "`DELETE {code}` लिखकर पुष्टि करें।"
        ),
        "deleted": "कार्य हटाया गया: {title}।",
        "delete_missing": "यह कार्य अब मौजूद नहीं है; कुछ नहीं हटाया गया।",
        "delete_mismatch": "पुष्टि कोड मेल नहीं खाया; कार्य नहीं हटाया गया।",
        "delete_cancelled": "पुष्टि नहीं मिली; कार्य नहीं हटाया गया।",
        "empty": "कोई मिलता-जुलता कार्य नहीं मिला।",
        "list_all": "कार्य",
        "list_pending": "लंबित कार्य",
        "list_upcoming": "आगामी कार्य",
        "list_overdue": "समय-सीमा से चूके कार्य",
        "task_detail": "कार्य विवरण",
        "need_reminder": "कौन-सा रिमाइंडर? कृपया कार्य बताएं।",
        "ambiguous_reminder": "कई रिमाइंडर हैं; कृपया एक बताएं।",
        "no_reminders": "कोई सक्रिय रिमाइंडर नहीं।",
        "list_reminders": "सक्रिय रिमाइंडर",
        "reminder_created": "{title} के लिए रिमाइंडर बनाया गया।",
        "reminder_snoozed": "रिमाइंडर {minutes} मिनट के लिए टाल दिया।",
        "reminder_cancelled": "{title} का रिमाइंडर रद्द किया।",
        "reminder_conflict": "रिमाइंडर सेट नहीं हुआ; समय-सीमा या मौजूदा रिमाइंडर जांचें।",
        "need_reminder_duration": "कार्य से कितनी देर पहले रिमाइंड करना है?",
        "need_snooze_duration": "5, 15, 30 या 60 मिनट में से चुनें।",
    },
    TaskLanguage.URDU: {
        "clarify": "کام کی درخواست واضح نہیں۔ براہ کرم وضاحت کریں۔",
        "need_title": "کام کا عنوان کیا ہو؟",
        "need_task": "کون سا کام؟ براہ کرم اس کا درست عنوان بتائیں۔",
        "not_found": "کوئی مماثل کام نہیں ملا۔",
        "ambiguous": "کئی کام ملے۔ براہ کرم ایک منتخب کریں:",
        "need_update": "اس کام میں کیا تبدیل کرنا ہے؟",
        "bad_date": "آخری تاریخ سمجھ نہیں آئی۔ براہ کرم واضح تاریخ بتائیں۔",
        "created": "{due_prefix}{title} کام بنایا گیا۔",
        "updated": "کام اپ ڈیٹ کیا گیا: {title}۔",
        "completed": "کام مکمل کیا گیا: {title}۔",
        "cancelled": "کام منسوخ کیا گیا: {title}۔",
        "delete_prompt": (
            "'{title}' حذف کرنے کے لیے پانچ منٹ میں "
            "`DELETE {code}` لکھ کر تصدیق کریں۔"
        ),
        "deleted": "کام حذف کیا گیا: {title}۔",
        "delete_missing": "یہ کام اب موجود نہیں؛ کچھ حذف نہیں ہوا۔",
        "delete_mismatch": "تصدیقی کوڈ درست نہیں؛ کام حذف نہیں ہوا۔",
        "delete_cancelled": "تصدیق نہیں ملی؛ کام حذف نہیں ہوا۔",
        "empty": "کوئی مماثل کام نہیں ملا۔",
        "list_all": "کام",
        "list_pending": "زیر التوا کام",
        "list_upcoming": "آنے والے کام",
        "list_overdue": "میعاد گزرے کام",
        "task_detail": "کام کی تفصیل",
        "need_reminder": "کون سی یاددہانی؟ براہ کرم کام بتائیں۔",
        "ambiguous_reminder": "کئی یاددہانیاں ہیں؛ براہ کرم ایک بتائیں۔",
        "no_reminders": "کوئی فعال یاددہانی نہیں۔",
        "list_reminders": "فعال یاددہانیاں",
        "reminder_created": "{title} کے لیے یاددہانی بنائی گئی۔",
        "reminder_snoozed": "یاددہانی {minutes} منٹ کے لیے ملتوی کی۔",
        "reminder_cancelled": "{title} کی یاددہانی منسوخ کی۔",
        "reminder_conflict": "یاددہانی سیٹ نہیں ہوئی؛ آخری تاریخ یا موجودہ یاددہانی دیکھیں۔",
        "need_reminder_duration": "کام سے کتنی دیر پہلے یاددہانی دوں؟",
        "need_snooze_duration": "5، 15، 30 یا 60 منٹ میں سے منتخب کریں۔",
    },
}


class TaskTool:
    def __init__(
        self,
        repository: TaskRepository,
        timezone_name: str,
        reminder_service: ReminderService | None = None,
        task_service: TaskService | None = None,
    ) -> None:
        self.repository = repository
        self.timezone_name = timezone_name
        self.local_timezone = ZoneInfo(timezone_name)
        self.reminder_service = reminder_service
        self.task_service = task_service

    async def handle_delete_confirmation(
        self, session_id: str, message: str
    ) -> str | None:
        pending = await self.repository.get_delete_confirmation(
            session_id, datetime.now(timezone.utc)
        )
        if pending is None:
            return None

        language = TaskLanguage(pending.language)
        match = _DELETE_CODE_PATTERN.fullmatch(message.strip())
        if match is None:
            await self.repository.clear_delete_confirmation(session_id)
            if _DELETE_LIKE_PATTERN.fullmatch(message.strip()):
                return self._message(language, "delete_mismatch")
            return None
        if not secrets.compare_digest(match.group(1).upper(), pending.code):
            await self.repository.clear_delete_confirmation(session_id)
            return self._message(language, "delete_mismatch")

        task = await self.repository.get_task(pending.task_id)
        if task is None:
            await self.repository.clear_delete_confirmation(session_id)
            return self._message(language, "delete_missing")
        deleted = await self.repository.delete_task(task.id)
        await self.repository.clear_delete_confirmation(session_id)
        if not deleted:
            return self._message(language, "delete_missing")
        return self._message(language, "deleted", title=task.title)

    async def execute(
        self, intent: TaskIntent, session_id: str, user_message: str
    ) -> str | None:
        if intent.action is TaskAction.NONE:
            return None
        intent = intent.model_copy(
            update={"language": self._response_language(intent.language, user_message)}
        )
        if intent.confidence < _MIN_CONFIDENCE:
            return self._message(intent.language, "clarify")
        if intent.action in _MUTATING_ACTIONS and not intent.explicit_intent:
            if not self._has_explicit_mutation_request(
                intent.action, user_message
            ):
                return self._message(intent.language, "clarify")

        if intent.action is TaskAction.CREATE:
            return await self._create(intent, user_message)
        if intent.action is TaskAction.LIST:
            tasks = await self.repository.list_tasks(intent.status)
            return self._list_response(tasks, "list_all", intent.language)
        if intent.action is TaskAction.LIST_PENDING:
            tasks = await self.repository.list_tasks(TaskStatus.PENDING)
            return self._list_response(tasks, "list_pending", intent.language)
        if intent.action is TaskAction.UPCOMING:
            tasks = await self.repository.list_upcoming()
            return self._list_response(tasks, "list_upcoming", intent.language)
        if intent.action is TaskAction.OVERDUE:
            tasks = await self.repository.list_overdue()
            return self._list_response(tasks, "list_overdue", intent.language)
        if intent.action is TaskAction.LIST_REMINDERS:
            return await self._list_reminders(intent.language)
        if intent.action in {
            TaskAction.SNOOZE_REMINDER,
            TaskAction.CANCEL_REMINDER,
        }:
            return await self._manage_reminder(intent)

        if intent.action is TaskAction.CREATE_REMINDER:
            return await self._create_reminder(intent)
        if intent.action is TaskAction.GET and not intent.task_reference:
            if intent.explicit_intent:
                return self._message(intent.language, "need_task")
            return None
        task, matches = await self._resolve_task(intent.task_reference)
        if task is None:
            if len(matches) > 1:
                options = "\n".join(f"- {item.title}" for item in matches[:5])
                return f"{self._message(intent.language, 'ambiguous')}\n{options}"
            return self._message(
                intent.language,
                "need_task" if not intent.task_reference else "not_found",
            )

        if intent.action is TaskAction.GET:
            return self._task_details(task, intent.language)
        if intent.action is TaskAction.COMPLETE:
            updated = await self.repository.update_task(
                task.id, {"status": TaskStatus.COMPLETED}
            )
            if updated is None:
                return self._message(intent.language, "not_found")
            return self._message(
                intent.language,
                "completed",
                title=updated.title,
            )
        if intent.action is TaskAction.CANCEL:
            updated = await self.repository.update_task(
                task.id, {"status": TaskStatus.CANCELLED}
            )
            if updated is None:
                return self._message(intent.language, "not_found")
            return self._message(
                intent.language,
                "cancelled",
                title=updated.title,
            )
        if intent.action is TaskAction.UPDATE:
            return await self._update(task, intent, user_message)
        if intent.action is TaskAction.DELETE:
            return await self._request_delete_confirmation(task, intent, session_id)
        return self._message(intent.language, "clarify")

    async def _create(self, intent: TaskIntent, user_message: str) -> str:
        if not intent.title:
            return self._message(intent.language, "need_title")
        title = self._normalize_create_title(intent.title, user_message)
        if not title:
            return self._message(intent.language, "need_title")
        due_date = self._due_date(intent, user_message)
        if intent.due_date_expression and due_date is None:
            return self._message(intent.language, "bad_date")
        description = (intent.description or intent.title).strip()
        if (
            description.casefold() == intent.title.casefold()
            and title != intent.title
        ):
            description = title
        task_creator = self.task_service
        if task_creator is not None:
            task = await task_creator.create_task(
                title=title,
                description=description,
                due_date=due_date,
                priority=self._explicit_priority(user_message),
                auto_reminder=not intent.disable_auto_reminder,
            )
        else:
            task = await self.repository.create_task(
                title=title,
                description=description,
                due_date=due_date,
                priority=self._explicit_priority(user_message),
            )
        due_prefix = (
            f"{self._due_date_label(task.due_date, intent.language)} "
            if task.due_date is not None
            else ""
        )
        due_suffix = (
            f" (due {self._due_date_label(task.due_date, intent.language).lower()})"
            if task.due_date is not None
            and intent.language is TaskLanguage.ENGLISH
            else ""
        )
        return self._message(
            intent.language,
            "created",
            title=task.title,
            due_prefix=due_prefix,
            due_suffix=due_suffix,
        )

    async def _create_reminder(self, intent: TaskIntent) -> str:
        if self.reminder_service is None:
            return self._message(intent.language, "clarify")
        if intent.minutes_before is None:
            return self._message(intent.language, "need_reminder_duration")
        task, matches = await self._resolve_task(intent.task_reference)
        if task is None:
            if len(matches) > 1:
                options = "\n".join(f"- {item.title}" for item in matches[:5])
                return (
                    f"{self._message(intent.language, 'ambiguous')}\n{options}"
                )
            return self._message(
                intent.language,
                "need_task" if not intent.task_reference else "not_found",
            )
        try:
            await self.reminder_service.create_reminder(
                task_id=task.id,
                minutes_before=intent.minutes_before,
            )
        except ReminderConflictError:
            return self._message(intent.language, "reminder_conflict")
        return self._message(
            intent.language, "reminder_created", title=task.title
        )

    async def _list_reminders(self, language: TaskLanguage) -> str:
        if self.reminder_service is None:
            return self._message(language, "no_reminders")
        reminders = await self.reminder_service.list_reminders(
            ReminderStatus.SCHEDULED
        )
        if not reminders:
            return self._message(language, "no_reminders")
        lines = [self._message(language, "list_reminders")]
        for reminder in reminders:
            task = await self.repository.get_task(reminder.task_id)
            title = task.title if task is not None else "[task deleted]"
            local_time = reminder.reminder_time.astimezone(
                self.local_timezone
            ).strftime("%Y-%m-%d %H:%M")
            lines.append(f"- {title} ({local_time})")
        return "\n".join(lines)

    async def _manage_reminder(self, intent: TaskIntent) -> str:
        if self.reminder_service is None:
            return self._message(intent.language, "need_reminder")
        if (
            intent.action is TaskAction.SNOOZE_REMINDER
            and intent.snooze_minutes is None
        ):
            return self._message(intent.language, "need_snooze_duration")
        reference = intent.reminder_reference or intent.task_reference
        if reference and reference.casefold() in {
            "this reminder",
            "that reminder",
            "current reminder",
        }:
            reference = None
        allow_delivered = intent.action is TaskAction.SNOOZE_REMINDER
        reminder = await self._resolve_reminder(
            reference, allow_delivered=allow_delivered
        )
        if reminder is None:
            if reference is None:
                candidates = await self.reminder_service.list_reminders(
                    None if allow_delivered else ReminderStatus.SCHEDULED
                )
                if allow_delivered:
                    candidates = [
                        item
                        for item in candidates
                        if item.status is not ReminderStatus.CANCELLED
                    ]
                if not candidates:
                    return self._message(intent.language, "no_reminders")
                if len(candidates) > 1:
                    return self._message(
                        intent.language, "ambiguous_reminder"
                    )
            return self._message(intent.language, "need_reminder")
        task = await self.repository.get_task(reminder.task_id)
        title = task.title if task is not None else "[task deleted]"
        try:
            if intent.action is TaskAction.SNOOZE_REMINDER:
                minutes = intent.snooze_minutes or 5
                await self.reminder_service.snooze_reminder(
                    reminder.id, minutes
                )
                return self._message(
                    intent.language,
                    "reminder_snoozed",
                    minutes=str(minutes),
                )
            await self.reminder_service.cancel_reminder(reminder.id)
            return self._message(
                intent.language, "reminder_cancelled", title=title
            )
        except ReminderConflictError:
            return self._message(intent.language, "need_reminder")

    async def _resolve_reminder(
        self, reference: str | None, *, allow_delivered: bool = False
    ) -> ReminderRecord | None:
        if self.reminder_service is None:
            return None
        reminders = await self.reminder_service.list_reminders(
            None if allow_delivered else ReminderStatus.SCHEDULED
        )
        if allow_delivered:
            reminders = [
                item
                for item in reminders
                if item.status is not ReminderStatus.CANCELLED
            ]
        if not reference:
            return reminders[0] if len(reminders) == 1 else None
        normalized = " ".join(reference.casefold().split())
        try:
            reference_id = str(UUID(reference))
        except ValueError:
            reference_id = ""
        if reference_id:
            return next(
                (item for item in reminders if item.id == reference_id), None
            )
        matches = []
        for reminder in reminders:
            task = await self.repository.get_task(reminder.task_id)
            if task is not None and normalized in task.title.casefold():
                matches.append(reminder)
        return matches[0] if len(matches) == 1 else None

    async def _update(
        self, task: TaskRecord, intent: TaskIntent, user_message: str
    ) -> str:
        updates: dict[str, object] = {}
        if intent.new_title:
            updates["title"] = _TITLE_COMMAND_SUFFIX.sub(
                "", intent.new_title
            ).strip()
        if intent.new_description:
            updates["description"] = intent.new_description.strip()
        priority = self._explicit_priority(user_message)
        if priority is not None:
            updates["priority"] = priority
        elif intent.clear_priority:
            updates["priority"] = None
        if intent.due_date_expression:
            due_date = self._due_date(intent, user_message)
            if due_date is None:
                return self._message(intent.language, "bad_date")
            updates["due_date"] = due_date
        elif intent.clear_due_date:
            updates["due_date"] = None
        if intent.status is not None:
            updates["status"] = intent.status
        if not updates:
            return self._message(intent.language, "need_update")

        updated = await self.repository.update_task(task.id, updates)
        if updated is None:
            return self._message(intent.language, "not_found")
        return self._message(intent.language, "updated", title=updated.title)

    async def _request_delete_confirmation(
        self, task: TaskRecord, intent: TaskIntent, session_id: str
    ) -> str:
        code = secrets.token_hex(3).upper()
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=5)
        await self.repository.create_delete_confirmation(
            session_id, task.id, code, intent.language.value, expires_at
        )
        return self._message(
            intent.language,
            "delete_prompt",
            title=task.title,
            code=code,
        )

    def _due_date(
        self, intent: TaskIntent, user_message: str
    ) -> datetime | None:
        if not intent.due_date_expression:
            return None
        parsed_message = parse_due_date(
            user_message,
            timezone_name=self.timezone_name,
        )
        if parsed_message is not None:
            return parsed_message
        if intent.due_date_expression.casefold() not in user_message.casefold():
            return None
        return parse_due_date(
            intent.due_date_expression,
            timezone_name=self.timezone_name,
        )

    def _due_date_label(
        self, due_date: datetime, language: TaskLanguage
    ) -> str:
        local_due_date = due_date.astimezone(self.local_timezone)
        today = datetime.now(self.local_timezone).date()
        days = (local_due_date.date() - today).days
        if days == 0:
            labels = {
                TaskLanguage.ENGLISH: "Today",
                TaskLanguage.TANGLISH: "Innaikku",
                TaskLanguage.TAMIL: "இன்று",
                TaskLanguage.HINDI: "आज",
                TaskLanguage.URDU: "آج",
            }
            return labels[language]
        if days == 1:
            labels = {
                TaskLanguage.ENGLISH: "Tomorrow",
                TaskLanguage.TANGLISH: "Tomorrow",
                TaskLanguage.TAMIL: "நாளை",
                TaskLanguage.HINDI: "कल",
                TaskLanguage.URDU: "کل",
            }
            return labels[language]
        return local_due_date.strftime("%Y-%m-%d")

    @staticmethod
    def _response_language(
        detected: TaskLanguage, user_message: str
    ) -> TaskLanguage:
        tanglish_markers = (
            "macha",
            "panna",
            "pannu",
            "pannunga",
            "panniten",
            "enna",
            "venum",
            "irukku",
            "naalai",
            "naale",
        )
        lowered = user_message.casefold()
        if any(
            re.search(rf"\b{re.escape(marker)}\b", lowered)
            for marker in tanglish_markers
        ):
            return TaskLanguage.TANGLISH
        if user_message.isascii() and re.search(
            r"\b(?:remind(?:er)?|snooze|cancel)\b", lowered
        ):
            return TaskLanguage.ENGLISH
        return detected

    @staticmethod
    def _explicit_priority(user_message: str) -> TaskPriority | None:
        text = user_message.casefold()
        terms = {
            TaskPriority.LOW: (
                r"\blow(?:\s+priority)?\b",
                "low priority",
                "குறைந்த முன்னுரிமை",
                "कम प्राथमिकता",
                "کم ترجیح",
            ),
            TaskPriority.MEDIUM: (
                r"\bmedium(?:\s+priority)?\b",
                r"\bnormal\s+priority\b",
                "நடுத்தர முன்னுரிமை",
                "मध्यम प्राथमिकता",
                "درمیانی ترجیح",
            ),
            TaskPriority.HIGH: (
                r"\bhigh(?:\s+priority)?\b",
                r"\burgent\b",
                "உயர் முன்னுரிமை",
                "அவசரம்",
                "उच्च प्राथमिकता",
                "तुरंत",
                "اعلی ترجیح",
                "فوری",
            ),
        }
        found = {
            priority
            for priority, patterns in terms.items()
            if any(
                re.search(pattern, text)
                if pattern.startswith(r"\b")
                else pattern in text
                for pattern in patterns
            )
        }
        return next(iter(found)) if len(found) == 1 else None

    @staticmethod
    def _has_clear_create_request(user_message: str) -> bool:
        text = user_message.casefold()
        if TaskTool._is_hypothetical(text) or TaskTool._is_negated(text):
            return False
        patterns = (
            r"\b(?:create|add|make|schedule)\b",
            r"\bremind\s+me\b",
            r"\bremind\s+pannu(?:nga)?\b",
            r"\b(?:create|add|make)\s+pannu(?:nga)?\b",
            r"\b(?:உருவாக்கு|சேர்|நினைவூட்டு)\b",
            r"\b(?:बनाओ|बनाइए|जोड़ो|याद\s+दिलाओ)\b",
            r"(?:بناؤ|بنائیں|شامل\s+کرو|یاد\s+دلاؤ)",
        )
        return any(re.search(pattern, text) for pattern in patterns)

    @staticmethod
    def _has_explicit_mutation_request(
        action: TaskAction, user_message: str
    ) -> bool:
        text = user_message.casefold()
        if TaskTool._is_hypothetical(text) or TaskTool._is_negated(text):
            return False
        if action is TaskAction.CREATE:
            return TaskTool._has_clear_create_request(user_message)
        if action is TaskAction.CREATE_REMINDER:
            return bool(
                re.search(r"\bremind\s+me\b", text)
                or re.search(r"\bset\s+(?:a\s+)?reminder\b", text)
                or re.search(r"\breminder\b.*\bbefore\b", text)
            )
        if action is TaskAction.SNOOZE_REMINDER:
            return bool(
                re.search(r"\bsnooze\b", text)
                and re.search(
                    r"\b(?:5|five|15|fifteen|30|thirty|60|sixty)\s*"
                    r"(?:minutes?|mins?|hours?)\b",
                    text,
                )
            )
        if action is TaskAction.CANCEL_REMINDER:
            return bool(
                re.search(r"\bcancel\b.*\breminder\b", text)
                or re.search(r"\breminder\b.*\bcancel\b", text)
                or "நினைவூட்டல்" in text
                and "ரத்து" in text
                or "रिमाइंडर" in text
                and "रद्द" in text
                or "یاددہانی" in text
                and "منسوخ" in text
            )
        return False

    @staticmethod
    def _is_hypothetical(text: str) -> bool:
        return bool(
            re.search(
                r"\b(?:maybe|perhaps|should i|should we|what if|how to|"
                r"how do i|can i|could i)\b",
                text,
            )
        )

    @staticmethod
    def _is_negated(text: str) -> bool:
        return bool(
            re.search(
                r"\b(?:don't|do not|never|avoid|shouldn't|should not)\b.*"
                r"\b(?:create|add|make|schedule|remind|snooze|cancel|delete)\b",
                text,
            )
        )

    @staticmethod
    def _normalize_create_title(proposed_title: str, user_message: str) -> str:
        title = _GREETING_PREFIX.sub("", proposed_title.strip())
        title = _TITLE_COMMAND_SUFFIX.sub("", title).strip()
        if title:
            return title

        grounded_title = user_message.strip()
        grounded_title = _GREETING_PREFIX.sub("", grounded_title)
        grounded_title = re.sub(
            r"^(?:day after tomorrow|tomorrow|today|next\s+"
            r"(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|"
            r"in\s+(?:\d+|one|two|three)\s+days?|this weekend|"
            r"naalai|naale)\b[\s,:!-]*",
            "",
            grounded_title,
            flags=re.IGNORECASE,
        )
        grounded_title = re.sub(
            r"\bremind\s+pannu(?:nga)?\b|\bremind\s+me(?:\s+to)?\b",
            "",
            grounded_title,
            flags=re.IGNORECASE,
        )
        grounded_title = grounded_title.strip(" ,.!?")
        grounded_title = _TITLE_COMMAND_SUFFIX.sub("", grounded_title)
        grounded_title = re.sub(r"\s+", " ", grounded_title).strip(" ,.!?")
        return grounded_title or title

    async def _resolve_task(
        self, reference: str | None
    ) -> tuple[TaskRecord | None, list[TaskRecord]]:
        if not reference:
            return None, []
        try:
            task_id = str(UUID(reference))
        except ValueError:
            task_id = ""
        if task_id:
            task = await self.repository.get_task(task_id)
            return (task, [task] if task is not None else [])

        tasks = await self.repository.list_tasks()
        normalized_reference = " ".join(reference.casefold().split())
        exact_matches = [
            task
            for task in tasks
            if " ".join(task.title.casefold().split()) == normalized_reference
        ]
        if exact_matches:
            matches = exact_matches
        else:
            matches = [
                task
                for task in tasks
                if normalized_reference
                in " ".join(task.title.casefold().split())
            ]
        if len(matches) == 1:
            return matches[0], matches
        return None, matches

    def _list_response(
        self, tasks: list[TaskRecord], heading: str, language: TaskLanguage
    ) -> str:
        if not tasks:
            return self._message(language, "empty")
        lines = [self._message(language, heading)]
        for task in tasks:
            lines.append(f"- {self._task_summary(task)}")
        return "\n".join(lines)

    def _task_details(self, task: TaskRecord, language: TaskLanguage) -> str:
        return (
            f"{self._message(language, 'task_detail')}\n"
            f"- {self._task_summary(task)}\n"
            f"- {task.description}"
        )

    def _task_summary(self, task: TaskRecord) -> str:
        priority = task.priority.value if task.priority is not None else "none"
        due_date = (
            task.due_date.astimezone(self.local_timezone).strftime("%Y-%m-%d %H:%M")
            if task.due_date is not None
            else "none"
        )
        return (
            f"{task.title} [status: {task.status.value}; "
            f"priority: {priority}; due: {due_date}]"
        )

    @staticmethod
    def _message(
        language: TaskLanguage, key: str, **values: str
    ) -> str:
        return _MESSAGES[language][key].format(**values)
