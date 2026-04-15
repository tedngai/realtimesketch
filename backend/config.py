import os

HOST: str = os.environ.get("HOST", "0.0.0.0")
PORT: int = int(os.environ.get("PORT", "8000"))
MODEL_NAME: str = os.environ.get("MODEL_NAME", "black-forest-labs/FLUX.2-klein-4B")
CORS_ORIGINS: str = os.environ.get("CORS_ORIGINS", "*")
IMAGE_WIDTH: int = int(os.environ.get("IMAGE_WIDTH", "768"))
IMAGE_HEIGHT: int = int(os.environ.get("IMAGE_HEIGHT", "768"))
JPEG_QUALITY: int = int(os.environ.get("JPEG_QUALITY", "75"))
MAX_PAYLOAD_MB: int = int(os.environ.get("MAX_PAYLOAD_MB", "10"))

DEFAULT_NUM_STEPS: int = 4
DEFAULT_GUIDANCE: float = 1.0
DEFAULT_REF_STRENGTH: float = 5
DEFAULT_TEXT_MAGNITUDE: float = 0.85
MAX_IMAGE_SIDE: int = int(os.environ.get("MAX_IMAGE_SIDE", "1024"))
MAX_IMAGE_PIXELS: int = int(os.environ.get("MAX_IMAGE_PIXELS", "1048576"))
ALIGN_MULTIPLE: int = 16


def validate_dimensions(width: int | None, height: int | None) -> tuple[int, int]:
    w = width if width is not None else IMAGE_WIDTH
    h = height if height is not None else IMAGE_HEIGHT
    w = max(ALIGN_MULTIPLE, min(w, MAX_IMAGE_SIDE))
    h = max(ALIGN_MULTIPLE, min(h, MAX_IMAGE_SIDE))
    w = (w // ALIGN_MULTIPLE) * ALIGN_MULTIPLE
    h = (h // ALIGN_MULTIPLE) * ALIGN_MULTIPLE
    if w * h > MAX_IMAGE_PIXELS:
        scale = (MAX_IMAGE_PIXELS / (w * h)) ** 0.5
        w = int((w * scale) // ALIGN_MULTIPLE) * ALIGN_MULTIPLE
        h = int((h * scale) // ALIGN_MULTIPLE) * ALIGN_MULTIPLE
    return max(ALIGN_MULTIPLE, w), max(ALIGN_MULTIPLE, h)
