import io

import numpy as np
from PIL import Image, UnidentifiedImageError

from backend.src.graph.tools.generate_image.schemas import GeneratedImage, ImageGenerationError

# Added to every image prompt: the pictures are panoramas that Marble turns into 3D scenes.
PANORAMA_RULES = (
    "Render this as a full 360-degree equirectangular panorama, 2:1 aspect ratio, covering the "
    "whole sphere: the floor at the bottom edge, the ceiling at the top edge, and a left and a "
    "right edge that continue into each other with no visible seam (the same content crosses "
    "the border). The camera stands in the middle of the room at standing eye height (about "
    "1.6 m), and the horizon is exactly on the middle line of the image. Straight vertical "
    "lines stay vertical, the horizontal field of view is 360 degrees, and the poles show the "
    "ceiling and the floor stretched as a real equirectangular projection does. No frame, "
    "border, text, watermark or split view.\n\nScene: "
)

ASPECT_TOLERANCE = 0.02


def parse_size(size: str) -> tuple[int, int]:
    """'4608x2304' -> (4608, 2304)."""
    width, height = size.lower().split("x")
    return int(width), int(height)


def with_panorama_rules(prompt: str) -> str:
    """Prefix a scene description with the panorama requirements."""
    return PANORAMA_RULES + prompt


def _blend_seam(pixels: np.ndarray, band: int) -> np.ndarray:
    """Remove the colour jump where the right edge meets the left edge.

    Each row's difference across the border is split between both sides and faded out over
    `band` columns. It fixes the colour/brightness step, not content that does not match.
    """
    out = pixels.astype(np.float32)
    delta = (out[:, -1] - out[:, 0]) / 2  # (height, 3)
    fade = np.linspace(1.0, 0.0, band, endpoint=False, dtype=np.float32)[None, :, None]
    out[:, :band] += delta[:, None, :] * fade
    out[:, -band:] -= delta[:, None, :] * fade[:, ::-1]
    return np.clip(out, 0, 255).astype(np.uint8)


def to_panorama(image: GeneratedImage, size: tuple[int, int]) -> GeneratedImage:
    """Return the image as an RGB PNG of exactly `size` (2:1), with a seamless left/right edge.

    Raises ImageGenerationError when the generated image is not 2:1: stretching or cropping it
    would break the projection.
    """
    try:
        with Image.open(io.BytesIO(image.data)) as source:
            rgb = source.convert("RGB")
    except (UnidentifiedImageError, OSError) as exc:
        raise ImageGenerationError("OpenAI returned an unreadable image") from exc

    width, height = rgb.size
    if abs(width / height - 2) > ASPECT_TOLERANCE * 2:
        raise ImageGenerationError(
            f"the model returned a {width}x{height} image, not a 2:1 panorama; "
            "set IMAGE_GENERATION_SIZE to a 2:1 size the image model supports"
        )

    if rgb.size != size:
        rgb = rgb.resize(size, Image.Resampling.LANCZOS)
    pixels = _blend_seam(np.asarray(rgb), band=max(1, size[0] // 64))

    out = io.BytesIO()
    Image.fromarray(pixels, "RGB").save(out, format="PNG")
    return GeneratedImage(out.getvalue(), "image/png")
