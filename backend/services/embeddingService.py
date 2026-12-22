from functools import lru_cache

from openai import OpenAI

from backend.infra.AIClient import AIClient
from backend.infra.tracing import generation, usage_details
from backend.services.errors import EmbeddingError
from backend.src.settings.envManager import EnvKeyName, EnvManager
from backend.src.settings.LogManager import LogManager

DEFAULT_MODEL = "text-embedding-3-large"
# Size of the vectors: must equal the `vector(3072)` column of doc.embedding (see init/007).
DIMENSIONS = 3072
# The models read 8191 tokens at most; a text is cut to this many characters (about 5000 tokens
# of English) so that one very dense page cannot fail a whole batch.
MAX_CHARS = 20000
# The models whose vector is shorter than DIMENSIONS (the others can be reduced to any size).
MAX_DIMENSIONS = {"text-embedding-3-small": 1536, "text-embedding-ada-002": 1536}


def vector_literal(values: list[float]) -> str:
    """The text form pgvector reads: '[0.1,0.2,...]' (cast it with ::vector in SQL)."""
    return "[" + ",".join(map(str, values)) + "]"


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

        Raises EmbeddingError when there is no text, when one is blank, or when the model
        cannot give DIMENSIONS floats.
        """
        limit = MAX_DIMENSIONS.get(self.model, DIMENSIONS)
        if limit < DIMENSIONS:
            raise EmbeddingError(
                f"{self.model} gives at most {limit} dimensions but doc.embedding needs "
                f"{DIMENSIONS}: set OPENAI_EMBEDDING_MODEL to text-embedding-3-large"
            )
        if not texts:
            raise EmbeddingError("no text to embed")
        if any(not text or not text.strip() for text in texts):
            raise EmbeddingError("a text is empty")
        # Only the question is kept as input: a batch is whole pages of text, not worth storing.
        shown = texts[0] if len(texts) == 1 else f"{len(texts)} texts"
        with generation("embedding", model=self.model, input=shown, kind="embedding") as span:
            response = self.client.embeddings.create(
                model=self.model,
                input=[text[:MAX_CHARS] for text in texts],
                dimensions=DIMENSIONS,
            )
            span.update(usage_details=usage_details(getattr(response, "usage", None)))
        # The API tags each vector with the index of its input: do not rely on the order.
        return [item.embedding for item in sorted(response.data, key=lambda item: item.index)]


@lru_cache(maxsize=1)
def get_embedding_service() -> EmbeddingService:
    """Shared default embedding service instance."""
    return EmbeddingService()
