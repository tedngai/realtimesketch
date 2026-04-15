import os

HOST: str = os.environ.get("HOST", "0.0.0.0")
PORT: int = int(os.environ.get("PORT", "8000"))
FAL_KEY: str = os.environ.get("FAL_KEY", "")
CORS_ORIGINS: str = os.environ.get("CORS_ORIGINS", "*")
FAL_ENDPOINT: str = os.environ.get("FAL_ENDPOINT", "fal-ai/flux-2/klein/9b/edit")
_IS_BASE: bool = "/base/" in FAL_ENDPOINT
DEFAULT_NUM_STEPS: int = int(
    os.environ.get("DEFAULT_NUM_STEPS", "28" if _IS_BASE else "4")
)
DEFAULT_GUIDANCE: float = float(
    os.environ.get("DEFAULT_GUIDANCE", "5.0" if _IS_BASE else "1.0")
)
DEFAULT_REF_STRENGTH: float = 1.5
DEFAULT_TEXT_MAGNITUDE: float = 0.85
IMAGE_WIDTH: int = int(os.environ.get("IMAGE_WIDTH", "768"))
IMAGE_HEIGHT: int = int(os.environ.get("IMAGE_HEIGHT", "768"))
JPEG_QUALITY: int = int(os.environ.get("JPEG_QUALITY", "75"))
