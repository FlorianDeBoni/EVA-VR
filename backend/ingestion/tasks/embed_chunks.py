from backend.ingestion.store import IngestionStore
from backend.services.embeddingService import EmbeddingService
from backend.src.settings.LogManager import LogManager

# Chunks sent to OpenAI in one request (a page is about 1000 tokens).
BATCH_SIZE = 32


class EmbedChunksTask:
    """Task 3: vectorize the text of every chunk that has no embedding by the current model.

    Each batch is stored before the next one is requested, so an interrupted run resumes
    where it stopped. Changing OPENAI_EMBEDDING_MODEL embeds everything again with the new one.
    """

    def __init__(
        self, store: IngestionStore, embeddings: EmbeddingService, batch_size: int = BATCH_SIZE
    ) -> None:
        self.store = store
        self.embeddings = embeddings
        self.batch_size = batch_size
        self.logger = LogManager.get_logger(__name__)

    def run(self) -> int:
        """Return how many chunks were embedded."""
        model = self.embeddings.model
        done = 0
        while chunks := self.store.chunks_to_embed(model, self.batch_size):
            vectors = self.embeddings.embed([chunk["content"] for chunk in chunks])
            by_chunk = {c["id"]: v for c, v in zip(chunks, vectors, strict=True)}
            self.store.add_embeddings(model, by_chunk)
            done += len(chunks)
            self.logger.info("Embedded %s chunk(s) with %s", done, model)
        return done
