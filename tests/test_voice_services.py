"""Tests for voice audio validation, language selection, and providers."""

from io import BytesIO
from pathlib import Path
import subprocess
import tempfile
import unittest
import wave
from unittest.mock import Mock, patch

from app.voice.audio import AudioProcessingService
from app.voice.errors import (
    AudioTooLargeError,
    AudioValidationError,
    ExternalPiperUnavailableError,
    LocalSpeechModelUnavailableError,
    NoSpeechDetectedError,
    UnsupportedSpeechLanguageError,
    VoiceSynthesisError,
    VoiceSynthesisUnavailableError,
)
from app.voice.language import detect_response_language
from app.voice.models import SynthesizedAudio, Transcription
from app.voice.providers.piper import PiperProvider
from app.voice.providers.faster_whisper import FasterWhisperProvider
from app.voice.service import VoiceOrchestrator


def make_wav() -> bytes:
    output = BytesIO()
    with wave.open(output, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(16_000)
        wav_file.writeframes(b"\x00\x00" * 16_000)
    return output.getvalue()


class FakeSTTProvider:
    def __init__(
        self,
        result: Transcription | None = None,
        error: Exception | None = None,
    ) -> None:
        self.result = result or Transcription(
            text="Show my pending tasks.",
            language="en",
            confidence=0.98,
            duration_seconds=1.0,
        )
        self.error = error
        self.audio_paths: list[Path] = []

    async def transcribe(self, audio_path: Path) -> Transcription:
        self.audio_paths.append(audio_path)
        if self.error is not None:
            raise self.error
        return self.result

    def status(self) -> dict[str, object]:
        return {"provider": "fake-stt", "available": True}


class FakeTTSProvider:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str | None, str | None]] = []

    async def synthesize(
        self,
        text: str,
        *,
        language: str | None = None,
        voice: str | None = None,
    ) -> SynthesizedAudio:
        self.calls.append((text, language, voice))
        return SynthesizedAudio(
            content=make_wav(),
            language=language or "en",
            voice=voice or "test-voice",
        )

    def status(self) -> dict[str, object]:
        return {"provider": "fake-tts", "available": True}


class VoiceServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_valid_audio_is_transcribed_and_temporary_file_removed(self) -> None:
        audio = AudioProcessingService(
            max_upload_bytes=1_000_000,
            max_duration_seconds=10,
        )
        stt = FakeSTTProvider()
        service = VoiceOrchestrator(
            audio,
            stt,
            FakeTTSProvider(),
            max_transcript_chars=12_000,
            max_upload_mb=1,
            max_audio_seconds=10,
        )

        result = await service.transcribe(make_wav(), "audio/wav")

        self.assertEqual(result.text, "Show my pending tasks.")
        self.assertEqual(result.language, "en")
        self.assertEqual(len(stt.audio_paths), 1)
        self.assertFalse(stt.audio_paths[0].exists())

    async def test_silence_and_unsupported_languages_are_reported(self) -> None:
        with tempfile.TemporaryDirectory():
            service = VoiceOrchestrator(
                AudioProcessingService(
                    max_upload_bytes=1_000_000,
                    max_duration_seconds=10,
                ),
                FakeSTTProvider(
                    Transcription("", "en", 0.9, 1.0)
                ),
                FakeTTSProvider(),
                max_transcript_chars=12_000,
                max_upload_mb=1,
                max_audio_seconds=10,
            )
            with self.assertRaises(NoSpeechDetectedError):
                await service.transcribe(make_wav(), "audio/wav")

            service.stt = FakeSTTProvider(
                Transcription("bonjour", "fr", 0.9, 1.0)
            )
            with self.assertRaises(UnsupportedSpeechLanguageError):
                await service.transcribe(make_wav(), "audio/wav")

    async def test_invalid_corrupted_and_oversized_audio_are_rejected(self) -> None:
        processor = AudioProcessingService(
            max_upload_bytes=100,
            max_duration_seconds=10,
        )
        with self.assertRaises(AudioValidationError):
            processor.stage(b"", "audio/wav")
        with self.assertRaises(AudioValidationError):
            processor.stage(b"not audio", "audio/wav")
        with self.assertRaises(AudioValidationError):
            processor.stage(b"RIFF\x00\x00\x00\x00WAVE", "audio/mp3")
        with self.assertRaises(AudioTooLargeError):
            processor.stage(b"x" * 101, "audio/wav")

        with self.assertRaises(AudioValidationError):
            AudioProcessingService(
                max_upload_bytes=1_000_000,
                max_duration_seconds=10,
            ).stage(
                b"RIFF\x00\x00\x00\x00WAVEcorrupt",
                "audio/wav",
            )

    async def test_audio_format_detection_covers_all_supported_containers(self) -> None:
        from app.voice.audio import _detect_format

        samples = {
            "wav": b"RIFF\x24\x00\x00\x00WAVEfmt ",
            "flac": b"fLaC\x00\x00\x00\x22",
            "ogg": b"OggS\x00\x02\x00\x00",
            "webm": b"\x1a\x45\xdf\xa3\x01\x00\x00\x00",
            "m4a": b"\x00\x00\x00\x18ftypM4A ",
            "mp3": b"ID3\x03\x00\x00\x00\x00",
            "aac": b"\xff\xf1\x50\x80",
        }
        for expected, header in samples.items():
            self.assertEqual(_detect_format(header), expected)

    async def test_audio_duration_limit_and_missing_pyav_dependency(self) -> None:
        import builtins
        from app.voice.errors import VoiceProviderUnavailableError

        processor = AudioProcessingService(
            max_upload_bytes=1_000_000,
            max_duration_seconds=0.5,
        )
        with self.assertRaisesRegex(AudioTooLargeError, "duration limit"):
            processor.stage(make_wav(), "audio/wav")

        real_import = builtins.__import__

        def block_av(name: str, *args: object, **kwargs: object) -> object:
            if name == "av":
                raise ImportError("av not installed")
            return real_import(name, *args, **kwargs)

        valid_processor = AudioProcessingService(
            max_upload_bytes=1_000_000,
            max_duration_seconds=10,
        )
        with patch("builtins.__import__", side_effect=block_av):
            with self.assertRaisesRegex(
                VoiceProviderUnavailableError,
                "local audio decoder is not installed",
            ):
                valid_processor.stage(make_wav(), "audio/wav")

    async def test_missing_piper_voice_does_not_fall_back_to_another_language(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            provider = PiperProvider(
                voice_dir=Path(directory),
                voices={"en": "en_US-joe-medium"},
            )
            with self.assertRaises(VoiceSynthesisUnavailableError):
                await provider.synthesize("வணக்கம்", language="ta")
            with self.assertRaises(VoiceSynthesisUnavailableError):
                await provider.synthesize("Hello", language="tanglish")

    async def test_empty_piper_wav_is_rejected(self) -> None:
        empty_wav = BytesIO()
        with wave.open(empty_wav, "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(22_050)
        empty_wav_bytes = empty_wav.getvalue()

        def write_empty_wav(command: list[str], **_kwargs: object) -> Mock:
            out_index = command.index("--output_file") + 1
            Path(command[out_index]).write_bytes(empty_wav_bytes)
            return Mock(returncode=0, stderr=b"")

        with tempfile.TemporaryDirectory() as directory:
            voice_dir = Path(directory)
            fake_exe = voice_dir / "piper.exe"
            fake_exe.write_bytes(b"")
            voice_name = "en_US-test-medium"
            (voice_dir / f"{voice_name}.onnx").touch()
            (voice_dir / f"{voice_name}.onnx.json").touch()
            provider = PiperProvider(
                voice_dir=voice_dir,
                voices={"en": voice_name},
                executable=fake_exe,
            )
            with patch(
                "app.voice.providers.piper.subprocess.run",
                side_effect=write_empty_wav,
            ):
                with self.assertRaises(VoiceSynthesisError):
                    await provider.synthesize("Hello", language="en")

    async def test_external_piper_synthesizes_with_shell_false_and_stdin(self) -> None:
        wav_bytes = make_wav()
        captured: dict[str, object] = {}

        def fake_run(command: list[str], **kwargs: object) -> Mock:
            captured["command"] = command
            captured["kwargs"] = kwargs
            out_index = command.index("--output_file") + 1
            Path(command[out_index]).write_bytes(wav_bytes)
            return Mock(returncode=0, stderr=b"")

        with tempfile.TemporaryDirectory() as directory:
            voice_dir = Path(directory)
            fake_exe = voice_dir / "piper.exe"
            fake_exe.write_bytes(b"")
            voice_name = "en_US-joe-medium"
            (voice_dir / f"{voice_name}.onnx").touch()
            (voice_dir / f"{voice_name}.onnx.json").touch()
            provider = PiperProvider(
                voice_dir=voice_dir,
                voices={"en": voice_name},
                executable=fake_exe,
                timeout_seconds=12.0,
            )
            status = provider.status()
            self.assertEqual(status["mode"], "external")
            self.assertTrue(status["engine_installed"])
            self.assertTrue(status["available"])
            self.assertNotIn(str(fake_exe), str(status))

            secret_text = "Confidential reminder text"
            with patch(
                "app.voice.providers.piper.subprocess.run",
                side_effect=fake_run,
            ):
                result = await provider.synthesize(secret_text, language="en")

            self.assertEqual(result.content, wav_bytes)
            self.assertEqual(result.language, "en")
            self.assertEqual(result.voice, voice_name)
            command = captured["command"]
            kwargs = captured["kwargs"]
            assert isinstance(command, list)
            assert isinstance(kwargs, dict)
            self.assertIs(kwargs["shell"], False)
            self.assertEqual(kwargs["timeout"], 12.0)
            self.assertEqual(kwargs["input"], secret_text.encode("utf-8"))
            self.assertNotIn(secret_text, " ".join(command))
            self.assertIn("--model", command)
            self.assertIn("--config", command)
            self.assertIn("--output_file", command)

    async def test_external_piper_missing_and_invalid_executable(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            voice_dir = Path(directory)
            voice_name = "en_US-joe-medium"
            (voice_dir / f"{voice_name}.onnx").touch()
            (voice_dir / f"{voice_name}.onnx.json").touch()

            # Not configured
            unconfigured = PiperProvider(
                voice_dir=voice_dir,
                voices={"en": voice_name},
                executable=None,
            )
            self.assertFalse(unconfigured.status()["engine_installed"])
            self.assertFalse(unconfigured.status()["available"])
            with self.assertRaisesRegex(
                ExternalPiperUnavailableError,
                "JARVIS_PIPER_EXECUTABLE",
            ):
                await unconfigured.synthesize("Hello", language="en")

            # Missing path
            missing = PiperProvider(
                voice_dir=voice_dir,
                voices={"en": voice_name},
                executable=voice_dir / "missing_piper.exe",
            )
            self.assertFalse(missing.status()["engine_installed"])
            with self.assertRaisesRegex(
                ExternalPiperUnavailableError,
                "not installed or configured",
            ):
                await missing.synthesize("Hello", language="en")

            # Directory instead of executable
            subdir = voice_dir / "dir.exe"
            subdir.mkdir()
            is_dir = PiperProvider(
                voice_dir=voice_dir,
                voices={"en": voice_name},
                executable=subdir,
            )
            self.assertFalse(is_dir.status()["engine_installed"])
            with self.assertRaisesRegex(
                ExternalPiperUnavailableError,
                "invalid",
            ):
                await is_dir.synthesize("Hello", language="en")

            # Script wrapper (.bat) rejected on Windows
            bat_file = voice_dir / "piper.bat"
            bat_file.write_text("@echo off\n", encoding="utf-8")
            bat_provider = PiperProvider(
                voice_dir=voice_dir,
                voices={"en": voice_name},
                executable=bat_file,
            )
            self.assertFalse(bat_provider.status()["engine_installed"])
            with self.assertRaisesRegex(
                ExternalPiperUnavailableError,
                "invalid",
            ):
                await bat_provider.synthesize("Hello", language="en")

    async def test_external_piper_timeout_and_nonzero_exit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            voice_dir = Path(directory)
            fake_exe = voice_dir / "piper.exe"
            fake_exe.write_bytes(b"")
            voice_name = "en_US-joe-medium"
            (voice_dir / f"{voice_name}.onnx").touch()
            (voice_dir / f"{voice_name}.onnx.json").touch()
            provider = PiperProvider(
                voice_dir=voice_dir,
                voices={"en": voice_name},
                executable=fake_exe,
                timeout_seconds=1.5,
            )

            with patch(
                "app.voice.providers.piper.subprocess.run",
                side_effect=subprocess.TimeoutExpired(cmd="piper", timeout=1.5),
            ):
                with self.assertRaisesRegex(VoiceSynthesisError, "timed out"):
                    await provider.synthesize("Hello", language="en")

            with patch(
                "app.voice.providers.piper.subprocess.run",
                return_value=Mock(returncode=1, stderr=b"sensitive failure"),
            ):
                with self.assertRaisesRegex(
                    VoiceSynthesisError,
                    "Local speech synthesis failed",
                ):
                    await provider.synthesize("Secret input", language="en")

    async def test_external_piper_preserves_all_four_languages(self) -> None:
        wav_bytes = make_wav()
        voices = {
            "en": "en_US-joe-medium",
            "ta": "ta_IN-google-medium",
            "hi": "hi_IN-rohan-medium",
            "ur": "ur_PK-fasih-medium",
        }
        samples = {
            "en": "Hello",
            "ta": "வணக்கம்",
            "hi": "नमस्ते",
            "ur": "السلام عليكم",
        }

        def fake_run(command: list[str], **_kwargs: object) -> Mock:
            out_index = command.index("--output_file") + 1
            Path(command[out_index]).write_bytes(wav_bytes)
            return Mock(returncode=0, stderr=b"")

        with tempfile.TemporaryDirectory() as directory:
            voice_dir = Path(directory)
            fake_exe = voice_dir / "piper.exe"
            fake_exe.write_bytes(b"")
            for voice_name in voices.values():
                (voice_dir / f"{voice_name}.onnx").touch()
                (voice_dir / f"{voice_name}.onnx.json").touch()

            provider = PiperProvider(
                voice_dir=voice_dir,
                voices=voices,
                executable=fake_exe,
            )
            status = provider.status()
            self.assertEqual(set(status["supported_languages"]), {"en", "ta", "hi", "ur"})

            with patch(
                "app.voice.providers.piper.subprocess.run",
                side_effect=fake_run,
            ):
                for lang, text in samples.items():
                    result = await provider.synthesize(text, language=lang)
                    self.assertEqual(result.language, lang)
                    self.assertEqual(result.voice, voices[lang])
                    self.assertEqual(result.content, wav_bytes)

    async def test_packaged_stt_fails_fast_when_local_cache_is_empty(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            provider = FasterWhisperProvider(
                model_name="small",
                local_files_only=True,
                device="auto",
                compute_type="auto",
                model_cache_dir=Path(directory),
                cpu_threads=2,
            )
            with patch("faster_whisper.WhisperModel") as whisper_model:
                with self.assertRaisesRegex(
                    LocalSpeechModelUnavailableError,
                    "unavailable in local-only mode",
                ):
                    provider._get_model()

            whisper_model.assert_not_called()

    async def test_packaged_stt_can_fail_without_downloading_missing_model(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            snapshot_dir = (
                Path(directory)
                / "models--Systran--faster-whisper-small"
                / "snapshots"
                / "rev1"
            )
            snapshot_dir.mkdir(parents=True)
            (snapshot_dir / "model.bin").touch()
            provider = FasterWhisperProvider(
                model_name="small",
                local_files_only=True,
                device="cpu",
                compute_type="int8",
                model_cache_dir=Path(directory),
                cpu_threads=2,
            )
            with patch(
                "faster_whisper.WhisperModel",
                side_effect=RuntimeError("model missing"),
            ) as whisper_model:
                with self.assertRaisesRegex(
                    LocalSpeechModelUnavailableError,
                    "unavailable in local-only mode",
                ):
                    provider._get_model()

            whisper_model.assert_called_once()
            self.assertTrue(whisper_model.call_args.kwargs["local_files_only"])

    async def test_auto_device_does_not_retry_cpu_on_missing_model_error(self) -> None:
        class LocalEntryNotFoundError(Exception):
            pass

        with tempfile.TemporaryDirectory() as directory:
            snapshot_dir = (
                Path(directory)
                / "models--Systran--faster-whisper-small"
                / "snapshots"
                / "rev1"
            )
            snapshot_dir.mkdir(parents=True)
            (snapshot_dir / "model.bin").touch()
            provider = FasterWhisperProvider(
                model_name="small",
                local_files_only=True,
                device="auto",
                compute_type="auto",
                model_cache_dir=Path(directory),
                cpu_threads=2,
            )
            with (
                patch("ctranslate2.get_cuda_device_count", return_value=1),
                patch(
                    "faster_whisper.WhisperModel",
                    side_effect=LocalEntryNotFoundError("not cached"),
                ) as whisper_model,
            ):
                with self.assertRaisesRegex(
                    LocalSpeechModelUnavailableError,
                    "unavailable in local-only mode",
                ):
                    provider._get_model()

            whisper_model.assert_called_once()

    async def test_response_language_detection_does_not_map_tanglish_to_english(
        self,
    ) -> None:
        self.assertEqual(detect_response_language("Hello there"), "en")
        self.assertEqual(detect_response_language("வணக்கம்"), "ta")
        self.assertEqual(detect_response_language("नमस्ते"), "hi")
        self.assertEqual(detect_response_language("السلام عليكم"), "ur")
        self.assertEqual(
            detect_response_language("Macha, Python study panniten."),
            "tanglish",
        )

