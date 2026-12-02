from collections.abc import Iterator
from functools import lru_cache

from openai import OpenAI

from backend.infra.AIClient import AIClient
from backend.services.errors import TextToSpeechError
from backend.services.streams import prime
from backend.src.settings.envManager import EnvKeyName, EnvManager
from backend.src.settings.LogManager import LogManager

# Audio formats OpenAI can produce, with the MIME type to serve them under.
AUDIO_CONTENT_TYPES = {
    "mp3": "audio/mpeg",
    "opus": "audio/ogg",
    "aac": "audio/aac",
    "flac": "audio/flac",
    "wav": "audio/wav",
    "pcm": "audio/pcm",
}


class TextToSpeechService:
    """Turns text into speech with OpenAI.

        audio, content_type = get_text_to_speech_service().synthesize("Hello")

    Model, voice, format and size limit come from .env.backend (OPENAI_TTS_MODEL, TTS_VOICE,
    TTS_FORMAT, TTS_MAX_CHARS) unless passed explicitly. The OpenAI client is created lazily
    and cached.
    """

    def __init__(
        self,
        client: OpenAI | None = None,
        model: str | None = None,
        voice: str | None = None,
        audio_format: str | None = None,
        max_chars: int | None = None,
    ) -> None:
        self._client = client
        self._model = model
        self._voice = voice
        self._format = audio_format
        self._max_chars = max_chars
        self.logger = LogManager.get_logger(__name__)

    @property
    def client(self) -> OpenAI:
        if self._client is None:
            self._client = AIClient.from_env().get_client()
        return self._client

    @property
    def model(self) -> str:
        return self._model or EnvManager.get_env_variable(EnvKeyName.KEY_OPENAI_TTS_MODEL)

    @property
    def voice(self) -> str:
        return self._voice or EnvManager.get_env_variable(EnvKeyName.KEY_TTS_VOICE)

    @property
    def audio_format(self) -> str:
        return self._format or EnvManager.get_env_variable(EnvKeyName.KEY_TTS_FORMAT)

    @property
    def max_chars(self) -> int:
        if self._max_chars is not None:
            return self._max_chars
        return int(EnvManager.get_env_variable(EnvKeyName.KEY_TTS_MAX_CHARS))

    def _request(
        self, text: str, voice: str | None, audio_format: str | None, instructions: str | None
    ) -> tuple[dict, str]:
        """Validate the input; return the OpenAI arguments and the MIME type of the audio."""
        if not text or not text.strip():
            raise TextToSpeechError("text is empty")
        if len(text) > self.max_chars:
            raise TextToSpeechError(f"text exceeds {self.max_chars} characters")
        fmt = audio_format or self.audio_format
        if fmt not in AUDIO_CONTENT_TYPES:
            raise TextToSpeechError(f"unsupported format '{fmt}'")

        self.logger.info("Synthesizing %d characters (%s)", len(text), fmt)
        options = {"instructions": instructions} if instructions else {}
        kwargs = {
            "model": self.model,
            "voice": voice or self.voice,
            "input": text,
            "response_format": fmt,
            **options,
        }
        return kwargs, AUDIO_CONTENT_TYPES[fmt]

    def synthesize(
        self,
        text: str,
        voice: str | None = None,
        audio_format: str | None = None,
        instructions: str | None = None,
    ) -> tuple[bytes, str]:
        """Return the audio of `text` and its MIME type.

        Args:
            text: Text to read aloud.
            voice: OpenAI voice; defaults to TTS_VOICE.
            audio_format: mp3, opus, aac, flac, wav or pcm; defaults to TTS_FORMAT.
            instructions: Optional tone/style hint (gpt-4o-mini-tts only).

        Raises:
            TextToSpeechError: If the text is blank or too long, or the format is unsupported.
        """
        kwargs, content_type = self._request(text, voice, audio_format, instructions)
        return self.client.audio.speech.create(**kwargs).content, content_type

    def stream_synthesize(
        self,
        text: str,
        voice: str | None = None,
        audio_format: str | None = None,
        instructions: str | None = None,
        chunk_size: int = 4096,
    ) -> tuple[Iterator[bytes], str]:
        """Like `synthesize`, but return the audio as chunks, as OpenAI produces them.

        The first chunk is already received when this returns, so input and upstream errors
        are raised here and not in the middle of the stream. Same arguments and errors as
        `synthesize`.
        """
        kwargs, content_type = self._request(text, voice, audio_format, instructions)

        def chunks() -> Iterator[bytes]:
            with self.client.audio.speech.with_streaming_response.create(**kwargs) as response:
                yield from response.iter_bytes(chunk_size)

        return prime(chunks()), content_type


@lru_cache(maxsize=1)
def get_text_to_speech_service() -> TextToSpeechService:
    """Shared default service instance."""
    return TextToSpeechService()
