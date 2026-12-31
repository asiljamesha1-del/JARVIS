"""Phase E smoke check for JARVIS audio formats and faster-whisper imports."""

from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
from io import BytesIO
import os
from pathlib import Path
import sys
import wave


@contextmanager
def registered_dll_directories(dll_dirs):
    with ExitStack() as stack:
        for dll_dir in dll_dirs:
            resolved = dll_dir.resolve()
            if not resolved.is_dir():
                raise RuntimeError(f"DLL directory does not exist: {resolved}")
            add_dll_directory = getattr(os, "add_dll_directory", None)
            if add_dll_directory is None:
                raise RuntimeError(
                    "os.add_dll_directory() is required on Windows for this verification"
                )
            try:
                handle = add_dll_directory(str(resolved))
            except Exception as exc:
                raise RuntimeError(
                    f"Failed to register DLL directory {resolved}: {exc}"
                ) from exc
            stack.callback(handle.close)
        yield


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Verify PyAV audio formats and container support."
    )
    parser.add_argument(
        "--dll-dir",
        type=Path,
        required=True,
        help="Explicit FFmpeg DLL directory.",
    )
    parser.add_argument(
        "--approved-runtime-dir",
        action="append",
        type=Path,
        default=[],
        help="Additional explicitly approved runtime dependency directory.",
    )
    return parser.parse_args(argv)


def run_verification(av, required_formats):
    with av.open(BytesIO(make_wav_bytes())) as container:
        audio_streams = list(container.streams.audio)
        assert len(audio_streams) == 1, "Expected 1 audio stream in WAV"
        duration = container.duration / av.time_base
        assert duration > 0, "Expected positive WAV duration"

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


def verify_faster_whisper_import():
    try:
        import faster_whisper.audio
    except ImportError as exc:
        print(f"Unable to import faster_whisper.audio: {exc}", file=sys.stderr)
        return 1
    print("faster_whisper.audio import OK")
    return 0


def make_wav_bytes() -> bytes:
    buf = BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16_000)
        wf.writeframes(b"\x00\x00" * 16_000)
    return buf.getvalue()


def main(argv=None) -> int:
    args = parse_args(argv)
    approved_runtime_dirs = [path.resolve() for path in args.approved_runtime_dir]
    for directory in (args.dll_dir.resolve(), *approved_runtime_dirs):
        if not directory.is_dir():
            print(f"DLL directory does not exist: {directory}", file=sys.stderr)
            return 1

    try:
        with registered_dll_directories(
            (args.dll_dir.resolve(), *approved_runtime_dirs)
        ):
            try:
                import av
            except ImportError as exc:
                print(
                    f"Unable to import av after registering DLL directories: {exc}",
                    file=sys.stderr,
                )
                return 1
            verification_result = run_verification(
                av,
                ("wav", "flac", "ogg", "webm", "mov", "mp3", "aac"),
            )
            if verification_result != 0:
                return verification_result
            return verify_faster_whisper_import()
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
