import base64
import io
from functools import lru_cache

from openai import OpenAI

from backend.infra.AIClient import AIClient
from backend.infra.tracing import generation, usage_details
from backend.src.graph.tools.generate_image.panorama import (
    parse_size,
    to_panorama,
    with_panorama_rules,
)
from backend.src.graph.tools.generate_image.schemas import GeneratedImage, ImageGenerationError
from backend.src.settings.envManager import EnvKeyName, EnvManager
from backend.src.settings.LogManager import LogManager


class ImageGeneratorService:
    """Generates (or edits) images with OpenAI.

        generator = get_image_generator_service()
        image = generator.generate("a pavilion at dusk")

    Every image is a 360-degree equirectangular panorama (Marble builds 3D scenes from it):
    the prompt gets the panorama rules, the model draws a 2:1 image (IMAGE_GENERATION_SIZE),
    and the result is resized to PANORAMA_SIZE (4608x2304) as an RGB PNG with a seamless
    left/right edge.

    Model and past-image limit come from .env.backend (OPENAI_IMAGE_MODEL,
    MAX_PAST_IMAGES) unless passed explicitly. The OpenAI client is created
    lazily and cached.
    """

    def __init__(
        self,
        client: OpenAI | None = None,
        model: str | None = None,
        max_past_images: int | None = None,
    ) -> None:
        self._client = client
        self._model = model
        self._max_past_images = max_past_images
        self.logger = LogManager.get_logger(__name__)

    @property
    def client(self) -> OpenAI:
        if self._client is None:
            self._client = AIClient.from_env().get_client()
        return self._client

    @property
    def model(self) -> str:
        return self._model or EnvManager.get_env_variable(EnvKeyName.KEY_OPENAI_IMAGE_MODEL)

    @property
    def max_past_images(self) -> int:
        if self._max_past_images is not None:
            return self._max_past_images
        return int(EnvManager.get_env_variable(EnvKeyName.KEY_MAX_PAST_IMAGES))

    @property
    def generation_size(self) -> str:
        return EnvManager.get_env_variable(EnvKeyName.KEY_IMAGE_GENERATION_SIZE, "2048x1024")

    @property
    def panorama_size(self) -> tuple[int, int]:
        return parse_size(EnvManager.get_env_variable(EnvKeyName.KEY_PANORAMA_SIZE, "4608x2304"))

    def generate(
        self,
        prompt: str,
        past_images: list[GeneratedImage] | tuple[GeneratedImage, ...] = (),
    ) -> GeneratedImage:
        """Generate an image from a prompt, optionally iterating on past images.

        With past images the prompt edits them (images.edit); without, it creates a new
        image (images.generate). Pass the previous result back to keep iterating.
        """
        if len(past_images) > self.max_past_images:
            raise ValueError(f"at most {self.max_past_images} past images, got {len(past_images)}")

        prompt = with_panorama_rules(prompt)
        size = self.generation_size
        self.logger.info("Generating %s panorama (%d past images)", size, len(past_images))
        if past_images:
            files = []
            for i, img in enumerate(past_images):
                buffer = io.BytesIO(img.data)
                buffer.name = f"past_{i}.{img.mime_type.split('/')[-1]}"
                files.append(buffer)
            name = "image-edit"
        else:
            name = "image-generate"
        metadata = {"size": size, "past_images": len(past_images)}
        with generation(name, model=self.model, input=prompt, metadata=metadata) as span:
            if past_images:
                resp = self.client.images.edit(
                    model=self.model, image=files, prompt=prompt, size=size
                )
            else:
                resp = self.client.images.generate(model=self.model, prompt=prompt, size=size)
            span.update(usage_details=usage_details(getattr(resp, "usage", None)))

        if not resp.data or not resp.data[0].b64_json:
            raise ImageGenerationError("OpenAI returned no image for this prompt")
        raw = GeneratedImage(base64.b64decode(resp.data[0].b64_json), "image/png")
        return to_panorama(raw, self.panorama_size)


@lru_cache(maxsize=1)
def get_image_generator_service() -> ImageGeneratorService:
    """Shared default service instance."""
    return ImageGeneratorService()
