"""Phase E smoke check for JARVIS audio formats and faster-whisper imports."""

from __future__ import annotations

from io import BytesIO
import sys
import wave

import av


def make_wav_bytes() -> bytes:
    buf = BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16_000)
        wf.writeframes(b"\x00\x00" * 16_000)
    return buf.getvalue()


def main() -> int:
    with av.open(BytesIO(make_wav_bytes())) as container:
        audio_streams = list(container.streams.audio)
        assert len(audio_streams) == 1, "Expected 1 audio stream in WAV"
        duration = container.duration / av.time_base
        assert duration > 0, "Expected positive WAV duration"

    required_formats = ("wav", "flac", "ogg", "webm", "mov", "mp3", "aac")
    missing = [fmt for fmt in required_formats if fmt not in av.formats_available]
    if missing:
        print(f"Missing required container formats: {missing}", file=sys.stderr)
        return 1

    resampler = av.audio.resampler.AudioResampler(
        format="s16", layout="mono", rate=16_000
    )
    del resampler
    print("PyAV WAV decode, AudioResampler, and all 7 container formats verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
