from dataclasses import dataclass
from functools import lru_cache

from backend.infra.databaseClient import DatabaseClient
from backend.services.embeddingService import (
    EmbeddingService,
    get_embedding_service,
    vector_literal,
)
from backend.src.settings.LogManager import LogManager


@dataclass(frozen=True)
class Passage:
    """One page of a document of the corpus, found by a search."""

    filepath: str
    numpage: int
    content: str
    # Cosine similarity with the question: 1 = same meaning. Useful to compare, not absolute.
    score: float


class RagService:
    """Searches the research corpus (schema `doc`) by meaning.

        passages = get_rag_service().search("effect of daylight on creativity", top_k=5)

    The question is embedded with the current embedding model, then compared with the pages
    embedded by that same model (`doc.embedded_chunk`). The search is exact, without an index:
    the corpus is small and the vectors have more dimensions than pgvector can index.
    """

    def __init__(
        self,
        client: DatabaseClient | None = None,
        embeddings: EmbeddingService | None = None,
    ) -> None:
        self._client = client
        self._embeddings = embeddings
        self.logger = LogManager.get_logger(__name__)

    @property
    def client(self) -> DatabaseClient:
        if self._client is None:
            self._client = DatabaseClient.from_env()
        return self._client

    @property
    def embeddings(self) -> EmbeddingService:
        if self._embeddings is None:
            self._embeddings = get_embedding_service()
        return self._embeddings

    def search(self, query: str, top_k: int = 5) -> list[Passage]:
        """The `top_k` pages closest in meaning to `query`, the best first.

        Raises EmbeddingError when `query` is blank.
        """
        vector = vector_literal(self.embeddings.embed([query])[0])
        with self.client.connection() as conn:
            rows = conn.execute(
                "SELECT filepath, numpage, content, 1 - (vector <=> %s::vector) AS score"
                " FROM doc.embedded_chunk WHERE model = %s"
                " ORDER BY vector <=> %s::vector LIMIT %s",
                (vector, self.embeddings.model, vector, top_k),
            ).fetchall()
        return [Passage(r["filepath"], r["numpage"], r["content"], float(r["score"])) for r in rows]


@lru_cache(maxsize=1)
def get_rag_service() -> RagService:
    """Shared default RAG service instance."""
    return RagService()
