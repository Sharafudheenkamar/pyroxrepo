"""Image preprocessing for OCR (Phase 5), Pillow-only.

Applied before every EasyOCR read (docs/AI_ML_IMPLEMENTATION_PLAN.md
section 4): optional crop of a detection region, resize into a sane
range for text recognition, contrast enhancement and light denoising.

Every pipeline records which steps actually ran so stored evidence can
state exactly how the text was obtained (provenance rule).
"""
from __future__ import annotations

from dataclasses import dataclass

from PIL import Image, ImageFilter, ImageOps

#: Regions smaller than this are upscaled -- tiny crops OCR badly.
MIN_SIDE = 48
#: Huge images are downscaled -- OCR does not benefit and it costs RAM.
MAX_SIDE = 1280

RGB_MODES = ("RGB", "L", "P", "RGBA", "CMYK", "F", "I", "YCbCr", "LAB")


@dataclass(frozen=True)
class PreprocessedRegion:
    """Processed image + how to map coordinates back to the source.

    ``offset`` is the crop origin in source pixels; ``scale`` converts
    processed-space pixels back to crop-space pixels (crop_size /
    processed_size).
    """

    image: Image.Image
    steps: tuple[str, ...]
    offset: tuple[float, float]
    scale: tuple[float, float]

    def to_source(self, x: float, y: float) -> tuple[float, float]:
        """Map a point in processed-image space to source-image space."""
        sx, sy = self.scale
        ox, oy = self.offset
        return x * sx + ox, y * sy + oy


def crop_region(image: Image.Image, bbox_xyxy) -> Image.Image:
    """Crop a clamped region; degenerate boxes return the whole image."""
    width, height = image.size
    x1, y1, x2, y2 = (float(value) for value in bbox_xyxy)
    x1 = max(0.0, min(x1, width))
    x2 = max(0.0, min(x2, width))
    y1 = max(0.0, min(y1, height))
    y2 = max(0.0, min(y2, height))
    if x2 - x1 < 1 or y2 - y1 < 1:
        return image.copy()
    return image.crop((int(x1), int(y1), int(x2), int(y2)))


def resize_for_ocr(image: Image.Image) -> Image.Image:
    """Downscale over MAX_SIDE, upscale under MIN_SIDE (aspect kept)."""
    width, height = image.size
    if width <= 0 or height <= 0:  # pragma: no cover - defensive
        return image
    scale = 1.0
    longest = max(width, height)
    shortest = min(width, height)
    if longest > MAX_SIDE:
        scale = MAX_SIDE / longest
    elif shortest < MIN_SIDE:
        scale = MIN_SIDE / shortest
    if abs(scale - 1.0) < 1e-9:
        return image
    new_size = (max(1, round(width * scale)), max(1, round(height * scale)))
    return image.resize(new_size, Image.LANCZOS)


def enhance_contrast(image: Image.Image) -> Image.Image:
    """Auto-levels contrast (works on any mode Pillow can normalise)."""
    return ImageOps.autocontrast(image)


def denoise(image: Image.Image) -> Image.Image:
    """3x3 median filter -- removes speckle without erasing glyphs."""
    return image.filter(ImageFilter.MedianFilter(size=3))


def preprocess_for_ocr(
    image: Image.Image, bbox_xyxy=None
) -> PreprocessedRegion:
    """crop -> mode -> resize -> contrast -> denoise (only what helps).

    Returns the processed image, the list of steps that actually
    changed it, and the coordinate mapping for the bbox output.
    """
    steps: list[str] = []
    offset = (0.0, 0.0)
    region = image

    if bbox_xyxy is not None:
        width, height = region.size
        # Clamp the offset exactly like crop_region does.
        offset = (
            min(max(0.0, float(bbox_xyxy[0])), width),
            min(max(0.0, float(bbox_xyxy[1])), height),
        )
        region = crop_region(region, bbox_xyxy)
        steps.append("crop")
        source_size = region.size
    else:
        source_size = region.size

    if region.mode not in ("RGB", "L"):
        region = region.convert("RGB")
        steps.append("convert_mode")

    before = region.size
    region = resize_for_ocr(region)
    if region.size != before:
        steps.append("resize")

    contrasted = enhance_contrast(region)
    if contrasted.tobytes() != region.tobytes():
        steps.append("contrast")
        region = contrasted

    denoised = denoise(region)
    if denoised.tobytes() != region.tobytes():
        steps.append("denoise")
        region = denoised

    scale = (
        source_size[0] / region.size[0] if region.size[0] else 1.0,
        source_size[1] / region.size[1] if region.size[1] else 1.0,
    )
    return PreprocessedRegion(
        image=region, steps=tuple(steps), offset=offset, scale=scale
    )
