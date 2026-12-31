from dataclasses import asdict
from functools import lru_cache
from uuid import UUID

from psycopg.types.json import Jsonb

from backend.infra.databaseClient import DatabaseClient
from backend.services.errors import SessionNotFoundError
from backend.src.graph.tools.notes.schemas import DeferredNote
from backend.src.settings.LogManager import LogManager


class NotesService:
    """Reads and writes the notes a session keeps for its later steps.

    service = get_notes_service()
    service.save_notes(session_id, notes)    # replaces the whole list
    service.get_notes(session_id)

    They are stored as JSON in `session.deferred_notes`. The DatabaseClient is created
    lazily from the env.
    """

    def __init__(self, client: DatabaseClient | None = None) -> None:
        self._client = client
        self.logger = LogManager.get_logger(__name__)

    @property
    def client(self) -> DatabaseClient:
        if self._client is None:
            self._client = DatabaseClient.from_env()
        return self._client

    def get_notes(self, session_id: UUID) -> list[DeferredNote]:
        """Return the notes of a session.

        Raises:
            SessionNotFoundError: If no session has this id.
        """
        with self.client.connection() as conn:
            row = conn.execute(
                "SELECT deferred_notes FROM session WHERE id = %s", (session_id,)
            ).fetchone()
        if row is None:
            raise SessionNotFoundError(f"session {session_id} not found")
        return [DeferredNote(**note) for note in row["deferred_notes"]]

    def save_notes(self, session_id: UUID, notes: list[DeferredNote]) -> None:
        """Replace the notes of a session.

        Raises:
            SessionNotFoundError: If no session has this id.
        """
        with self.client.connection() as conn:
            row = conn.execute(
                "UPDATE session SET deferred_notes = %s WHERE id = %s RETURNING id",
                (Jsonb([asdict(note) for note in notes]), session_id),
            ).fetchone()
        if row is None:
            raise SessionNotFoundError(f"session {session_id} not found")
        self.logger.info("Saved %d note(s) of session %s", len(notes), session_id)


@lru_cache(maxsize=1)
def get_notes_service() -> NotesService:
    """Shared default service instance."""
    return NotesService()
