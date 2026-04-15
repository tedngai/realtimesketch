import asyncio
import json
import logging
from contextlib import asynccontextmanager
from typing import Any, Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

import config
from pipeline import SketchRenderer, base64_to_pil, pil_to_base64

logger = logging.getLogger(__name__)

renderer: Optional[SketchRenderer] = None
inference_lock = asyncio.Lock()
pending_request: Optional[dict[str, Any]] = None
superseded: bool = False


@asynccontextmanager
async def lifespan(app: FastAPI):
    global renderer
    logger.info("Loading model (this takes ~10-15s)...")
    renderer = SketchRenderer()
    logger.info("Model loaded. Server ready.")
    yield
    logger.info("Shutting down.")


app = FastAPI(lifespan=lifespan)

cors_origins = [o.strip() for o in config.CORS_ORIGINS.split(",")]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    await ws.accept()
    await ws.send_json(
        {"type": "status", "state": "idle", "message": "Connected. Model ready."}
    )
    logger.info("WebSocket client connected.")

    try:
        while True:
            raw = await ws.receive_text()
            data = json.loads(raw)

            if data.get("type") != "generate":
                await ws.send_json(
                    {
                        "type": "error",
                        "message": f"Unknown message type: {data.get('type')}",
                    }
                )
                continue

            image_b64 = data.get("image", "")
            prompt = data.get("prompt", "")
            seed = data.get("seed")
            guidance = data.get("guidance")
            ref_strength = data.get("ref_strength")
            text_magnitude = data.get("text_magnitude")
            req_width = data.get("width")
            req_height = data.get("height")

            if not image_b64:
                await ws.send_json(
                    {"type": "error", "message": "Missing 'image' field"}
                )
                continue

            if renderer is None:
                await ws.send_json({"type": "error", "message": "Model not loaded yet"})
                continue

            request = {
                "image": image_b64,
                "prompt": prompt,
                "seed": seed,
                "guidance": guidance,
                "ref_strength": ref_strength,
                "text_magnitude": text_magnitude,
                "width": req_width,
                "height": req_height,
                "ws": ws,
            }
            await _enqueue_request(request)
    except WebSocketDisconnect:
        logger.info("WebSocket client disconnected.")
    except Exception:
        logger.exception("WebSocket error")


async def _enqueue_request(request: dict[str, Any]) -> None:
    global superseded, pending_request

    async with inference_lock:
        if pending_request is not None:
            superseded = True
            pending_request = request
            logger.info("Request superseded, queuing new request.")
            return

        pending_request = request
        superseded = False

    await _process_queue()


async def _process_queue() -> None:
    global superseded, pending_request

    while pending_request is not None:
        current = pending_request
        superseded = False
        pending_request = None

        try:
            await _run_inference(current)
        except Exception:
            logger.exception("Inference error")
            try:
                await current["ws"].send_json(
                    {"type": "error", "message": "Inference failed"}
                )
            except Exception:
                pass


async def _run_inference(request: dict[str, Any]) -> None:
    global superseded

    ws = request["ws"]

    try:
        sketch = base64_to_pil(request["image"])
    except Exception as e:
        await ws.send_json({"type": "error", "message": f"Invalid image data: {e}"})
        return

    await ws.send_json(
        {"type": "status", "state": "generating", "message": "Generating..."}
    )

    if renderer is None:
        await ws.send_json({"type": "error", "message": "Model not available"})
        return

    effective_w, effective_h = config.validate_dimensions(
        int(request["width"]) if request.get("width") is not None else None,
        int(request["height"]) if request.get("height") is not None else None,
    )

    loop = asyncio.get_event_loop()
    result_image, timing_ms = await loop.run_in_executor(
        None,
        lambda: renderer.render(
            sketch=sketch,
            prompt=request["prompt"],
            seed=request.get("seed"),
            width=effective_w,
            height=effective_h,
            guidance=float(request["guidance"])
            if request.get("guidance") is not None
            else config.DEFAULT_GUIDANCE,
            ref_strength=float(request["ref_strength"])
            if request.get("ref_strength") is not None
            else config.DEFAULT_REF_STRENGTH,
            text_magnitude=float(request["text_magnitude"])
            if request.get("text_magnitude") is not None
            else config.DEFAULT_TEXT_MAGNITUDE,
        ),
    )

    if superseded:
        logger.info("Result discarded (superseded). Processing next request.")
        return

    result_b64 = pil_to_base64(result_image)

    try:
        await ws.send_json(
            {
                "type": "result",
                "image": result_b64,
                "timing_ms": round(timing_ms),
                "seed": request.get("seed", 0),
                "width": effective_w,
                "height": effective_h,
            }
        )
    except Exception:
        logger.warning("Failed to send result (client disconnected).")


if __name__ == "__main__":
    import uvicorn

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    uvicorn.run(app, host=config.HOST, port=config.PORT)
