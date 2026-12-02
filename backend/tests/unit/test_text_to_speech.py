from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from openai import APIError

from backend.api.main import app
from backend.api.routes import speech
from backend.services import textToSpeechService as module
from backend.services.streams import prime
from backend.services.textToSpeechService import TextToSpeechError, TextToSpeechService


@pytest.fixture(autouse=True)
def tts_env(monkeypatch):
    monkeypatch.setenv("OPENAI_TTS_MODEL", "tts-model")
    monkeypatch.setenv("TTS_VOICE", "alloy")
    monkeypatch.setenv("TTS_FORMAT", "mp3")
    monkeypatch.setenv("TTS_MAX_CHARS", "20")


class FakeOpenAI:
    def __init__(self, audio=b"AUDIO"):
        self.calls = []
        self._audio = audio
        self.audio = SimpleNamespace(speech=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(content=self._audio)


def test_synthesize_sends_text_with_defaults_from_env():
    client = FakeOpenAI()
    audio, content_type = TextToSpeechService(client=client).synthesize("Hello")

    assert (audio, content_type) == (b"AUDIO", "audio/mpeg")
    assert client.calls == [
        {"model": "tts-model", "voice": "alloy", "input": "Hello", "response_format": "mp3"}
    ]


def test_options_override_defaults():
    client = FakeOpenAI()
    _, content_type = TextToSpeechService(client=client).synthesize(
        "Hi", voice="nova", audio_format="wav", instructions="calm"
    )

    assert content_type == "audio/wav"
    assert client.calls[0] == {
        "model": "tts-model",
        "voice": "nova",
        "input": "Hi",
        "response_format": "wav",
        "instructions": "calm",
    }


def test_invalid_input_is_rejected():
    service = TextToSpeechService(client=FakeOpenAI())
    with pytest.raises(TextToSpeechError):
        service.synthesize("   ")
    with pytest.raises(TextToSpeechError):
        service.synthesize("x" * 21)
    with pytest.raises(TextToSpeechError):
        service.synthesize("Hi", audio_format="ogg")


def test_client_is_built_lazily_from_env_key_and_cached(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-env")
    service = TextToSpeechService()
    assert service.client.api_key == "sk-env"
    assert service.client is service.client


def test_shared_service_is_cached():
    module.get_text_to_speech_service.cache_clear()
    assert module.get_text_to_speech_service() is module.get_text_to_speech_service()


class FakeService:
    def __init__(self, error=None):
        self.seen = None
        self._error = error

    def synthesize(self, text, voice=None, audio_format=None, instructions=None):
        self.seen = (text, voice, audio_format, instructions)
        if self._error:
            raise self._error
        return b"AUDIO", "audio/mpeg"


def _post(monkeypatch, service, **body):
    monkeypatch.setattr(speech, "get_text_to_speech_service", lambda: service)
    return TestClient(app).post("/speech/synthesize", json=body)


def test_endpoint_proxies_text_to_service(monkeypatch):
    service = FakeService()
    response = _post(monkeypatch, service, text="Hello", voice="nova", format="wav")

    assert response.status_code == 200
    assert response.content == b"AUDIO"
    assert response.headers["content-type"] == "audio/mpeg"
    assert service.seen == ("Hello", "nova", "wav", None)


def test_endpoint_maps_invalid_text_to_422(monkeypatch):
    response = _post(monkeypatch, FakeService(TextToSpeechError("too long")), text="Hello")
    assert response.status_code == 422


def test_endpoint_maps_upstream_error_to_502(monkeypatch):
    error = APIError("upstream down", request=SimpleNamespace(), body=None)
    assert _post(monkeypatch, FakeService(error), text="Hello").status_code == 502


def test_endpoint_requires_text():
    assert TestClient(app).post("/speech/synthesize", json={}).status_code == 422


class FakeStreamingOpenAI:
    """Mimics `audio.speech.with_streaming_response.create(...)` as a context manager."""

    def __init__(self, chunks=(b"AU", b"DIO"), error=None):
        self.calls = []
        self.closed = False
        self._chunks = chunks
        self._error = error
        self.audio = SimpleNamespace(
            speech=SimpleNamespace(with_streaming_response=SimpleNamespace(create=self._create))
        )

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self._error:
            raise self._error
        outer = self

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                outer.closed = True

            def iter_bytes(self, chunk_size):
                outer.chunk_size = chunk_size
                yield from outer._chunks

        return Response()


def test_stream_synthesize_yields_the_chunks_and_closes_the_response():
    client = FakeStreamingOpenAI()
    chunks, content_type = TextToSpeechService(client=client).stream_synthesize(
        "Hello", voice="nova", chunk_size=8
    )

    assert content_type == "audio/mpeg"
    assert list(chunks) == [b"AU", b"DIO"]
    assert client.closed
    assert client.chunk_size == 8
    assert client.calls == [
        {"model": "tts-model", "voice": "nova", "input": "Hello", "response_format": "mp3"}
    ]


def test_stream_synthesize_validates_before_streaming():
    client = FakeStreamingOpenAI()
    service = TextToSpeechService(client=client)

    with pytest.raises(TextToSpeechError):
        service.stream_synthesize("   ")
    with pytest.raises(TextToSpeechError):
        service.stream_synthesize("Hi", audio_format="ogg")
    assert client.calls == []


def test_stream_synthesize_raises_upstream_errors_before_the_first_chunk():
    error = APIError("upstream down", request=SimpleNamespace(), body=None)
    with pytest.raises(APIError):
        TextToSpeechService(client=FakeStreamingOpenAI(error=error)).stream_synthesize("Hi")


class FakeStreamingService(FakeService):
    def stream_synthesize(self, text, voice=None, audio_format=None, instructions=None):
        self.seen = (text, voice, audio_format, instructions)
        if self._error:
            raise self._error
        return iter([b"AU", b"DIO"]), "audio/mpeg"


def test_endpoint_streams_the_audio_when_asked(monkeypatch):
    service = FakeStreamingService()
    response = _post(monkeypatch, service, text="Hello", stream=True, instructions="calm")

    assert response.status_code == 200
    assert response.content == b"AUDIO"
    assert response.headers["content-type"] == "audio/mpeg"
    assert service.seen == ("Hello", None, None, "calm")


def test_endpoint_maps_streaming_errors_to_http_statuses(monkeypatch):
    invalid = _post(
        monkeypatch, FakeStreamingService(TextToSpeechError("x")), text="a", stream=True
    )
    error = APIError("upstream down", request=SimpleNamespace(), body=None)
    upstream = _post(monkeypatch, FakeStreamingService(error), text="a", stream=True)

    assert (invalid.status_code, upstream.status_code) == (422, 502)


def test_prime_runs_the_work_before_the_first_item_and_keeps_every_item():
    started = []

    def work():
        started.append(True)
        yield from [1, 2]

    items = prime(work())

    assert started == [True]
    assert list(items) == [1, 2]
    assert list(prime(iter(()))) == []
