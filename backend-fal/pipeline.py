import base64
import logging
import time
import urllib.request
from typing import Optional

import fal_client

import config

logger = logging.getLogger(__name__)


class FalRenderer:
    def __init__(self) -> None:
        if not config.FAL_KEY:
            raise ValueError("FAL_KEY environment variable is required")
        self._client = fal_client.SyncClient(key=config.FAL_KEY)
        logger.info("FalRenderer initialized with endpoint: %s", config.FAL_ENDPOINT)

    def render(
        self,
        sketch_data_uri: str,
        prompt: str,
        seed: Optional[int] = None,
        guidance: float = config.DEFAULT_GUIDANCE,
        num_steps: int = config.DEFAULT_NUM_STEPS,
    ) -> tuple[str, float, int]:
        start = time.monotonic()

        arguments: dict = {
            "prompt": prompt,
            "image_urls": [sketch_data_uri],
            "guidance_scale": guidance,
            "num_inference_steps": num_steps,
            "image_size": {"width": config.IMAGE_WIDTH, "height": config.IMAGE_HEIGHT},
            "output_format": "jpeg",
            "sync_mode": True,
            "enable_safety_checker": False,
            "num_images": 1,
        }
        if seed is not None:
            arguments["seed"] = seed

        result = self._client.subscribe(config.FAL_ENDPOINT, arguments=arguments)

        elapsed_ms = (time.monotonic() - start) * 1000

        actual_seed = result.get("seed", seed or 0)
        images = result.get("images", [])
        if not images:
            raise RuntimeError("No images returned from fal.ai")

        image_data = images[0]
        if "content" in image_data:
            result_data_uri = f"data:image/jpeg;base64,{image_data['content']}"
        elif "url" in image_data:
            result_data_uri = _download_and_encode(image_data["url"])
        else:
            raise RuntimeError("Unexpected image format from fal.ai")

        logger.info(
            "fal.ai inference completed in %.0fms, seed=%s", elapsed_ms, actual_seed
        )
        return result_data_uri, elapsed_ms, actual_seed


def _download_and_encode(url: str) -> str:
    with urllib.request.urlopen(url) as resp:
        img_bytes = resp.read()
    return f"data:image/jpeg;base64,{base64.b64encode(img_bytes).decode('utf-8')}"
