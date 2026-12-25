"""Lightweight script-based language selection for local TTS voices."""

import re

from app.voice.models import normalize_language


_TANGLISH_MARKERS = re.compile(
    r"\b(?:macha|panna|pannu|enna|venum|iruka|seri|illa|illai|"
    r"romba|inga|konjam|sollu|nalla)\b",
    re.IGNORECASE,
)


def detect_response_language(text: str, fallback: str | None = None) -> str | None:
    tamil = sum("\u0b80" <= char <= "\u0bff" for char in text)
    devanagari = sum("\u0900" <= char <= "\u097f" for char in text)
    arabic = sum(
        "\u0600" <= char <= "\u06ff"
        or "\u0750" <= char <= "\u077f"
        or "\u08a0" <= char <= "\u08ff"
        for char in text
    )
    latin = sum(char.isascii() and char.isalpha() for char in text)

    script_counts = {"ta": tamil, "hi": devanagari, "ur": arabic}
    detected_script = max(script_counts, key=script_counts.get)
    if script_counts[detected_script] > 0:
        return detected_script
    if latin and _TANGLISH_MARKERS.search(text):
        return "tanglish"
    if latin:
        return "en"
    if fallback:
        normalized_fallback = normalize_language(fallback)
        if normalized_fallback in {"en", "ta", "hi", "ur"}:
            return normalized_fallback
    return None
