import base64
import io
from types import SimpleNamespace

import pytest
from PIL import Image

from backend.src.graph.tools.generate_image.generate_image import ImageGeneratorService
from backend.src.graph.tools.generate_image.schemas import GeneratedImage, ImageGenerationError


def _png(size=(64, 32), color=(200, 30, 30)):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


PNG = _png()
PNG_B64 = base64.b64encode(PNG).decode()


@pytest.fixture(autouse=True)
def max_past(monkeypatch):
    monkeypatch.setenv("MAX_PAST_IMAGES", "3")
    monkeypatch.setenv("PANORAMA_SIZE", "128x64")


def _gen(client, **kwargs):
    return ImageGeneratorService(client=client, model=kwargs.pop("model", "m"), **kwargs)


def _response(b64=PNG_B64):
    return SimpleNamespace(data=[SimpleNamespace(b64_json=b64)] if b64 else [])


class FakeOpenAI:
    """Records each images call and answers with the given response."""

    def __init__(self, response=None):
        self._response = response or _response()
        self.generate_calls = []
        self.edit_calls = []
        self.images = SimpleNamespace(generate=self._generate, edit=self._edit)

    def _generate(self, **kwargs):
        self.generate_calls.append(kwargs)
        return self._response

    def _edit(self, **kwargs):
        self.edit_calls.append(kwargs)
        return self._response


def test_no_past_images_uses_generate():
    client = FakeOpenAI()

    result = _gen(client).generate("a pavilion")

    assert result.mime_type == "image/png"
    with Image.open(io.BytesIO(result.data)) as image:
        assert (image.format, image.mode, image.size) == ("PNG", "RGB", (128, 64))
    call = client.generate_calls[0]
    assert call["model"] == "m" and call["size"] == "2048x1024"
    assert "equirectangular" in call["prompt"] and call["prompt"].endswith("a pavilion")
    assert client.edit_calls == []


def test_past_images_use_edit_with_prompt():
    client = FakeOpenAI()
    past = [GeneratedImage(b"old1", "image/png"), GeneratedImage(b"old2", "image/png")]

    _gen(client).generate("make it dusk", past)

    call = client.edit_calls[0]
    assert call["prompt"].endswith("make it dusk") and call["size"] == "2048x1024"
    assert [f.read() for f in call["image"]] == [b"old1", b"old2"]
    assert client.generate_calls == []


def test_more_than_three_past_images_is_rejected():
    past = [GeneratedImage(b"x", "image/png")] * 4
    with pytest.raises(ValueError):
        _gen(FakeOpenAI()).generate("p", past)


def test_response_without_image_raises():
    with pytest.raises(ImageGenerationError):
        _gen(FakeOpenAI(_response(b64=None))).generate("p")


def test_model_and_limit_come_from_env(monkeypatch):
    monkeypatch.setenv("OPENAI_IMAGE_MODEL", "custom-image")
    monkeypatch.setenv("MAX_PAST_IMAGES", "1")
    client = FakeOpenAI()
    generator = ImageGeneratorService(client=client)

    generator.generate("p")
    assert client.generate_calls[0]["model"] == "custom-image"
    with pytest.raises(ValueError):
        generator.generate("p", [GeneratedImage(b"x", "image/png")] * 2)


def test_client_is_built_lazily_from_env_key_and_cached(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-env")
    generator = ImageGeneratorService()
    assert generator.client.api_key == "sk-env"
    assert generator.client is generator.client


def test_shared_service_is_cached():
    from backend.src.graph.tools.generate_image import generate_image as module

    module.get_image_generator_service.cache_clear()
    assert module.get_image_generator_service() is module.get_image_generator_service()


def test_a_model_answer_that_is_not_2_to_1_is_rejected():
    client = FakeOpenAI(_response(base64.b64encode(_png((96, 64))).decode()))

    with pytest.raises(ImageGenerationError, match="not a 2:1"):
        _gen(client).generate("p")


def test_sizes_come_from_env(monkeypatch):
    monkeypatch.setenv("IMAGE_GENERATION_SIZE", "1024x512")
    monkeypatch.setenv("PANORAMA_SIZE", "4608x2304")
    generator = _gen(FakeOpenAI())

    assert (generator.generation_size, generator.panorama_size) == ("1024x512", (4608, 2304))
