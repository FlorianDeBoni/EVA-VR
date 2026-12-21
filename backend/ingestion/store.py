from uuid import UUID

from backend.infra.databaseClient import DatabaseClient


def _vector(values: list[float]) -> str:
    """The text form pgvector reads: '[0.1,0.2,...]' (cast with ::vector)."""
    return "[" + ",".join(map(str, values)) + "]"


class IngestionStore:
    """The SQL of the three ingestion tasks, on the `doc` schema.

    Every method is safe to repeat: what is already there is left untouched.
    """

    def __init__(self, client: DatabaseClient | None = None) -> None:
        self._client = client

    @property
    def client(self) -> DatabaseClient:
        if self._client is None:
            self._client = DatabaseClient.from_env()
        return self._client

    def close(self) -> None:
        """Close the database connections, if any was opened."""
        if self._client is not None:
            self._client.close()

    def add_documents(self, filepaths: list[str]) -> int:
        """Register the documents not known yet; return how many are new."""
        added = 0
        with self.client.connection() as conn:
            for filepath in filepaths:
                row = conn.execute(
                    "INSERT INTO doc.document (filepath) VALUES (%s)"
                    " ON CONFLICT (filepath) DO NOTHING RETURNING id",
                    (filepath,),
                ).fetchone()
                added += row is not None
        return added

    def documents_to_chunk(self) -> list[dict]:
        """The documents (`id`, `filepath`) that have no chunk yet."""
        with self.client.connection() as conn:
            return conn.execute(
                "SELECT doc_id AS id, filepath FROM doc.document_status"
                " WHERE chunks = 0 ORDER BY filepath"
            ).fetchall()

    def add_chunks(self, doc_id: UUID, pages: list[tuple[int, str]]) -> None:
        """Store one chunk per page (`numpage`, `content`), all or none."""
        with self.client.connection() as conn:
            for numpage, content in pages:
                conn.execute(
                    "INSERT INTO doc.chunk (doc_id, numpage, chunk_index, content)"
                    " VALUES (%s, %s, %s, %s) ON CONFLICT (doc_id, chunk_index) DO NOTHING",
                    (doc_id, numpage, numpage - 1, content),
                )

    def chunks_to_embed(self, model: str, limit: int) -> list[dict]:
        """Up to `limit` chunks (`id`, `content`) that have no embedding by `model` yet."""
        with self.client.connection() as conn:
            return conn.execute(
                "SELECT c.id, c.content FROM doc.chunk c"
                " WHERE NOT EXISTS ("
                "   SELECT 1 FROM doc.embedding e WHERE e.chunk_id = c.id AND e.model = %s)"
                " ORDER BY c.doc_id, c.chunk_index LIMIT %s",
                (model, limit),
            ).fetchall()

    def add_embeddings(self, model: str, vectors: dict[UUID, list[float]]) -> None:
        """Store the vector of each chunk (by chunk id), all or none."""
        with self.client.connection() as conn:
            for chunk_id, vector in vectors.items():
                conn.execute(
                    "INSERT INTO doc.embedding (chunk_id, model, vector)"
                    " VALUES (%s, %s, %s::vector) ON CONFLICT (chunk_id, model) DO NOTHING",
                    (chunk_id, model, _vector(vector)),
                )
