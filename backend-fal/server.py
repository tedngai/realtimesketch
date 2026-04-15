import asyncio
import json
import logging
from contextlib import asynccontextmanager
from typing import Any, Optional

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

import config
from pipeline import FalRenderer

logger = logging.getLogger(__name__)

renderer: Optional[FalRenderer] = None
inference_lock = asyncio.Lock()
pending_request: Optional[dict[str, Any]] = None
superseded: bool = False


@asynccontextmanager
async def lifespan(app: FastAPI):
    global renderer
    try:
        renderer = FalRenderer()
    except Exception as e:
        logger.error("Failed to initialize FalRenderer: %s", e)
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

    if renderer is None:
        await ws.send_json(
            {
                "type": "status",
                "state": "model_loading",
                "message": "FAL_KEY not configured or invalid.",
            }
        )
    else:
        await ws.send_json(
            {
                "type": "status",
                "state": "idle",
                "message": "Connected. Ready to generate via fal.ai.",
            }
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

            if not image_b64:
                await ws.send_json(
                    {"type": "error", "message": "Missing 'image' field"}
                )
                continue

            if renderer is None:
                await ws.send_json(
                    {
                        "type": "error",
                        "message": "fal.ai not configured (missing FAL_KEY)",
                    }
                )
                continue

            if (
                ref_strength is not None
                and float(ref_strength) != config.DEFAULT_REF_STRENGTH
            ):
                logger.info(
                    "ref_strength=%.1f ignored (not supported by fal.ai)",
                    float(ref_strength),
                )
            if (
                text_magnitude is not None
                and float(text_magnitude) != config.DEFAULT_TEXT_MAGNITUDE
            ):
                logger.info(
                    "text_magnitude=%.2f ignored (not supported by fal.ai)",
                    float(text_magnitude),
                )

            request = {
                "image": image_b64,
                "prompt": prompt,
                "seed": seed,
                "guidance": guidance,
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

    await ws.send_json(
        {"type": "status", "state": "generating", "message": "Generating via fal.ai..."}
    )

    if renderer is None:
        await ws.send_json({"type": "error", "message": "fal.ai not available"})
        return

    loop = asyncio.get_event_loop()
    result_b64, timing_ms, actual_seed = await loop.run_in_executor(
        None,
        lambda: renderer.render(
            sketch_data_uri=request["image"],
            prompt=request["prompt"],
            seed=request.get("seed"),
            guidance=float(request["guidance"])
            if request.get("guidance") is not None
            else config.DEFAULT_GUIDANCE,
            num_steps=config.DEFAULT_NUM_STEPS,
        ),
    )

    if superseded:
        logger.info("Result discarded (superseded). Processing next request.")
        return

    try:
        await ws.send_json(
            {
                "type": "result",
                "image": result_b64,
                "timing_ms": round(timing_ms),
                "seed": actual_seed,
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
