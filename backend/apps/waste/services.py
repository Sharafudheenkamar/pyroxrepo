"""
Image upload validation and private storage (Phase 3).

Validation never trusts the client-declared content type: the bytes are
sniffed and fully decoded with Pillow, and only JPEG/PNG/WebP content is
accepted (docs/DECISIONS.md D-016).

Storage lives under MEDIA_ROOT in private storage; the database stores
only a relative key. The API never returns filesystem paths.
"""
import hashlib
import io
import uuid
from dataclasses import dataclass

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from PIL import Image, UnidentifiedImageError

from apps.waste.models import ReportImage


class ImageValidationError(Exception):
    """Raised when an upload fails validation. Carries a stable code."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


#: Pillow format -> (canonical MIME, canonical extension).
ALLOWED_FORMATS = {
    "JPEG": ("image/jpeg", ".jpg"),
    "PNG": ("image/png", ".png"),
    "WEBP": ("image/webp", ".webp"),
}

#: Reject absurd pixel counts before decoding (decompression-bomb guard).
MAX_PIXELS = 100_000_000


@dataclass(frozen=True)
class ValidatedImage:
    """Payload of an upload that passed validation."""

    data: bytes
    mime_type: str
    extension: str
    size_bytes: int
    checksum_sha256: str
    width: int
    height: int
    pil_format: str


def _storage() -> FileSystemStorage:
    # A fresh instance resolves settings.MEDIA_ROOT at access time, so
    # tests can override MEDIA_ROOT per test case.
    return FileSystemStorage()


def validate_image_upload(uploaded) -> ValidatedImage:
    """Validate an uploaded file by size, content sniff and real decode.

    Order: size gate -> SHA-256 -> Pillow format sniff (magic bytes) ->
    format whitelist -> pixel-count guard -> full decode.
    """
    max_size = settings.MAX_UPLOAD_SIZE
    size = getattr(uploaded, "size", None)
    if size is not None and size > max_size:
        raise ImageValidationError(
            "file_too_large",
            f"Image exceeds the {max_size} byte upload limit.",
        )

    data = uploaded.read(max_size + 1)
    if len(data) > max_size:
        raise ImageValidationError(
            "file_too_large",
            f"Image exceeds the {max_size} byte upload limit.",
        )
    if not data:
        raise ImageValidationError(
            "invalid_image", "The uploaded file is empty."
        )

    checksum = hashlib.sha256(data).hexdigest()

    try:
        with Image.open(io.BytesIO(data)) as img:
            pil_format = img.format
            width, height = img.size
            if pil_format not in ALLOWED_FORMATS:
                raise ImageValidationError(
                    "unsupported_format",
                    "Only JPEG, PNG and WebP images are accepted.",
                )
            if width * height > MAX_PIXELS:
                raise ImageValidationError(
                    "image_too_large",
                    "Image dimensions are too large.",
                )
            # Full decode: catches truncated/corrupt payloads that pass
            # header sniffing.
            img.load()
    except ImageValidationError:
        raise
    except (
        UnidentifiedImageError,
        OSError,
        SyntaxError,
        ValueError,
        Image.DecompressionBombError,
    ):
        raise ImageValidationError(
            "invalid_image",
            "The uploaded file could not be decoded as an image.",
        )

    mime_type, extension = ALLOWED_FORMATS[pil_format]
    return ValidatedImage(
        data=data,
        mime_type=mime_type,
        extension=extension,
        size_bytes=len(data),
        checksum_sha256=checksum,
        width=width,
        height=height,
        pil_format=pil_format,
    )


def store_report_image(report, image: ValidatedImage) -> ReportImage:
    """Persist validated bytes to private storage + create the row.

    The file is removed again if the database row cannot be written.
    """
    storage = _storage()
    key = f"reports/{report.pk}/{uuid.uuid4().hex}{image.extension}"
    filename = storage.save(key, ContentFile(image.data))
    try:
        return ReportImage.objects.create(
            report=report,
            storage_key=filename,
            mime_type=image.mime_type,
            size_bytes=image.size_bytes,
            checksum_sha256=image.checksum_sha256,
            width=image.width,
            height=image.height,
        )
    except Exception:
        storage.delete(filename)
        raise


def delete_report_images(report) -> None:
    """Remove every stored image file of a report (best effort)."""
    storage = _storage()
    for image in report.images.all():
        if image.storage_key:
            # FileSystemStorage.delete is a no-op for missing files.
            storage.delete(image.storage_key)
