from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import StreamingResponse
from openai import APIError

from backend.api.schemas import SpeechRequest, TranscriptionResponse
from backend.api.sse import sse
from backend.services.errors import TextToSpeechError
from backend.services.speechToTextService import SpeechToTextError, get_speech_to_text_service
from backend.services.textToSpeechService import get_text_to_speech_service

router = APIRouter(prefix="/speech", tags=["speech"])


@router.post(
    "/transcribe",
    summary="Transcribe an audio file (OpenAI proxy)",
    response_model=TranscriptionResponse,
    responses={200: {"content": {"text/event-stream": {}}, "description": "Events if `stream`"}},
)
def transcribe(
    file: Annotated[UploadFile, File(description="Audio file (webm, mp3, wav, m4a, ogg, flac...)")],
    language: Annotated[str | None, Form(description="Optional ISO-639-1 code, e.g. 'fr'")] = None,
    prompt: Annotated[str | None, Form(description="Optional vocabulary/style hint")] = None,
    stream: Annotated[
        bool, Form(description="Send the transcript as server-sent events while it is produced")
    ] = False,
) -> TranscriptionResponse | StreamingResponse:
    """Forward the audio to OpenAI speech-to-text and return the transcript.

    With `stream: true` the answer is a `text/event-stream`: `transcript.text.delta` events
    with the words as they are recognized, then a `transcript.text.done` event with the whole
    text (same as OpenAI). It needs a gpt-4o-*-transcribe model in OPENAI_STT_MODEL; whisper-1
    cannot stream. Errors still come as an HTTP status: they are raised before the first event.

    Sync on purpose: the OpenAI call blocks, so FastAPI runs it in its threadpool.
    """
    service = get_speech_to_text_service()
    args = (file.file.read(), file.filename or "audio")
    options = {"content_type": file.content_type, "language": language, "prompt": prompt}
    try:
        if stream:
            events = service.stream_transcribe(*args, **options)
            return StreamingResponse((sse(e) for e in events), media_type="text/event-stream")
        text = service.transcribe(*args, **options)
    except SpeechToTextError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except APIError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return TranscriptionResponse(text=text)


@router.post(
    "/synthesize",
    summary="Turn text into speech (OpenAI proxy)",
    response_class=Response,
    responses={200: {"content": {"audio/*": {}}, "description": "The audio file"}},
)
def synthesize(body: SpeechRequest) -> Response:
    """Forward the text to OpenAI text-to-speech and return the audio bytes.

    With `stream: true` the audio is sent in chunks while OpenAI generates it, so playback can
    start before the end. Errors still come as an HTTP status: they are raised before the first
    byte is sent.
    """
    service = get_text_to_speech_service()
    options = {
        "voice": body.voice,
        "audio_format": body.format,
        "instructions": body.instructions,
    }
    try:
        if body.stream:
            chunks, content_type = service.stream_synthesize(body.text, **options)
            return StreamingResponse(chunks, media_type=content_type)
        audio, content_type = service.synthesize(body.text, **options)
    except TextToSpeechError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except APIError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return Response(content=audio, media_type=content_type)
