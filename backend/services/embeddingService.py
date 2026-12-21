from functools import lru_cache

from openai import OpenAI

from backend.infra.AIClient import AIClient
from backend.services.errors import EmbeddingError
from backend.src.settings.envManager import EnvKeyName, EnvManager
from backend.src.settings.LogManager import LogManager

DEFAULT_MODEL = "text-embedding-3-large"
# Size of the vectors: must equal the `vector(3072)` column of doc.embedding (see init/007).
DIMENSIONS = 3072
# The models read 8191 tokens at most; a text is cut to this many characters (about 5000 tokens
# of English) so that one very dense page cannot fail a whole batch.
MAX_CHARS = 20000


class EmbeddingService:
    """Turns texts into vectors with OpenAI.

        vectors = get_embedding_service().embed(["a text", "another one"])

    One vector per text, in the same order. The model comes from OPENAI_EMBEDDING_MODEL
    (.env.backend) unless passed explicitly. The OpenAI client is created lazily and cached.
    """

    def __init__(self, client: OpenAI | None = None, model: str | None = None) -> None:
        self._client = client
        self._model = model
        self.logger = LogManager.get_logger(__name__)

    @property
    def client(self) -> OpenAI:
        if self._client is None:
            self._client = AIClient.from_env().get_client()
        return self._client

    @property
    def model(self) -> str:
        return self._model or EnvManager.get_env_variable(
            EnvKeyName.KEY_OPENAI_EMBEDDING_MODEL, DEFAULT_MODEL
        )

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed `texts`, one vector of DIMENSIONS floats each.

        Raises EmbeddingError when there is no text, or when one is blank.
        """
        if not texts:
            raise EmbeddingError("no text to embed")
        if any(not text or not text.strip() for text in texts):
            raise EmbeddingError("a text is empty")
        response = self.client.embeddings.create(
            model=self.model,
            input=[text[:MAX_CHARS] for text in texts],
            dimensions=DIMENSIONS,
        )
        # The API tags each vector with the index of its input: do not rely on the order.
        return [item.embedding for item in sorted(response.data, key=lambda item: item.index)]


@lru_cache(maxsize=1)
def get_embedding_service() -> EmbeddingService:
    """Shared default embedding service instance."""
    return EmbeddingService()
