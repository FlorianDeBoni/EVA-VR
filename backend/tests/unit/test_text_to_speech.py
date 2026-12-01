from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from openai import APIError

from backend.api.main import app
from backend.api.routes import speech
from backend.services import textToSpeechService as module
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
