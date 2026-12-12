import io

from PIL import Image

from backend.src.graph.tools.generate_image.panorama import (
    parse_size,
    to_panorama,
    with_panorama_rules,
)
from backend.src.graph.tools.generate_image.schemas import GeneratedImage


def _gradient(width=128, height=64):
    """Dark on the left edge, bright on the right edge: a hard seam."""
    image = Image.new("RGB", (width, height))
    for x in range(width):
        value = int(255 * x / (width - 1))
        for y in range(height):
            image.putpixel((x, y), (value, value, value))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG")
    return GeneratedImage(buffer.getvalue(), "image/jpeg")


def test_parse_size():
    assert parse_size("4608x2304") == (4608, 2304)


def test_prompt_gets_the_marble_requirements():
    prompt = with_panorama_rules("a library")
    for needle in ("equirectangular", "2:1", "seam", "eye height", "middle line"):
        assert needle in prompt
    assert prompt.endswith("a library")


def test_output_is_an_rgb_png_of_the_requested_size():
    result = to_panorama(_gradient(), (256, 128))

    assert result.mime_type == "image/png"
    with Image.open(io.BytesIO(result.data)) as image:
        assert (image.format, image.mode, image.size) == ("PNG", "RGB", (256, 128))


def test_the_left_and_right_edges_meet_without_a_jump():
    raw = _gradient()
    result = to_panorama(raw, (128, 64))

    with Image.open(io.BytesIO(raw.data)) as before, Image.open(io.BytesIO(result.data)) as after:
        jump_before = abs(before.getpixel((127, 30))[0] - before.getpixel((0, 30))[0])
        jump_after = abs(after.getpixel((127, 30))[0] - after.getpixel((0, 30))[0])
    assert jump_before > 200
    assert jump_after <= 2
