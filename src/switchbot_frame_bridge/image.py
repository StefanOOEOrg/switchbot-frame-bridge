"""Prepare uploaded photos as oriented, fitted JPEG images for the frame."""

from __future__ import annotations

import warnings
from io import BytesIO

from PIL import Image, ImageColor, ImageOps
from pillow_heif import register_heif_opener

from .config import TARGET_SIZES
from .errors import InvalidImageError

MAX_PIXELS = 60_000_000

register_heif_opener()


def _open_image(data: bytes) -> Image.Image:
    """Decode an image, enforce its pixel limit, and apply EXIF orientation."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as source:
                if source.width * source.height > MAX_PIXELS:
                    raise InvalidImageError("Image exceeds MAX_PIXELS")
                return ImageOps.exif_transpose(source)
    except InvalidImageError:
        raise
    except (
        OSError,
        ValueError,
        SyntaxError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:
        raise InvalidImageError("Uploaded data is not a usable image") from exc


def _has_transparency(image: Image.Image) -> bool:
    """Return whether the image has an alpha channel or palette transparency."""
    return "A" in image.getbands() or (image.mode == "P" and "transparency" in image.info)


def _composite_on_background(image: Image.Image, background: tuple[int, int, int]) -> Image.Image:
    """Convert to RGB, compositing transparent pixels over the background."""
    if not _has_transparency(image):
        return image.convert("RGB")
    rgba = image.convert("RGBA")
    base = Image.new("RGBA", rgba.size, (*background, 255))
    return Image.alpha_composite(base, rgba).convert("RGB")


def _fit_on_background(
    image: Image.Image,
    target_size: tuple[int, int],
    background: tuple[int, int, int],
) -> Image.Image:
    """Resize without cropping and centre the image on a background canvas."""
    target_width, target_height = target_size
    scale = min(target_width / image.width, target_height / image.height)
    width = min(target_width, max(1, round(image.width * scale)))
    height = min(target_height, max(1, round(image.height * scale)))
    resized = image.resize((width, height), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", target_size, background)
    canvas.paste(resized, ((target_width - width) // 2, (target_height - height) // 2))
    return canvas


def prepare_image(data: bytes, orientation: str, bg_color: str, jpeg_quality: int = 85) -> bytes:
    """Return oriented, proportionally fitted RGB JPEG bytes.

    EXIF orientation is applied before fitting. The whole photo is visible,
    never cropped; bars and transparent pixels use ``bg_color``. The output
    size comes from ``TARGET_SIZES[orientation]``. Undecodable, non-image, or
    over-``MAX_PIXELS`` inputs raise ``InvalidImageError``.
    """
    image = _open_image(data)
    try:
        color = ImageColor.getrgb(bg_color)
        if len(color) != 3:
            raise ValueError("bg_color must be #RRGGBB")
        background = (color[0], color[1], color[2])
        rgb = _composite_on_background(image, background)
        fitted = _fit_on_background(rgb, TARGET_SIZES[orientation], background)
        output = BytesIO()
        fitted.save(
            output,
            format="JPEG",
            quality=jpeg_quality,
            optimize=True,
            progressive=True,
        )
        return output.getvalue()
    finally:
        image.close()
