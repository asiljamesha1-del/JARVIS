"""Shared bounded conversation context selection."""

from collections.abc import Sequence

from app.models.conversation import ConversationMessage


def select_recent_context(
    messages: Sequence[ConversationMessage], max_characters: int
) -> list[ConversationMessage]:
    selected: list[ConversationMessage] = []
    character_count = 0
    for message in reversed(messages):
        message_length = len(message.content)
        if selected and character_count + message_length > max_characters:
            break
        selected.append(message)
        character_count += message_length
    selected.reverse()
    return selected
