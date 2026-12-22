from functools import lru_cache
from uuid import UUID

from backend.infra.langfuseClient import LangfuseClient
from backend.src.settings.envManager import EnvKeyName, EnvManager


class TracingService:
    """The LangGraph config that sends the traces of a conversation turn to Langfuse.

        graph.invoke(state, config=get_tracing_service().config(session_id))

    One trace per turn, grouped by session in Langfuse (Sessions tab), with the agents' model
    calls, their tokens and their cost, and the tools below them. Tracing is off, and `config`
    is empty, when LANGFUSE_TRACING_ENABLED is false or the Langfuse keys are not set.
    """

    RUN_NAME = "chat-turn"

    def __init__(self, client: LangfuseClient | None = None) -> None:
        self._client = client

    @property
    def client(self) -> LangfuseClient:
        if self._client is None:
            self._client = LangfuseClient.from_env()
        return self._client

    @property
    def enabled(self) -> bool:
        flag = EnvManager.get_env_variable(EnvKeyName.KEY_LANGFUSE_TRACING_ENABLED, "true")
        has_keys = all(
            EnvManager.get_env_variable(key, "").strip()
            for key in (EnvKeyName.KEY_LANGFUSE_PUBLIC_KEY, EnvKeyName.KEY_LANGFUSE_SECRET_KEY)
        )
        return has_keys and flag.strip().lower() not in {"false", "0", "no", "off"}

    def config(self, session_id: UUID) -> dict:
        """The `config` for one run of the graph (a new handler each time), or {} when off."""
        if not self.enabled:
            return {}
        return {
            "callbacks": [self.client.callback_handler()],
            "run_name": self.RUN_NAME,
            "metadata": {"langfuse_session_id": str(session_id), "langfuse_tags": ["eva-vr"]},
        }

    def flush(self) -> None:
        """Send what is still waiting to Langfuse (at shutdown, so no trace is lost)."""
        if self.enabled:
            self.client.get_client().flush()


@lru_cache(maxsize=1)
def get_tracing_service() -> TracingService:
    """Shared default tracing service instance."""
    return TracingService()
