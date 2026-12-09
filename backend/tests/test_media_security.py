"""Unit tests for image signature validation, size limits, and EXIF stripping."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from app.domain.media import MediaValidationError, validate_and_sanitize_image


def _make_jpeg_with_exif() -> bytes:
    img = Image.new("RGB", (64, 64), color=(20, 40, 80))
    exif = Image.Exif()
    exif[0x010F] = "SecretCameraMake"  # Make tag
    exif[0x013B] = "SensitiveAuthorName"  # Artist tag
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


def test_valid_jpeg_strips_exif_and_generates_uuid_keys() -> None:
    raw = _make_jpeg_with_exif()
    assert b"SecretCameraMake" in raw
    sanitized = validate_and_sanitize_image(raw, "image/jpeg")
    assert sanitized.mime_type == "image/jpeg"
    assert sanitized.object_key.startswith("private/reports/")
    assert sanitized.thumbnail_key.startswith("private/thumbs/")
    assert b"SecretCameraMake" not in sanitized.clean_bytes
    assert b"SensitiveAuthorName" not in sanitized.clean_bytes
    with Image.open(io.BytesIO(sanitized.clean_bytes)) as clean_img:
        assert len(clean_img.getexif()) == 0


def test_rejects_svg_and_spoofed_mime() -> None:
    svg_payload = b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"
    with pytest.raises(MediaValidationError):
        validate_and_sanitize_image(svg_payload, "image/jpeg")


def test_rejects_mime_mismatch() -> None:
    raw = _make_jpeg_with_exif()
    with pytest.raises(MediaValidationError, match="MIME"):
        validate_and_sanitize_image(raw, "image/png")


def test_rejects_oversized_file() -> None:
    raw = _make_jpeg_with_exif()
    with pytest.raises(MediaValidationError, match="maximum size"):
        validate_and_sanitize_image(raw, "image/jpeg", max_bytes=100)


def test_rejects_tiny_dimensions() -> None:
    img = Image.new("RGB", (8, 8))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    with pytest.raises(MediaValidationError, match="too small"):
        validate_and_sanitize_image(buf.getvalue(), "image/png")
