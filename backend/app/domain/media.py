"""Image upload validation, magic-byte inspection, EXIF stripping, and safe naming."""

from __future__ import annotations

import io
import uuid
from dataclasses import dataclass

from PIL import Image, ImageFilter, ImageOps, UnidentifiedImageError

ALLOWED_MIME_TYPES: dict[str, str] = {
    "image/jpeg": "JPEG",
    "image/png": "PNG",
    "image/webp": "WEBP",
}

FORMAT_TO_MIME: dict[str, tuple[str, str]] = {
    "JPEG": ("image/jpeg", "jpg"),
    "PNG": ("image/png", "png"),
    "WEBP": ("image/webp", "webp"),
}

# Cap decoded pixels to protect against decompression bombs.
Image.MAX_IMAGE_PIXELS = 25_000_000


class MediaValidationError(ValueError):
    """Raised when an uploaded image fails security or format validation."""


@dataclass(frozen=True)
class SanitizedMedia:
    object_key: str
    thumbnail_key: str
    mime_type: str
    clean_bytes: bytes
    thumbnail_bytes: bytes
    width: int
    height: int


def detect_image_signature(data: bytes) -> str | None:
    """Inspect leading magic bytes to identify JPEG, PNG, or WebP."""
    if len(data) < 12:
        return None
    if data.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "WEBP"
    return None


def _validate_declared_file(
    raw_bytes: bytes,
    declared_mime: str | None,
    *,
    max_bytes: int,
) -> str:
    """Validate raw payload size, magic-byte signature, and declared MIME consistency."""
    if not raw_bytes:
        raise MediaValidationError("Uploaded file is empty.")
    if len(raw_bytes) > max_bytes:
        raise MediaValidationError(
            f"Image exceeds maximum size of {max_bytes // (1024 * 1024)} MB."
        )
    detected_format = detect_image_signature(raw_bytes)
    if detected_format is None:
        raise MediaValidationError(
            "Unsupported or unsafe file signature. Only JPEG, PNG, and WebP images are allowed."
        )
    if declared_mime:
        expected_format = ALLOWED_MIME_TYPES.get(declared_mime.lower())
        if expected_format != detected_format:
            raise MediaValidationError(
                "Declared MIME type does not match the actual image file signature."
            )
    return detected_format


def _encode_sanitized_variants(
    transposed: Image.Image,
    detected_format: str,
) -> tuple[bytes, bytes]:
    """Strip all metadata via raw pixel round-trip and build blurred WebP thumbnail."""
    target_mode = (
        "RGBA"
        if detected_format in {"PNG", "WEBP"} and "A" in transposed.mode
        else "RGB"
    )
    converted = transposed.convert(target_mode)
    converted.info.clear()
    stripped = Image.frombytes(target_mode, converted.size, converted.tobytes())

    out_buf = io.BytesIO()
    save_kwargs: dict[str, object] = {}
    if detected_format == "JPEG":
        save_kwargs = {"quality": 88, "optimize": True}
    elif detected_format == "WEBP":
        save_kwargs = {"quality": 85}
    stripped.save(out_buf, format=detected_format, **save_kwargs)

    thumb = stripped.copy()
    thumb.thumbnail((320, 320))
    thumb = thumb.filter(ImageFilter.GaussianBlur(radius=4))
    thumb_buf = io.BytesIO()
    thumb.save(thumb_buf, format="WEBP", quality=70)
    return out_buf.getvalue(), thumb_buf.getvalue()


def validate_and_sanitize_image(
    raw_bytes: bytes,
    declared_mime: str | None,
    *,
    max_bytes: int = 5 * 1024 * 1024,
    max_dimension: int = 4096,
) -> SanitizedMedia:
    """Validate signature, MIME type, size, dimensions, and strip all EXIF/metadata."""
    detected_format = _validate_declared_file(raw_bytes, declared_mime, max_bytes=max_bytes)

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.verify()
        with Image.open(io.BytesIO(raw_bytes)) as img:
            if img.format != detected_format:
                raise MediaValidationError("Image decoder format mismatch.")
            transposed = ImageOps.exif_transpose(img)
            width, height = transposed.size
            if width < 16 or height < 16:
                raise MediaValidationError("Image dimensions are too small (minimum 16x16).")
            if width > max_dimension or height > max_dimension:
                raise MediaValidationError(
                    f"Image dimensions exceed maximum allowed ({max_dimension}x{max_dimension})."
                )
            clean_bytes, thumb_bytes = _encode_sanitized_variants(transposed, detected_format)
    except MediaValidationError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise MediaValidationError("Invalid or corrupted image file.") from exc

    mime_type, ext = FORMAT_TO_MIME[detected_format]
    uid = uuid.uuid4().hex
    return SanitizedMedia(
        object_key=f"private/reports/{uid}.{ext}",
        thumbnail_key=f"private/thumbs/{uid}.webp",
        mime_type=mime_type,
        clean_bytes=clean_bytes,
        thumbnail_bytes=thumb_bytes,
        width=width,
        height=height,
    )
