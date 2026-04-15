# RealTimeSketch

Real-time sketch-to-image rendering webapp powered by FLUX.2-klein-base-9B. Draw a sketch, enter a prompt, and watch it render into a fully realized image via WebSocket communication.

## Architecture

The frontend (static HTML/CSS/JS) and backend (Python FastAPI + GPU inference) run on **separate servers** and communicate exclusively via WebSocket.

```
Frontend (static host) ←── WebSocket ──→ Backend (GPU server)
```

## Quick Start

### Prerequisites

- Python 3.12+
- NVIDIA GPU with CUDA (~29GB VRAM for 9B base model, ~20GB with FP8)
- HuggingFace account with FLUX.2-klein-9B license accepted

### Backend Setup

```bash
cd backend

# Create virtual environment
python -m venv .venv
source .venv/bin/activate

# Install dependencies
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu126
pip install -r requirements.txt

# Install BFL flux2 package (use --no-deps to avoid torch version conflict)
pip install -e git+https://github.com/black-forest-labs/flux2.git#egg=flux --no-deps

# Log in to HuggingFace (required for 9B model download)
huggingface-cli login

# Start the server
python server.py
```

The backend starts on `0.0.0.0:8000` by default. The model loads at startup (~10–15s).

**Note**: You must accept the FLUX Non-Commercial License at https://huggingface.co/black-forest-labs/FLUX.2-klein-9B before downloading.

### Frontend Setup

```bash
# Development
cd frontend
python -m http.server 3000
```

Any static file server works — nginx, Caddy, S3, GitHub Pages, etc. No build step required.

Then open `http://localhost:3000` in your browser.

### Connect Frontend to Backend

Edit `frontend/config.json` to point at your backend:

```json
{
  "wsUrl": "ws://YOUR_BACKEND_IP:8000/ws",
  "canvasSize": 768
}
```

Or override via a `<script>` tag before the other scripts load:

```html
<script>
  window.REALTIMESKETCH_CONFIG = { wsUrl: "wss://my-gpu-server.example.com/ws" };
</script>
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `HOST` | `0.0.0.0` | Backend listen address |
| `PORT` | `8000` | Backend listen port |
| `MODEL_NAME` | `flux.2-klein-base-9b` | BFL model identifier |
| `DEFAULT_NUM_STEPS` | `28` | Denoising steps |
| `DEFAULT_GUIDANCE` | `5.0` | CFG guidance scale |
| `DEFAULT_REF_STRENGTH` | `1.5` | Reference token scaling (sketch adherence) |
| `DEFAULT_TEXT_MAGNITUDE` | `0.85` | Text conditioning scaling (prompt adherence) |
| `CORS_ORIGINS` | `*` | Comma-separated allowed CORS origins |
| `IMAGE_WIDTH` | `768` | Output image width |
| `IMAGE_HEIGHT` | `768` | Output image height |
| `JPEG_QUALITY` | `75` | JPEG quality for response images (0–100) |
| `MAX_PAYLOAD_MB` | `10` | Max WebSocket message size in MB |

## Generation Controls

Three sliders control how the model interprets your sketch and prompt:

| Control | Parameter | Range | Default | Effect |
|---------|-----------|-------|---------|--------|
| Sketch Strength | `ref_strength` | 0.5–2.0 | 1.5 | Higher = output follows sketch more closely |
| Prompt Strength | `text_magnitude` | 0.5–1.5 | 0.85 | Higher = output follows prompt more closely |
| Guidance | `guidance` | 1.0–10.0 | 5.0 | Higher = more prompt adherence, less diversity |

Guidance is also configurable via the backend `DEFAULT_GUIDANCE` environment variable.

### KV Scaling Presets

Community-validated presets from ComfyUI-Flux2Klein-Enhancer:

| Preset | ref_strength | text_magnitude | Use case |
|--------|-------------|----------------|----------|
| PRESERVE | 1.5 | 0.85 | Faithful to sketch (default) |
| SUBTLE | 1.2 | 1.0 | Slightly more prompt influence |
| BALANCED | 1.0 | 1.1 | Equal sketch/prompt weight |
| FOLLOW | 0.7 | 1.2 | Prompt dominates |
| FORCE | 0.3 | 1.35 | Prompt strongly dominates |

## Canvas Tools

| Tool | Shortcut | Description |
|------|----------|-------------|
| Pen | P | Black strokes, pressure-sensitive (Apple Pencil) |
| Eraser | E | White circles along path |
| Lasso | L | Freeform selection, drag to move, Delete to remove |
| Undo | Ctrl+Z | Up to 20 undo steps |
| Clear | Clear button | Reset canvas to white |

## WSL2 Deployment (LAN Access)

If the backend runs inside WSL2 and must be reachable from other LAN devices:

1. Get the WSL IP:
   ```bash
   hostname -I
   ```

2. Set up Windows port forwarding (run in elevated PowerShell):
   ```powershell
   netsh interface portproxy add v4tov4 listenport=8000 listenaddress=0.0.0.0 connectport=8000 connectaddress=<WSL_IP>
   ```

3. Add a Windows Firewall rule allowing inbound TCP on port 8000.

4. Update `frontend/config.json` to use the Windows host's LAN IP.

## Model Selection

The pipeline supports multiple FLUX.2-klein models. Change via `MODEL_NAME` env var:

| Model | Steps | Guidance | VRAM | License | Sketch Adherence |
|-------|-------|----------|------|---------|-----------------|
| `flux.2-klein-4b` | 4 | 1.0 (baked) | ~8GB | Apache 2.0 | Poor |
| `flux.2-klein-base-4b` | 50 | configurable | ~13GB | Apache 2.0 | Poor |
| `flux.2-klein-9b` | 4 | 1.0 (baked) | ~20GB | Non-commercial | Poor |
| `flux.2-klein-base-9b` | 28 | 5.0 | ~29GB | Non-commercial | **Good** |

The 9B base model with CFG guidance=5.0 and 28 steps is the recommended choice for sketch adherence.

## Known Issues

- **`transformers` must be pinned to `==4.56.1`** — newer versions break the text encoder's FP8 Triton kernels.
- **BFL flux2 package** uses egg name `flux`, not `flux2`. Install with `--no-deps` to avoid their `torch==2.8.0` pin conflict.
- **Seed overflow**: `torch.randint(0, 2**63)` overflows; the code uses `2**31` instead.
- **9B base model requires ~29GB VRAM** (~20GB with FP8 quantization). May not fit on RTX 4090 (24GB) without offloading.

## Linting

```bash
cd backend
ruff check .
mypy . --ignore-missing-imports
```

## License

Private project. The 9B model uses the FLUX Non-Commercial License.
