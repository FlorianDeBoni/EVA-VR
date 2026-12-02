from collections.abc import Iterable, Iterator
from dataclasses import asdict
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage
from openai import APIError

from backend.api.schemas import (
    ChatRequest,
    ChatResponse,
    ConceptResponse,
    DetailedDesignResponse,
    InformationResponse,
    SpatialDesignResponse,
)
from backend.api.sse import sse
from backend.services.chatService import get_chat_service
from backend.services.errors import PromptNotFoundError
from backend.services.streams import prime
from backend.src.graph.steps import current_step

router = APIRouter(prefix="/chat", tags=["chat"])


def _response(session_id: UUID, state: dict[str, Any]) -> ChatResponse:
    return ChatResponse(
        session_id=session_id,
        step=current_step(state).value,
        reply=str(state["messages"][-1].text),
        information=InformationResponse(**asdict(state["information"])),
        concept=ConceptResponse(**asdict(state["concept_design"])),
        spatial_design=SpatialDesignResponse(**asdict(state["spatial_design"])),
        detailed_design=DetailedDesignResponse(**asdict(state["detailed_design"])),
    )


def _events(session_id: UUID, updates: Iterable[tuple[str, Any]]) -> Iterator[str]:
    """The server-sent events of a turn, from the `(kind, data)` pairs of `stream_chat`."""
    try:
        for kind, data in updates:
            if kind == "token":
                yield sse({"type": "token", "delta": data})
            else:
                done = _response(session_id, data).model_dump(mode="json")
                yield sse({"type": "done", **done})
    except (PromptNotFoundError, APIError) as exc:
        # The response is already on its way: the status can no longer change.
        yield sse({"type": "error", "detail": str(exc)})


@router.post(
    "",
    summary="Send the conversation to the workshop agent",
    response_model=ChatResponse,
    responses={200: {"content": {"text/event-stream": {}}, "description": "Events if `stream`"}},
)
def chat(body: ChatRequest) -> ChatResponse | StreamingResponse:
    """Run one turn of the conversation and return the assistant's reply.

    Creates the session if `session_id` is missing or unknown, loads what was already
    gathered from the database, and asks the agent. The server keeps no history: send
    the whole conversation again on every turn, with the `session_id` of the response.
    Send an empty `messages` list to let the assistant open the conversation (welcome message).

    With `stream: true` the answer is a `text/event-stream` instead: `{"type": "token",
    "delta": "..."}` events while the agent writes, then `{"type": "done", ...}` holding the
    same body as the non-streamed answer (its `reply` is the final one: use it over the tokens).
    Failures before the first event are HTTP errors; later ones end the stream with a
    `{"type": "error", "detail": "..."}` event.

    Sync on purpose: the LLM and database calls block, so FastAPI runs this in its
    threadpool instead of the event loop.
    """
    service = get_chat_service()
    messages: list[AnyMessage] = [
        HumanMessage(m.content) if m.role == "user" else AIMessage(m.content) for m in body.messages
    ]

    try:
        session_id = service.ensure_session(body.session_id)
        if body.stream:
            updates = prime(service.stream_chat(session_id, messages))
            return StreamingResponse(_events(session_id, updates), media_type="text/event-stream")
        state = service.chat(session_id, messages)
    except PromptNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except APIError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return _response(session_id, state)
