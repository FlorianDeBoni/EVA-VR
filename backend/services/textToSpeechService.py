from functools import lru_cache

from openai import OpenAI

from backend.infra.AIClient import AIClient
from backend.services.errors import TextToSpeechError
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
        if not text or not text.strip():
            raise TextToSpeechError("text is empty")
        if len(text) > self.max_chars:
            raise TextToSpeechError(f"text exceeds {self.max_chars} characters")
        fmt = audio_format or self.audio_format
        if fmt not in AUDIO_CONTENT_TYPES:
            raise TextToSpeechError(f"unsupported format '{fmt}'")

        self.logger.info("Synthesizing %d characters (%s)", len(text), fmt)
        options = {"instructions": instructions} if instructions else {}
        resp = self.client.audio.speech.create(
            model=self.model,
            voice=voice or self.voice,
            input=text,
            response_format=fmt,
            **options,
        )
        return resp.content, AUDIO_CONTENT_TYPES[fmt]


@lru_cache(maxsize=1)
def get_text_to_speech_service() -> TextToSpeechService:
    """Shared default service instance."""
    return TextToSpeechService()
