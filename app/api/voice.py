"""HTTP endpoints for local speech input, output, and chat commands."""

import base64
import asyncio
from http import HTTPStatus
import logging
from typing import NoReturn
from uuid import UUID

from fastapi import (
    APIRouter,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)

from app.api.chat import chat as run_chat_pipeline
from app.models.chat import ChatRequest, ChatResponse
from app.models.voice import (
    VoiceCommandResponse,
    VoiceSpeakRequest,
    VoiceTranscriptionResponse,
)
from app.voice.errors import (
    AudioTooLargeError,
    AudioValidationError,
    ExternalPiperUnavailableError,
    LocalSpeechModelUnavailableError,
    NoSpeechDetectedError,
    UnsupportedSpeechLanguageError,
    VoiceCommandTooLongError,
    VoiceProcessingError,
    VoiceProviderUnavailableError,
    VoiceSynthesisError,
    VoiceSynthesisUnavailableError,
)
from app.voice.models import SUPPORTED_LANGUAGES, Transcription
from app.voice.service import VoiceOrchestrator
from app.voice.wake_word import WakeWordService, WakeWordUnavailableError


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/voice", tags=["voice"])


def _voice_service(request: Request) -> VoiceOrchestrator:
    return request.app.state.voice_service


async def _read_upload(
    file: UploadFile, request: Request
) -> tuple[bytes, str | None]:
    maximum_bytes = request.app.state.settings.voice_max_upload_mb * 1024 * 1024
    try:
        content = await file.read(maximum_bytes + 1)
    finally:
        await file.close()
    if len(content) > maximum_bytes:
        raise HTTPException(
            status_code=HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            detail="The audio file exceeds the configured upload limit.",
        )
    return content, file.content_type


def _raise_voice_error(error: Exception) -> NoReturn:
    if isinstance(error, AudioTooLargeError):
        raise HTTPException(
            status_code=HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            detail=str(error),
        ) from error
    if isinstance(error, AudioValidationError):
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            detail=str(error),
        ) from error
    if isinstance(error, NoSpeechDetectedError):
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            detail=str(error),
        ) from error
    if isinstance(error, UnsupportedSpeechLanguageError):
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            detail={
                "message": "JARVIS voice does not support the detected language.",
                "language": error.language,
            },
        ) from error
    if isinstance(error, VoiceCommandTooLongError):
        raise HTTPException(
            status_code=HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            detail=str(error),
        ) from error
    if isinstance(error, VoiceSynthesisUnavailableError):
        error_status = (
            HTTPStatus.UNPROCESSABLE_ENTITY
            if error.unsupported_language
            else HTTPStatus.SERVICE_UNAVAILABLE
        )
        raise HTTPException(
            status_code=error_status,
            detail=str(error),
        ) from error
    if isinstance(error, VoiceProviderUnavailableError):
        logger.warning("Voice provider unavailable: %s", type(error).__name__)
        if isinstance(
            error,
            (LocalSpeechModelUnavailableError, ExternalPiperUnavailableError),
        ):
            raise HTTPException(
                status_code=HTTPStatus.SERVICE_UNAVAILABLE,
                detail=str(error),
            ) from error
        raise HTTPException(
            status_code=HTTPStatus.SERVICE_UNAVAILABLE,
            detail="The local voice provider is unavailable.",
        ) from error
    if isinstance(error, VoiceProcessingError):
        raise HTTPException(
            status_code=HTTPStatus.BAD_GATEWAY,
            detail=str(error),
        ) from error
    if isinstance(error, VoiceSynthesisError):
        raise HTTPException(
            status_code=HTTPStatus.BAD_GATEWAY,
            detail=str(error),
        ) from error
    raise RuntimeError("Unexpected voice service failure.") from error


def _transcription_response(
    result: Transcription,
) -> VoiceTranscriptionResponse:
    return VoiceTranscriptionResponse(
        text=result.text,
        language=result.language,
        language_name=SUPPORTED_LANGUAGES[result.language],
        confidence=result.confidence,
        duration_seconds=result.duration_seconds,
    )


@router.post("/transcribe", response_model=VoiceTranscriptionResponse)
async def transcribe_audio(
    request: Request,
    file: UploadFile = File(...),
) -> VoiceTranscriptionResponse:
    content, content_type = await _read_upload(file, request)
    try:
        result = await _voice_service(request).transcribe(content, content_type)
    except (
        AudioTooLargeError,
        AudioValidationError,
        NoSpeechDetectedError,
        UnsupportedSpeechLanguageError,
        VoiceCommandTooLongError,
        VoiceProcessingError,
        VoiceProviderUnavailableError,
    ) as exc:
        _raise_voice_error(exc)
    return _transcription_response(result)


@router.post("/speak")
async def speak_text(
    payload: VoiceSpeakRequest,
    request: Request,
) -> Response:
    try:
        audio = await _voice_service(request).speak(
            payload.text,
            language=payload.language,
            voice=payload.voice,
        )
    except (
        VoiceProviderUnavailableError,
        VoiceSynthesisError,
        VoiceSynthesisUnavailableError,
    ) as exc:
        _raise_voice_error(exc)
    return Response(
        content=audio.content,
        media_type=audio.content_type,
        headers={
            "X-JARVIS-TTS-Language": audio.language,
            "X-JARVIS-TTS-Voice": audio.voice,
        },
    )


@router.post("/command", response_model=VoiceCommandResponse)
async def voice_command(
    request: Request,
    file: UploadFile = File(...),
    session_id: UUID | None = Form(default=None),
    include_audio: bool = Form(default=False),
) -> VoiceCommandResponse:
    content, content_type = await _read_upload(file, request)

    async def chat_handler(
        message: str, current_session: UUID | None
    ) -> ChatResponse:
        return await run_chat_pipeline(
            ChatRequest(message=message, session_id=current_session),
            request,
        )

    try:
        result = await _voice_service(request).command(
            content,
            content_type,
            session_id=session_id,
            include_audio=include_audio,
            chat_handler=chat_handler,
        )
    except (
        AudioTooLargeError,
        AudioValidationError,
        NoSpeechDetectedError,
        UnsupportedSpeechLanguageError,
        VoiceCommandTooLongError,
        VoiceProcessingError,
        VoiceProviderUnavailableError,
    ) as exc:
        _raise_voice_error(exc)

    audio = result.audio
    return VoiceCommandResponse(
        transcription=_transcription_response(result.transcription),
        assistant=result.chat_response.assistant,
        response=result.chat_response.response,
        session_id=result.chat_response.session_id,
        tts_status=result.tts_status,
        tts_message=result.tts_message,
        tts_language=result.tts_language,
        audio_base64=(
            base64.b64encode(audio.content).decode("ascii")
            if audio is not None
            else None
        ),
        audio_content_type=audio.content_type if audio is not None else None,
    )


@router.get("/status")
async def voice_status(request: Request) -> dict[str, object]:
    return _voice_service(request).status()


@router.get("/wake/status")
async def wake_word_status(request: Request) -> dict[str, object]:
    return await asyncio.to_thread(request.app.state.wake_word_service.status)


@router.post("/wake/model", status_code=202)
async def download_wake_word_model(request: Request) -> dict[str, str]:
    try:
        await request.app.state.wake_word_service.install_model()
    except WakeWordUnavailableError as exc:
        raise HTTPException(
            status_code=HTTPStatus.SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    return {"status": "installed"}


@router.websocket("/wake/listen")
async def listen_for_wake_word(
    websocket: WebSocket,
    threshold: float = Query(default=0.5, ge=0.1, le=0.95),
) -> None:
    allowed_origins: set[str] = websocket.app.state.wake_word_allowed_origins
    if websocket.headers.get("origin") not in allowed_origins:
        await websocket.close(code=1008, reason="Untrusted application origin.")
        return

    service: WakeWordService = websocket.app.state.wake_word_service
    if not await service.acquire_listener():
        await websocket.close(code=1013, reason="Wake-word listener is already active.")
        return

    try:
        await websocket.accept()
        await websocket.send_json({"type": "listening"})
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                break
            pcm_frame = message.get("bytes")
            if pcm_frame is None or len(pcm_frame) != 2_560:
                await websocket.close(
                    code=1003,
                    reason="Expected one 80 ms, 16 kHz PCM frame.",
                )
                break
            try:
                score = await asyncio.to_thread(
                    service.predict,
                    pcm_frame,
                    threshold,
                )
            except WakeWordUnavailableError as exc:
                await websocket.send_json(
                    {"type": "error", "message": str(exc)}
                )
                await websocket.close(code=1011)
                break
            if score > 0:
                await websocket.send_json(
                    {"type": "wake_detected", "score": score}
                )
                break
    except WebSocketDisconnect:
        pass
    finally:
        service.release_listener()
