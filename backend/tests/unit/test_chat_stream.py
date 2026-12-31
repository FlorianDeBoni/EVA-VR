import json
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from openai import APIError

from backend.api.main import app
from backend.api.routes import chat as route
from backend.services.chatService import ChatService
from backend.services.errors import PromptNotFoundError
from backend.src.graph.graph import MainGraph
from backend.tests.unit.fakes import FakeNotesService
from backend.tests.unit.test_chat_route import DETAILED, INFO, SPATIAL, FakeChatService
from backend.tests.unit.test_main_graph import (
    NO_CONCEPT,
    FakeDatabase,
    FakeDetailedService,
    FakeSpatialService,
    _subgraph,
)


class StreamingLLM(BaseChatModel):
    """Plays its replies in order. When streamed, a text reply comes word by word."""

    replies: list

    @property
    def _llm_type(self) -> str:
        return "streaming-fake"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        return ChatResult(generations=[ChatGeneration(message=self.replies.pop(0))])

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        reply = self.replies.pop(0)
        if reply.tool_calls:
            yield ChatGenerationChunk(
                message=AIMessageChunk(content="", tool_calls=reply.tool_calls)
            )
            return
        for i, word in enumerate(reply.content.split(" ")):
            text = word if i == 0 else f" {word}"
            yield ChatGenerationChunk(message=AIMessageChunk(content=text))


class FakeConcepts:
    def get_concept_design(self, session_id):
        return NO_CONCEPT


def _service(*replies):
    session_id = uuid4()
    llm = StreamingLLM(replies=list(replies))
    graph = MainGraph(subgraphs={"gather_information": _subgraph(llm)}).graph
    service = ChatService(
        graph=graph,
        database_service=FakeDatabase(session_id),
        concept_service=FakeConcepts(),
        spatial_service=FakeSpatialService(),
        detailed_service=FakeDetailedService(),
        notes_service=FakeNotesService(),
    )
    return service, session_id


# ---- ChatService.stream_chat


def test_stream_chat_yields_the_reply_tokens_then_the_final_state():
    service, session_id = _service(AIMessage(content="Who will use the room?"))

    updates = list(service.stream_chat(session_id, [HumanMessage("hi")]))

    *tokens, (kind, state) = updates
    assert kind == "state"
    assert state["messages"][-1].content == "Who will use the room?"
    assert [k for k, _ in tokens] == ["token"] * len(tokens)
    assert len(tokens) > 1  # word by word, not in one piece
    assert "".join(text for _, text in tokens) == "Who will use the room?"


def test_stream_chat_ignores_tool_calls_and_streams_only_the_agent_text(monkeypatch):
    from backend.src.graph.tools.gather_information import tool as tools

    monkeypatch.setattr(tools, "get_database_service", lambda: FakeDatabase())
    call = AIMessage(
        content="",
        tool_calls=[{"name": "update_information", "args": {"goal": "g"}, "id": "c1"}],
    )
    service, session_id = _service(call, AIMessage(content="Thanks, noted."))

    updates = list(service.stream_chat(session_id, [HumanMessage("hi")]))

    text = "".join(data for kind, data in updates if kind == "token")
    assert text == "Thanks, noted."
    assert updates[-1][1]["information"].goal == "g"


def test_stream_chat_final_state_matches_chat():
    service, session_id = _service(AIMessage(content="Hello"), AIMessage(content="Hello"))

    streamed = list(service.stream_chat(session_id, [HumanMessage("hi")]))[-1][1]
    plain = service.chat(session_id, [HumanMessage("hi")])

    assert streamed["messages"][-1].content == plain["messages"][-1].content
    assert streamed["information"] == plain["information"]


# ---- POST /chat with stream


class FakeStreamingChatService(FakeChatService):
    def __init__(self, *args, updates=None, stream_error=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._updates = updates
        self._stream_error = stream_error

    def stream_chat(self, session_id, messages):
        if self.error:
            raise self.error
        yield "token", "Who "
        yield "token", "will"
        if self._stream_error:
            raise self._stream_error
        yield (
            "state",
            {
                "messages": [*messages, AIMessage(content="Who will use the room?")],
                "session_id": session_id,
                "information": INFO,
                "concept_design": self.concept,
                "spatial_design": SPATIAL,
                "detailed_design": DETAILED,
            },
        )


def _events(response):
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    lines = [line for line in response.text.split("\n\n") if line]
    return [json.loads(line.removeprefix("data: ")) for line in lines]


def _post(monkeypatch, service, **body):
    monkeypatch.setattr(route, "get_chat_service", lambda: service)
    return TestClient(app).post("/chat", json={"messages": [], **body})


def test_endpoint_streams_tokens_then_the_whole_response(monkeypatch):
    service = FakeStreamingChatService()
    response = _post(monkeypatch, service, stream=True)

    *tokens, done = _events(response)

    assert tokens == [
        {"type": "token", "delta": "Who "},
        {"type": "token", "delta": "will"},
    ]
    plain = _post(monkeypatch, service).json()
    assert done == {"type": "done", **plain}
    assert done["session_id"] == str(service.session_id)
    assert done["reply"] == "Who will use the room?"


def test_endpoint_does_not_stream_by_default(monkeypatch):
    response = _post(monkeypatch, FakeStreamingChatService())
    assert response.headers["content-type"] == "application/json"


def test_errors_before_the_first_event_keep_their_http_status(monkeypatch):
    missing = _post(
        monkeypatch, FakeStreamingChatService(error=PromptNotFoundError("p")), stream=True
    )
    error = APIError("upstream down", request=SimpleNamespace(), body=None)
    upstream = _post(monkeypatch, FakeStreamingChatService(error=error), stream=True)

    assert (missing.status_code, upstream.status_code) == (503, 502)


def test_an_error_after_the_stream_started_ends_it_with_an_error_event(monkeypatch):
    error = APIError("upstream down", request=SimpleNamespace(), body=None)
    service = FakeStreamingChatService(stream_error=error)

    events = _events(_post(monkeypatch, service, stream=True))

    assert [e["type"] for e in events] == ["token", "token", "error"]
    assert events[-1]["detail"] == "upstream down"


def test_the_last_message_must_still_come_from_the_user_when_streaming(monkeypatch):
    response = _post(
        monkeypatch,
        FakeStreamingChatService(),
        stream=True,
        messages=[{"role": "assistant", "content": "hi"}],
    )
    assert response.status_code == 422
