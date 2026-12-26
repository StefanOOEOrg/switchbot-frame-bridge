from __future__ import annotations

from io import BytesIO

import pytest
from PIL import Image
from pillow_heif import register_heif_opener

from switchbot_frame_bridge import config
from switchbot_frame_bridge import image as image_module
from switchbot_frame_bridge.errors import InvalidImageError
from switchbot_frame_bridge.image import prepare_image

BG = "#FFFFFF"
BG_RGB = (255, 255, 255)
BLACK = (0, 0, 0)


def _encode(image: Image.Image, image_format: str = "PNG", **options: object) -> bytes:
    buffer = BytesIO()
    image.save(buffer, format=image_format, **options)
    return buffer.getvalue()


def _exif_jpeg(orientation: int) -> bytes:
    image = Image.new("RGB", (3000, 4000), BLACK)
    exif = Image.Exif()
    exif[274] = orientation
    return _encode(image, "JPEG", exif=exif)


def _transparent_image(mode: str) -> Image.Image:
    if mode == "RGBA":
        return Image.new("RGBA", (20, 20), (0, 0, 0, 0))
    if mode == "LA":
        return Image.new("LA", (20, 20), (0, 0))
    image = Image.new("P", (20, 20), 0)
    palette = [255, 255, 255, 0, 0, 0] + [0] * 762
    image.putpalette(palette)
    image.info["transparency"] = 0
    return image


@pytest.mark.parametrize(
    ("orientation", "expected_size"),
    [("landscape", (1600, 1200)), ("portrait", (1200, 1600))],
)
def test_prepare_image_returns_exact_frame_jpeg(orientation: str, expected_size: tuple[int, int]):
    data = _encode(Image.new("RGB", (200, 400), BLACK))

    result = prepare_image(data, orientation, BG)

    with Image.open(BytesIO(result)) as output:
        assert output.format == "JPEG"
        assert output.size == expected_size
        assert output.mode == "RGB"


def test_output_is_progressive_jpeg():
    data = _encode(Image.new("RGB", (20, 20), BLACK))

    result = prepare_image(data, "landscape", BG)

    with Image.open(BytesIO(result)) as output:
        assert output.info.get("progressive") == 1


def test_landscape_fit_is_proportional_centred_and_not_cropped():
    data = _encode(Image.new("RGB", (200, 400), BLACK))

    result = prepare_image(data, "landscape", BG)

    with Image.open(BytesIO(result)) as output:
        assert output.size == (1600, 1200)
        assert output.getpixel((5, 600)) == BG_RGB
        assert output.getpixel((1595, 600)) == BG_RGB
        assert output.getpixel((800, 600)) != BG_RGB


def test_exif_orientation_6_is_applied_before_fitting():
    result = prepare_image(_exif_jpeg(6), "landscape", BG)

    with Image.open(BytesIO(result)) as output:
        assert output.size == (1600, 1200)
        assert output.getpixel((0, 0)) != BG_RGB
        assert output.getpixel((1599, 1199)) != BG_RGB


def test_exif_orientation_1_keeps_portrait_content_with_bars():
    result = prepare_image(_exif_jpeg(1), "landscape", BG)

    with Image.open(BytesIO(result)) as output:
        assert output.size == (1600, 1200)
        assert output.getpixel((5, 600)) == BG_RGB
        assert output.getpixel((1595, 600)) == BG_RGB
        assert output.getpixel((800, 600)) != BG_RGB


def test_output_contains_no_exif_icc_or_comment_metadata():
    image = Image.new("RGB", (20, 20), BLACK)
    exif = Image.Exif()
    exif[274] = 6
    data = _encode(
        image,
        "JPEG",
        exif=exif,
        icc_profile=b"metadata-to-remove",
        comment=b"metadata-to-remove",
    )

    result = prepare_image(data, "landscape", BG)

    with Image.open(BytesIO(result)) as output:
        assert "exif" not in output.info
        assert "icc_profile" not in output.info
        assert "comment" not in output.info
        assert len(output.getexif()) == 0


@pytest.mark.parametrize("mode", ["RGBA", "LA", "P"])
def test_transparent_pixels_use_background_and_output_is_rgb(mode: str):
    data = _encode(_transparent_image(mode))

    result = prepare_image(data, "landscape", BG)

    with Image.open(BytesIO(result)) as output:
        assert output.mode == "RGB"
        assert output.getpixel((800, 600)) == BG_RGB


def test_rgba_transparency_is_composited_without_losing_opaque_content():
    image = Image.new("RGBA", (20, 20), (0, 0, 0, 0))
    for x in range(10, 20):
        for y in range(20):
            image.putpixel((x, y), (0, 0, 0, 255))

    result = prepare_image(_encode(image), "landscape", BG)

    with Image.open(BytesIO(result)) as output:
        assert output.getpixel((400, 600)) == BG_RGB
        assert output.getpixel((1200, 600)) != BG_RGB


def test_heic_input_decodes():
    assert ".heic" in Image.registered_extensions()
    register_heif_opener()  # Ensure the fixture encoder is available.
    data = _encode(Image.new("RGB", (20, 20), BLACK), "HEIF")

    result = prepare_image(data, "landscape", BG)

    with Image.open(BytesIO(result)) as output:
        assert output.size == (1600, 1200)


@pytest.mark.parametrize("data", [b"not an image", b"\xff\xd8\xff"])
def test_undecodable_or_non_image_bytes_raise_invalid_image_error(data: bytes):
    with pytest.raises(InvalidImageError):
        prepare_image(data, "landscape", BG)


def test_max_pixels_is_patchable_and_rejects_larger_input(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(image_module, "MAX_PIXELS", 100)
    data = _encode(Image.new("RGB", (20, 20), BLACK))

    with pytest.raises(InvalidImageError):
        prepare_image(data, "landscape", BG)


def test_decompression_bomb_warning_becomes_invalid_image_error(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 300)
    data = _encode(Image.new("RGB", (20, 20), BLACK))

    with pytest.raises(InvalidImageError):
        prepare_image(data, "landscape", BG)


def test_target_sizes_come_from_the_config_table(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setitem(config.TARGET_SIZES, "landscape", (320, 240))
    data = _encode(Image.new("RGB", (20, 20), BLACK))

    result = prepare_image(data, "landscape", BG)

    with Image.open(BytesIO(result)) as output:
        assert output.size == (320, 240)
