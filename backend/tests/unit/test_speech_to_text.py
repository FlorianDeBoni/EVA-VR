from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from openai import APIError

from backend.api.main import app
from backend.api.routes import speech
from backend.services import speechToTextService as module
from backend.services.speechToTextService import SpeechToTextError, SpeechToTextService


@pytest.fixture(autouse=True)
def stt_env(monkeypatch):
    monkeypatch.setenv("OPENAI_STT_MODEL", "stt-model")
    monkeypatch.setenv("STT_MAX_AUDIO_BYTES", "100")
    monkeypatch.setenv("STT_LANGUAGE", "en")


class FakeOpenAI:
    def __init__(self, text="bonjour"):
        self.calls = []
        self._text = text
        self.audio = SimpleNamespace(transcriptions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(text=self._text)


def test_transcribe_sends_file_model_and_options():
    client = FakeOpenAI()
    text = SpeechToTextService(client=client).transcribe(
        b"abc", "voice.webm", "audio/webm", language="fr", prompt="EVA"
    )

    assert text == "bonjour"
    assert client.calls == [
        {
            "model": "stt-model",
            "file": ("voice.webm", b"abc", "audio/webm"),
            "language": "fr",
            "prompt": "EVA",
        }
    ]


def test_language_defaults_to_the_configured_one_and_other_options_are_omitted():
    client = FakeOpenAI()
    SpeechToTextService(client=client).transcribe(b"abc", "v.wav")
    assert client.calls == [{"model": "stt-model", "file": ("v.wav", b"abc"), "language": "en"}]


def test_language_comes_from_env_and_can_be_overridden(monkeypatch):
    monkeypatch.setenv("STT_LANGUAGE", "de")
    client = FakeOpenAI()
    service = SpeechToTextService(client=client)

    service.transcribe(b"abc", "v.wav")
    service.transcribe(b"abc", "v.wav", language="fr")

    assert [c["language"] for c in client.calls] == ["de", "fr"]


def test_empty_and_oversized_audio_are_rejected():
    service = SpeechToTextService(client=FakeOpenAI())
    with pytest.raises(SpeechToTextError):
        service.transcribe(b"", "v.wav")
    with pytest.raises(SpeechToTextError):
        service.transcribe(b"x" * 101, "v.wav")


def test_client_is_built_lazily_from_env_key_and_cached(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-env")
    service = SpeechToTextService()
    assert service.client.api_key == "sk-env"
    assert service.client is service.client


def test_shared_service_is_cached():
    module.get_speech_to_text_service.cache_clear()
    assert module.get_speech_to_text_service() is module.get_speech_to_text_service()


class FakeService:
    def __init__(self, error=None):
        self.seen = None
        self._error = error

    def transcribe(self, audio, filename, content_type=None, language=None, prompt=None):
        self.seen = (audio, filename, content_type, language, prompt)
        if self._error:
            raise self._error
        return "salut"


def _post(monkeypatch, service, **data):
    monkeypatch.setattr(speech, "get_speech_to_text_service", lambda: service)
    return TestClient(app).post(
        "/speech/transcribe",
        files={"file": ("voice.webm", b"abc", "audio/webm")},
        data=data,
    )


def test_endpoint_proxies_upload_to_service(monkeypatch):
    service = FakeService()
    response = _post(monkeypatch, service, language="fr")

    assert response.status_code == 200
    assert response.json() == {"text": "salut"}
    assert service.seen == (b"abc", "voice.webm", "audio/webm", "fr", None)


def test_endpoint_maps_invalid_audio_to_422(monkeypatch):
    response = _post(monkeypatch, FakeService(SpeechToTextError("audio is empty")))
    assert response.status_code == 422


def test_endpoint_maps_upstream_error_to_502(monkeypatch):
    error = APIError("upstream down", request=SimpleNamespace(), body=None)
    response = _post(monkeypatch, FakeService(error))
    assert response.status_code == 502


def test_endpoint_requires_a_file():
    assert TestClient(app).post("/speech/transcribe").status_code == 422


class FakeStreamingOpenAI(FakeOpenAI):
    """Returns the events of a streamed transcription when `stream=True`."""

    def __init__(self, events=None, error=None):
        super().__init__()
        self._events = events or [
            SimpleNamespace(type="transcript.text.delta", delta="bon"),
            SimpleNamespace(type="transcript.text.delta", delta="jour"),
            SimpleNamespace(type="transcript.text.done", text="bonjour"),
        ]
        self._error = error

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self._error:
            raise self._error
        return iter(self._events)


def test_stream_transcribe_yields_delta_then_done_events():
    client = FakeStreamingOpenAI()
    events = SpeechToTextService(client=client).stream_transcribe(b"abc", "v.wav", language="fr")

    assert list(events) == [
        {"type": "transcript.text.delta", "delta": "bon"},
        {"type": "transcript.text.delta", "delta": "jour"},
        {"type": "transcript.text.done", "text": "bonjour"},
    ]
    assert client.calls == [
        {"model": "stt-model", "file": ("v.wav", b"abc"), "language": "fr", "stream": True}
    ]


def test_stream_transcribe_validates_before_streaming():
    client = FakeStreamingOpenAI()
    service = SpeechToTextService(client=client)

    with pytest.raises(SpeechToTextError):
        service.stream_transcribe(b"", "v.wav")
    with pytest.raises(SpeechToTextError):
        service.stream_transcribe(b"x" * 101, "v.wav")
    assert client.calls == []


def test_stream_transcribe_raises_upstream_errors_before_the_first_event():
    error = APIError("whisper-1 cannot stream", request=SimpleNamespace(), body=None)
    with pytest.raises(APIError):
        SpeechToTextService(client=FakeStreamingOpenAI(error=error)).stream_transcribe(
            b"a", "v.wav"
        )


class FakeStreamingService(FakeService):
    def stream_transcribe(self, audio, filename, content_type=None, language=None, prompt=None):
        self.seen = (audio, filename, content_type, language, prompt)
        if self._error:
            raise self._error
        return iter(
            [
                {"type": "transcript.text.delta", "delta": "sal"},
                {"type": "transcript.text.done", "text": "salut é"},
            ]
        )


def test_endpoint_streams_server_sent_events_when_asked(monkeypatch):
    service = FakeStreamingService()
    response = _post(monkeypatch, service, language="fr", stream="true")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.text == (
        'data: {"type": "transcript.text.delta", "delta": "sal"}\n\n'
        'data: {"type": "transcript.text.done", "text": "salut é"}\n\n'
    )
    assert service.seen == (b"abc", "voice.webm", "audio/webm", "fr", None)


def test_endpoint_does_not_stream_by_default(monkeypatch):
    response = _post(monkeypatch, FakeService())
    assert response.json() == {"text": "salut"}


def test_endpoint_maps_streaming_errors_to_http_statuses(monkeypatch):
    error = APIError("upstream down", request=SimpleNamespace(), body=None)

    invalid = _post(monkeypatch, FakeStreamingService(SpeechToTextError("empty")), stream="true")
    upstream = _post(monkeypatch, FakeStreamingService(error), stream="true")

    assert (invalid.status_code, upstream.status_code) == (422, 502)
