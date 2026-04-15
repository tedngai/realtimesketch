import base64
import io
import logging
import time
from typing import Optional

import torch
from diffusers import Flux2KleinPipeline
from PIL import Image, ImageOps

import config

logger = logging.getLogger(__name__)


class SketchRenderer:
    def __init__(
        self, model_name: str = config.MODEL_NAME, device: str = "cuda"
    ) -> None:
        self.model_name = model_name
        self.device = torch.device(device)
        self._load_models()

    def _load_models(self) -> None:
        logger.info("Loading model: %s", self.model_name)
        self.pipe = Flux2KleinPipeline.from_pretrained(
            self.model_name, torch_dtype=torch.bfloat16
        ).to(self.device)
        self.pipe.set_progress_bar_config(disable=True)
        logger.info(
            "Effective model config: name=%s is_distilled=%s",
            self.model_name,
            self.pipe.config.is_distilled,
        )
        logger.info("Model loaded successfully: %s", self.model_name)

    def _get_condition_image_size(self, sketch: Image.Image) -> tuple[int, int]:
        self.pipe.image_processor.check_image_input(sketch)

        condition_width, condition_height = sketch.size
        max_pixels = 1024 * 1024
        if condition_width * condition_height > max_pixels:
            resized = self.pipe.image_processor._resize_to_target_area(
                sketch, max_pixels
            )
            condition_width, condition_height = resized.size

        multiple_of = self.pipe.vae_scale_factor * 2
        condition_width = (condition_width // multiple_of) * multiple_of
        condition_height = (condition_height // multiple_of) * multiple_of
        return condition_width, condition_height

    def _log_generation_debug(
        self,
        sketch: Image.Image,
        width: int,
        height: int,
        guidance: float,
        ref_strength: float,
        text_magnitude: float,
    ) -> None:
        condition_width, condition_height = self._get_condition_image_size(sketch)
        noise_tokens = (height // 16) * (width // 16)
        ref_tokens = (condition_height // 16) * (condition_width // 16)

        logger.info(
            "Flux2 render params: width=%s height=%s guidance=%s ref_strength=%s text_magnitude=%s",
            width,
            height,
            guidance,
            ref_strength,
            text_magnitude,
        )
        logger.info(
            "Flux2 token layout: noise=%sx%s -> %s tokens, reference=%sx%s -> %s tokens",
            width,
            height,
            noise_tokens,
            condition_width,
            condition_height,
            ref_tokens,
        )
        if (
            ref_strength != config.DEFAULT_REF_STRENGTH
            or text_magnitude != config.DEFAULT_TEXT_MAGNITUDE
        ):
            logger.info(
                "Official diffusers Flux2KleinPipeline does not apply ref_strength/text_magnitude; values are accepted but ignored"
            )

    def _log_sketch_stats(self, sketch: Image.Image) -> None:
        grayscale = sketch.convert("L")
        mask = ImageOps.invert(grayscale).point(lambda value: 255 if value > 10 else 0)
        bbox = mask.getbbox()
        non_white_pixels = sum(1 for value in mask.getdata() if value)
        total_pixels = sketch.width * sketch.height
        non_white_ratio = non_white_pixels / total_pixels if total_pixels else 0.0

        logger.info(
            "Incoming sketch stats: size=%sx%s non_white_pixels=%s non_white_ratio=%.4f bbox=%s",
            sketch.width,
            sketch.height,
            non_white_pixels,
            non_white_ratio,
            bbox,
        )

    @torch.no_grad()
    def render(
        self,
        sketch: Image.Image,
        prompt: str,
        seed: Optional[int] = None,
        width: int = config.IMAGE_WIDTH,
        height: int = config.IMAGE_HEIGHT,
        guidance: float = config.DEFAULT_GUIDANCE,
        ref_strength: float = config.DEFAULT_REF_STRENGTH,
        text_magnitude: float = config.DEFAULT_TEXT_MAGNITUDE,
    ) -> tuple[Image.Image, float]:
        start = time.monotonic()

        if seed is None:
            seed = int(torch.randint(0, 2**31, (1,)).item())

        if sketch.mode != "RGB":
            sketch = sketch.convert("RGB")

        self._log_sketch_stats(sketch)
        self._log_generation_debug(
            sketch=sketch,
            width=width,
            height=height,
            guidance=guidance,
            ref_strength=ref_strength,
            text_magnitude=text_magnitude,
        )

        generator = torch.Generator().manual_seed(seed)

        result = self.pipe(
            image=sketch,
            prompt=prompt,
            height=height,
            width=width,
            guidance_scale=guidance,
            num_inference_steps=config.DEFAULT_NUM_STEPS,
            generator=generator,
        )

        img = result.images[0]
        elapsed = (time.monotonic() - start) * 1000
        return img, elapsed


def pil_to_base64(image: Image.Image, quality: int = config.JPEG_QUALITY) -> str:
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=quality)
    return (
        f"data:image/jpeg;base64,{base64.b64encode(buffer.getvalue()).decode('utf-8')}"
    )


def base64_to_pil(data_uri: str) -> Image.Image:
    header, encoded = data_uri.split(",", 1)
    return Image.open(io.BytesIO(base64.b64decode(encoded)))
