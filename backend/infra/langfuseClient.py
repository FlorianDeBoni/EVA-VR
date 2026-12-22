from langchain_core.messages import BaseMessage
from langfuse import Langfuse
from langfuse.langchain import CallbackHandler

from backend.src.settings.envManager import EnvKeyName, EnvManager


def _is_inline_image(block) -> bool:
    """Whether a message content block carries the bytes of an image (not just a link)."""
    if not isinstance(block, dict):
        return False
    if block.get("type") == "image_url":
        url = block.get("image_url")
        url = url.get("url") if isinstance(url, dict) else url
        return isinstance(url, str) and url.startswith("data:")
    return block.get("type") == "image" and ("base64" in block or "data" in block)


def without_inline_images(message: BaseMessage) -> BaseMessage:
    """A copy of `message` where each embedded image becomes a short text note.

    The message itself is never changed: it is still what the model receives.
    """
    if not isinstance(message.content, list) or not any(
        _is_inline_image(block) for block in message.content
    ):
        return message
    content = [
        {"type": "text", "text": "[image left out of the trace]"} if _is_inline_image(b) else b
        for b in message.content
    ]
    return message.model_copy(update={"content": content})


class TextOnlyCallbackHandler(CallbackHandler):
    """The Langfuse handler, minus the images the agents are shown on every turn.

    Those images are base64 of several hundred kilobytes each: sent to Langfuse they would
    weigh down every trace, and this Langfuse has no media storage, so the SDK's attempt to
    upload them fails. Only what is sent to Langfuse is cleaned.
    """

    def on_chat_model_start(self, serialized, messages, *args, **kwargs):
        cleaned = [[without_inline_images(m) for m in batch] for batch in messages]
        return super().on_chat_model_start(serialized, cleaned, *args, **kwargs)


class LangfuseClient:
    """Lazily creates and caches a Langfuse client."""

    def __init__(self, public_key: str, secret_key: str, host: str) -> None:
        self._public_key = public_key
        self._secret_key = secret_key
        self._host = host
        self._client: Langfuse | None = None

    @classmethod
    def from_env(cls) -> LangfuseClient:
        """Build from LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY, LANGFUSE_HOST (see .env.backend)."""
        return cls(
            public_key=EnvManager.get_env_variable(EnvKeyName.KEY_LANGFUSE_PUBLIC_KEY),
            secret_key=EnvManager.get_env_variable(EnvKeyName.KEY_LANGFUSE_SECRET_KEY),
            host=EnvManager.get_env_variable(EnvKeyName.KEY_LANGFUSE_HOST),
        )

    def get_client(self) -> Langfuse:
        """Return the (lazily created, cached) client."""
        if self._client is None:
            self._client = Langfuse(
                public_key=self._public_key,
                secret_key=self._secret_key,
                host=self._host,
            )
        return self._client

    def callback_handler(self) -> TextOnlyCallbackHandler:
        """A LangChain/LangGraph callback handler that sends one trace per run to Langfuse.

        A handler follows one run: build a new one for every run.
        """
        self.get_client()  # registers the client this handler will use
        return TextOnlyCallbackHandler(public_key=self._public_key)
