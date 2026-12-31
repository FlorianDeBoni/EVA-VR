from collections.abc import Iterator
from functools import lru_cache
from typing import Any
from uuid import UUID

from langchain_core.messages import AIMessageChunk, AnyMessage
from langgraph.graph.state import CompiledStateGraph

from backend.services.conceptDesignService import ConceptDesignService, get_concept_design_service
from backend.services.databaseService import DatabaseService, get_database_service
from backend.services.detailedDesignService import (
    DetailedDesignService,
    get_detailed_design_service,
)
from backend.services.notesService import NotesService, get_notes_service
from backend.services.spatialDesignService import SpatialDesignService, get_spatial_design_service
from backend.services.tracingService import TracingService, get_tracing_service
from backend.src.graph.graph import get_main_graph
from backend.src.graph.state import GraphState
from backend.src.settings.LogManager import LogManager


class ChatService:
    """Runs the main graph for a conversation turn.

        service = get_chat_service()
        state = service.chat(session_id, messages)   # loads the session's information
        reply = state["messages"][-1].content

    `run` is the low-level entry point: it passes a complete `GraphState` to the main
    graph. `chat` builds that state from the session id and the conversation so far.
    The service keeps no history: the caller sends the messages back on every turn.
    """

    def __init__(
        self,
        graph: CompiledStateGraph | None = None,
        database_service: DatabaseService | None = None,
        concept_service: ConceptDesignService | None = None,
        spatial_service: SpatialDesignService | None = None,
        detailed_service: DetailedDesignService | None = None,
        tracing_service: TracingService | None = None,
        notes_service: NotesService | None = None,
    ) -> None:
        self._graph = graph
        self._database_service = database_service
        self._concept_service = concept_service
        self._spatial_service = spatial_service
        self._detailed_service = detailed_service
        self._tracing_service = tracing_service
        self._notes_service = notes_service
        self.logger = LogManager.get_logger(__name__)

    @property
    def graph(self) -> CompiledStateGraph:
        if self._graph is None:
            self._graph = get_main_graph().graph
        return self._graph

    @property
    def database_service(self) -> DatabaseService:
        if self._database_service is None:
            self._database_service = get_database_service()
        return self._database_service

    @property
    def concept_service(self) -> ConceptDesignService:
        if self._concept_service is None:
            self._concept_service = get_concept_design_service()
        return self._concept_service

    @property
    def spatial_service(self) -> SpatialDesignService:
        if self._spatial_service is None:
            self._spatial_service = get_spatial_design_service()
        return self._spatial_service

    @property
    def detailed_service(self) -> DetailedDesignService:
        if self._detailed_service is None:
            self._detailed_service = get_detailed_design_service()
        return self._detailed_service

    @property
    def notes_service(self) -> NotesService:
        if self._notes_service is None:
            self._notes_service = get_notes_service()
        return self._notes_service

    @property
    def tracing_service(self) -> TracingService:
        if self._tracing_service is None:
            self._tracing_service = get_tracing_service()
        return self._tracing_service

    def run(self, state: GraphState) -> GraphState:
        """Pass `state` to the main graph and return the resulting state."""
        return self.graph.invoke(state, config=self.tracing_service.config(state["session_id"]))

    def ensure_session(self, session_id: UUID | None) -> UUID:
        """Return `session_id` if that session exists, otherwise create it.

        With no id, a new session is created with a generated id. With an unknown id,
        the session is created under that same id.
        """
        if session_id is not None and self.database_service.session_exists(session_id):
            return session_id
        created = self.database_service.create_session(session_id)
        self.logger.info("Created session %s", created)
        return created

    def _initial_state(self, session_id: UUID, messages: list[AnyMessage]) -> GraphState:
        return {
            "messages": messages,
            "session_id": session_id,
            "information": self.database_service.get_information(session_id),
            "concept_design": self.concept_service.get_concept_design(session_id),
            "spatial_design": self.spatial_service.get_spatial_design(session_id),
            "detailed_design": self.detailed_service.get_detailed_design(session_id),
            "deferred_notes": self.notes_service.get_notes(session_id),
        }

    def chat(self, session_id: UUID, messages: list[AnyMessage]) -> GraphState:
        """Run one turn of the conversation of a session.

        Args:
            session_id: The session whose gathered information is read and updated.
            messages: The whole conversation so far, ending with the user's message.

        Returns:
            The final state: its last message is the assistant's reply and its
            `information`, `concept_design`, `spatial_design` and `detailed_design` are up to
            date with the database.

        Raises:
            SessionNotFoundError: If no session has this id.
        """
        self.logger.info("Chat turn for session %s (%d messages)", session_id, len(messages))
        return self.run(self._initial_state(session_id, messages))

    def stream_chat(
        self, session_id: UUID, messages: list[AnyMessage]
    ) -> Iterator[tuple[str, Any]]:
        """Like `chat`, but yield the reply token by token while the graph runs.

        Yields `("token", text)` for each piece of text the agent writes, then exactly one
        `("state", final_state)`, the same state `chat` returns. A step can write some text
        before calling a tool, so the tokens are only a live preview: the reply is the last
        message of the final state.
        """
        state = self._initial_state(session_id, messages)
        self.logger.info(
            "Streamed chat turn for session %s (%d messages)", session_id, len(messages)
        )
        final = state
        # subgraphs=True: the agents live in subgraphs, and only then are their tokens streamed.
        stream = self.graph.stream(
            state,
            config=self.tracing_service.config(session_id),
            stream_mode=["messages", "values"],
            subgraphs=True,
        )
        for namespace, mode, data in stream:
            if mode == "values":
                if not namespace:  # the state of the main graph, not of a subgraph
                    final = data
                continue
            chunk, metadata = data
            # Only the agents talk to the user: tools may call models for their own needs.
            is_agent = metadata.get("langgraph_node") == "agent"
            if is_agent and isinstance(chunk, AIMessageChunk) and chunk.text:
                yield "token", chunk.text
        yield "state", final


@lru_cache(maxsize=1)
def get_chat_service() -> ChatService:
    """Shared default service instance."""
    return ChatService()
