from dataclasses import dataclass, field
from functools import lru_cache

from backend.ingestion.store import IngestionStore
from backend.ingestion.tasks.chunk_documents import ChunkDocumentsTask
from backend.ingestion.tasks.embed_chunks import EmbedChunksTask
from backend.ingestion.tasks.list_documents import ListDocumentsTask
from backend.services.embeddingService import get_embedding_service
from backend.src.settings.LogManager import LogManager


@dataclass(frozen=True)
class IngestionReport:
    """What a run did."""

    documents_added: int
    chunks_created: int
    chunks_embedded: int
    # Documents that could not be chunked (unreadable, or without any text).
    failed_documents: list[str] = field(default_factory=list)


class IngestionOrchestrator:
    """Runs the three ingestion tasks, each one on all the documents before the next:

    1. `list_documents`: every PDF of the folder becomes a row of `doc.document`,
    2. `chunk_documents`: every document without chunks is cut into pages (`doc.chunk`),
    3. `embed_chunks`: every chunk without an embedding is vectorized (`doc.embedding`).

        report = get_ingestion_orchestrator().run()

    A run only does what is missing, so it can be repeated: new PDFs are picked up,
    and an interrupted run resumes. Pass the tasks to replace the default ones (handy in tests).
    """

    def __init__(
        self,
        list_documents: ListDocumentsTask | None = None,
        chunk_documents: ChunkDocumentsTask | None = None,
        embed_chunks: EmbedChunksTask | None = None,
    ) -> None:
        self.store = IngestionStore()
        store = self.store
        self.list_documents = list_documents or ListDocumentsTask(store)
        self.chunk_documents = chunk_documents or ChunkDocumentsTask(store)
        self.embed_chunks = embed_chunks or EmbedChunksTask(store, get_embedding_service())
        self.logger = LogManager.get_logger(__name__)

    def run(self) -> IngestionReport:
        self.logger.info("Ingestion: listing documents")
        added = self.list_documents.run()
        self.logger.info("Ingestion: chunking documents")
        chunks, failed = self.chunk_documents.run()
        self.logger.info("Ingestion: embedding chunks")
        embedded = self.embed_chunks.run()
        return IngestionReport(added, chunks, embedded, failed)


@lru_cache(maxsize=1)
def get_ingestion_orchestrator() -> IngestionOrchestrator:
    """Shared default orchestrator instance."""
    return IngestionOrchestrator()
