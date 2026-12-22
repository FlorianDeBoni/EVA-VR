from types import SimpleNamespace
from uuid import uuid4

import pytest

from backend.infra import tracing
from backend.infra.tracing import usage_details
from backend.services.tracingService import TracingService


class FakeLangfuseClient:
    def __init__(self):
        self.handlers = 0
        self.flushed = False

    def callback_handler(self):
        self.handlers += 1
        return f"handler-{self.handlers}"

    def get_client(self):
        return SimpleNamespace(flush=lambda: setattr(self, "flushed", True))


@pytest.fixture
def keys(monkeypatch):
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk")
    monkeypatch.delenv("LANGFUSE_TRACING_ENABLED", raising=False)


def test_config_names_the_run_and_groups_the_turns_by_session(keys):
    session_id = uuid4()
    config = TracingService(FakeLangfuseClient()).config(session_id)

    assert config == {
        "callbacks": ["handler-1"],
        "run_name": "chat-turn",
        "metadata": {"langfuse_session_id": str(session_id), "langfuse_tags": ["eva-vr"]},
    }


def test_every_run_gets_its_own_handler(keys):
    service = TracingService(FakeLangfuseClient())

    assert service.config(uuid4())["callbacks"] != service.config(uuid4())["callbacks"]


@pytest.mark.parametrize("flag", ["false", "FALSE", "0", "off", "no"])
def test_tracing_can_be_switched_off(keys, monkeypatch, flag):
    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", flag)
    client = FakeLangfuseClient()
    service = TracingService(client)

    assert service.config(uuid4()) == {}
    service.flush()
    assert client.handlers == 0 and not client.flushed


def test_tracing_is_off_without_langfuse_keys(monkeypatch):
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk")

    assert TracingService(FakeLangfuseClient()).config(uuid4()) == {}


def test_flush_sends_the_waiting_traces(keys):
    client = FakeLangfuseClient()
    TracingService(client).flush()

    assert client.flushed


def test_service_builds_its_langfuse_client_lazily(monkeypatch):
    from backend.services import tracingService as module

    monkeypatch.setattr(module.LangfuseClient, "from_env", classmethod(lambda cls: "client"))

    assert TracingService().client == "client"


def test_usage_details_reads_chat_embedding_and_image_usage():
    assert usage_details(SimpleNamespace(prompt_tokens=7, completion_tokens=3)) == {
        "input": 7,
        "output": 3,
    }
    assert usage_details(SimpleNamespace(prompt_tokens=5, total_tokens=5)) == {"input": 5}
    assert usage_details(SimpleNamespace(input_tokens=100, output_tokens=4000)) == {
        "input": 100,
        "output": 4000,
    }


def test_usage_details_of_a_response_without_usage_is_empty():
    assert usage_details(None) == {}
    assert usage_details(SimpleNamespace()) == {}


def test_generation_opens_an_observation_and_closes_it(monkeypatch):
    events = []

    class Observation:
        def __enter__(self):
            events.append("enter")
            return self

        def __exit__(self, *exc):
            events.append("exit")

        def update(self, **kwargs):
            events.append(kwargs)

    class Client:
        def start_as_current_observation(self, **kwargs):
            events.append(kwargs)
            return Observation()

    monkeypatch.setattr(tracing, "get_client", lambda: Client())

    with tracing.generation("embedding", model="m", input="q", kind="embedding") as span:
        span.update(usage_details={"input": 3})

    assert events == [
        {"as_type": "embedding", "name": "embedding", "model": "m", "input": "q", "metadata": None},
        "enter",
        {"usage_details": {"input": 3}},
        "exit",
    ]
