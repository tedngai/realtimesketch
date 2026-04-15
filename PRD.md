# PRD: Real-Time Sketch Renderer

## 1. Product Overview

### 1.1 Name
**RealTimeSketch** — A real-time sketch-to-image rendering webapp powered by FLUX.2-klein-base-9B.

### 1.2 Purpose
Provide a minimal, focused drawing tool where a user sketches with a pen on a canvas, provides a simple text prompt, and the FLUX.2-klein-base-9B model renders the sketch into a fully realized image via WebSocket communication. The tool is designed for use on a local network and must support Apple Pencil on iPad.

### 1.3 Scope
- **In scope**: Pen drawing, eraser, lasso selection, pen size control, text prompt input, sketch strength / prompt strength sliders, real-time generation via WebSocket, separate frontend/backend deployment, Apple Pencil support, download of results.
- **Out of scope**: Fill tools, texture brushes, color pickers, layers, image upload as reference (beyond the live canvas), user accounts, authentication, persistence, collaborative editing, mobile phone layout (tablet+desktop only).

---

## 2. Architecture

### 2.1 Separated Deployment Model

The frontend and backend **must** be deployable on different servers. This is a hard requirement.

```
┌─────────────────────────┐         ┌──────────────────────────────────────┐
│  Frontend Server (A)    │         │  Inference Server (B)                │
│  Serves static HTML/CSS/│  WS     │  GPU machine (RTX 4090 / H100)      │
│  JS via any static host │◄───────►│  FastAPI + FLUX.2-klein-base-9B     │
│  (nginx, Caddy, S3,     │         │  WebSocket endpoint                  │
│   GitHub Pages, etc.)   │         │                                      │
└─────────────────────────┘         └──────────────────────────────────────┘
```

### 2.2 Consequences of Separated Deployment

| Concern | Solution |
|---------|----------|
| WebSocket origin mismatch | Backend must configure CORS to allow the frontend's origin |
| WebSocket URL discovery | Frontend reads `WS_URL` from a config object; defaults to `ws://localhost:8000/ws` but overridable via `window.REALTIMESKETCH_CONFIG` or a `config.json` fetch |
| No shared filesystem | All data flows over WebSocket (base64-encoded images) |
| Static hosting flexibility | Frontend has zero server-side dependencies — pure static files |
| HTTPS on frontend, WS on backend | Frontend must use `wss://` if backend is behind TLS termination; the config mechanism handles this |

### 2.3 Component Overview

```
realtimesketch/
├── backend/
│   ├── server.py              # FastAPI app, WebSocket handler, CORS
│   ├── pipeline.py            # Model loading + I2I inference wrapper
│   ├── config.py              # Backend config (host, port, CORS origins)
│   └── requirements.txt       # Python dependencies
├── frontend/
│   ├── index.html             # Main page layout
│   ├── config.json            # WebSocket URL + settings (deployed per-environment)
│   ├── style.css              # Dark theme, responsive
│   ├── app.js                 # WebSocket client, UI state, generation triggers
│   └── canvas.js              # Drawing engine (pen, eraser, lasso, pointer events)
├── PRD.md                     # This file
├── AGENTS.md                  # AI agent instructions
├── progress.xml               # Machine-readable progress tracker
└── README.md                  # Setup and deployment guide
```

---

## 3. Backend Requirements

### 3.1 Technology Stack
- Python 3.12+
- FastAPI + uvicorn
- WebSocket (via FastAPI's native WebSocket support)
- FLUX.2-klein-base-9B via the BFL official repo (`black-forest-labs/flux2`)
- PyTorch with CUDA
- `transformers==4.56.1` (pinned — newer versions break the Qwen3 text encoder's FP8 kernels)

### 3.2 Model Loading
- Load FLUX.2-klein-base-9B at startup (one-time, ~10–15s)
- Components loaded: text encoder (Qwen3-8B), flow transformer (Klein9BParams), autoencoder
- All models set to `eval()` mode and remain in GPU memory for the session lifetime
- Model name configurable via environment variable `MODEL_NAME` (default: `flux.2-klein-base-9b`)
- The pipeline code also supports distilled models (flux.2-klein-9b, flux.2-klein-4b) via the `guidance_distilled` flag

### 3.3 Inference Pipeline
The backend wraps the BFL repo's reference-image conditioning pipeline with KV scaling and CFG:

1. Receive base64-encoded JPEG sketch + text prompt + parameters via WebSocket
2. Decode base64 → PIL.Image
3. Encode sketch as reference image tokens via `encode_image_refs(ae, [sketch])`
4. Encode text prompt via the Qwen3-8B text encoder
5. **KV scaling**: scale reference tokens by `ref_strength`, scale text conditioning by `text_magnitude`
6. **CFG preparation**: for `denoise_cfg`, encode empty string AND the prompt, concatenate along batch dim as `[txt_empty, txt_prompt]` (empty prompt is required for CFG)
7. Generate noise tensor (seeded for reproducibility)
8. Denoise in 28 steps with CFG guidance=5.0 (base 9B model defaults)
9. Decode latent → PIL.Image via autoencoder
10. Encode result → base64 JPEG
11. Send back via WebSocket

**Parameters exposed to frontend:**
| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `image` | base64 string | (required) | The sketch canvas as JPEG |
| `prompt` | string | "" | Text prompt guiding the rendering |
| `seed` | integer | random | Seed for reproducibility |
| `ref_strength` | float | 1.5 | Scaling factor for reference (sketch) tokens — higher values make the output follow the sketch more closely (range: 0.5–2.0) |
| `text_magnitude` | float | 0.85 | Scaling factor for text conditioning — higher values give the prompt more influence (range: 0.5–1.5) |
| `guidance` | float | 5.0 | CFG guidance scale — higher values increase prompt adherence at the cost of diversity (range: 1.0–10.0) |

### 3.4 Request Queue with Latest-Wins
- GPU inference is serial (single GPU)
- When a new request arrives while inference is in-flight:
  1. Mark the current in-flight request as superseded
  2. Store the new request as pending
  3. When current inference completes, discard its result if superseded
  4. Immediately start processing the pending request
- This ensures the user always sees results from their most recent sketch, not stale ones

### 3.5 WebSocket Protocol

**Client → Server:**
```json
{
  "type": "generate",
  "image": "data:image/jpeg;base64,/9j/4AAQ...",
  "prompt": "a photorealistic mountain landscape at golden hour",
  "seed": 42,
  "ref_strength": 1.5,
  "text_magnitude": 0.85,
  "guidance": 5.0
}
```

**Server → Client:**
```json
{
  "type": "result",
  "image": "data:image/jpeg;base64,/9j/4AAQ...",
  "timing_ms": 8500,
  "seed": 42
}
```

**Server → Client (error):**
```json
{
  "type": "error",
  "message": "Inference failed: ..."
}
```

**Server → Client (status):**
```json
{
  "type": "status",
  "state": "idle" | "generating" | "model_loading",
  "message": "Model loaded, ready"
}
```

### 3.6 CORS Configuration
- Backend must set CORS headers to allow requests from the frontend's origin
- Configurable via `CORS_ORIGINS` environment variable (comma-separated list)
- Default: `["*"]` for local network use
- WebSocket connections are not subject to CORS, but the HTTP upgrade request is; FastAPI's CORS middleware handles this

### 3.7 Configuration
All backend configuration via environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `HOST` | `0.0.0.0` | Listen address |
| `PORT` | `8000` | Listen port |
| `MODEL_NAME` | `flux.2-klein-base-9b` | BFL model identifier |
| `DEFAULT_NUM_STEPS` | `28` | Number of denoising steps |
| `DEFAULT_GUIDANCE` | `5.0` | Default CFG guidance scale |
| `DEFAULT_REF_STRENGTH` | `1.5` | Default reference token scaling |
| `DEFAULT_TEXT_MAGNITUDE` | `0.85` | Default text conditioning scaling |
| `CORS_ORIGINS` | `*` | Allowed origins for CORS |
| `IMAGE_WIDTH` | `768` | Output image width |
| `IMAGE_HEIGHT` | `768` | Output image height |
| `JPEG_QUALITY` | `75` | JPEG quality for response images (0–100) |
| `MAX_PAYLOAD_MB` | `10` | Maximum WebSocket message size in MB |

### 3.8 WSL2 Deployment Notes
When running the backend inside WSL2 and accessing it from the Windows host or other LAN devices:
- WSL2 uses a virtual network adapter; the backend's `0.0.0.0` bind is not automatically accessible from the Windows LAN
- **Port forwarding is required**: run `netsh interface portproxy add v4tov4 listenport=8000 listenaddress=0.0.0.0 connectport=8000 connectaddress=<WSL_IP>` from an elevated Windows command prompt
- Obtain the WSL IP via `hostname -I` inside WSL2
- Also ensure the Windows Firewall allows inbound connections on port 8000
- Alternatively, use `localhost` from the Windows host directly (WSL2 mirrors localhost by default), but other LAN devices still need the portproxy

---

## 4. Frontend Requirements

### 4.1 Technology Stack
- Vanilla HTML5 + CSS3 + JavaScript (ES2020+)
- Zero build step, zero npm dependencies
- Must work as purely static files served by any HTTP server

### 4.2 Browser Support
- Safari on iPadOS 16+ (primary target for Apple Pencil use)
- Chrome/Edge on desktop (secondary)
- Firefox on desktop (best-effort)

### 4.3 Layout
The UI is a two-panel layout: sketch canvas on the left, generated output on the right.

```
┌─────────────────────────────────────────────────────┐
│  Prompt: [________________________________]  [⚙]    │
├────────────────────────────┬────────────────────────┤
│                            │                        │
│      Sketch Canvas         │    Generated Output    │
│      (768×768)             │    (768×768)           │
│                            │                        │
│                            │                        │
├────────────────────────────┴────────────────────────┤
│  🖊Pen  🧹Eraser  ✂Lasso │ Size: ═══●═══ │ [Clear]│
│  Sketch: ═══●═══  Prompt: ═══●═══                  │
│  [Undo]  Auto: ON  [Generate]  │ 8.5s  Seed:[__]   │
├─────────────────────────────────────────────────────┤
│  Recent: [thumb1] [thumb2] [thumb3] [thumb4] [thumb5]│
└─────────────────────────────────────────────────────┘
```

- Responsive: on narrow screens (<1024px), stack vertically (canvas on top, output below)
- Dark theme by default
- No scroll on the main viewport — everything fits in the viewport

### 4.4 Canvas Tools

#### Pen
- Draws black strokes on white canvas
- Uses quadratic curve interpolation between pointer events for smooth strokes
- **Pressure-sensitive**: stroke width varies with Apple Pencil pressure (if `event.pressure > 0` and `event.pointerType === "pen"`)
- Base width controlled by the size slider (1–50px)
- Effective width = `baseWidth * (0.3 + 0.7 * pressure)` when pressure data is available
- Falls back to constant width for mouse/touch input

#### Eraser
- Paints white circles along the pointer path
- Uses the same size slider as the pen
- No pressure sensitivity needed

#### Lasso
- Freeform selection tool
- Click-drag draws a closed freehand path around a region
- Visual: dashed "marching ants" outline (animated)
- Selected region can be:
  - **Dragged** to move (click inside selection + drag)
  - **Deleted** (Backspace/Delete key while selected)
- Click outside the selection to deselect
- Implementation: use a secondary off-screen canvas for the selection mask

#### Clear
- Resets the entire canvas to white
- Confirmation not required (undo is available)

#### Undo
- Maintains a stack of canvas snapshots (ImageData), max 20 entries
- Snapshot taken on each `pointerdown` (before the stroke begins)
- Ctrl+Z keyboard shortcut also triggers undo

### 4.5 Inference Parameter Sliders

Three sliders control how the model interprets the sketch and prompt:

| Slider | Parameter | Range | Default | Step | Description |
|--------|-----------|-------|---------|------|-------------|
| Sketch Strength | `ref_strength` | 0.5–2.0 | 1.5 | 0.1 | How strongly the output follows the sketch. Higher = more faithful to the sketch layout. |
| Prompt Strength | `text_magnitude` | 0.5–1.5 | 0.85 | 0.05 | How strongly the text prompt influences the output. Higher = more prompt adherence. |
| Guidance | `guidance` | 1.0–10.0 | 5.0 | 0.5 | CFG guidance scale. Higher = more prompt adherence at the cost of diversity. |

- All three values are sent with each `generate` WebSocket message
- If Guidance is not provided, the backend defaults to `DEFAULT_GUIDANCE` (5.0)
- Sliders are displayed in the toolbar area below the canvas tools
- Current value is shown next to each slider label

### 4.6 Apple Pencil / Pointer Events
- All canvas interactions use **Pointer Events** (`pointerdown`, `pointermove`, `pointerup`)
- **Palm rejection**: ignore `pointerType === "touch"` when a `"pen"` pointer is active
- **`touch-action: none`** CSS on the canvas element to prevent browser scroll/zoom
- Hover cursor: show a circle outline at the pointer position matching the current tool size (desktop only — no hover on iPad, so skip)
- Use `getCoalescedEvents()` where available for higher-fidelity stroke capture

### 4.7 Configuration
Frontend reads configuration from a `config.json` file served alongside the static files:

```json
{
  "wsUrl": "ws://localhost:8000/ws",
  "canvasSize": 768,
  "autoGenerateDelay": 500,
  "maxUndoSteps": 20,
  "defaultPrompt": "",
  "defaultRefStrength": 1.5,
  "defaultTextMagnitude": 0.85,
  "jpegQuality": 0.75
}
```

**Override mechanism**: if `window.REALTIMESKETCH_CONFIG` is defined (e.g., via a `<script>` tag injected by the hosting server), it deep-merges over `config.json`. This allows per-environment configuration without rebuilding.

### 4.8 Generation Flow
1. User draws on canvas (pen/eraser/lasso actions)
2. After each stroke completes (`pointerup`), start a debounce timer (500ms default)
3. If another stroke occurs before the timer fires, reset the timer
4. When the timer fires (or user clicks "Generate"):
   a. Export canvas as JPEG at configured quality
   b. Resize to the model's expected input size (768×768)
   c. Read current slider values (`ref_strength`, `text_magnitude`)
   d. Send WebSocket message with `{type: "generate", image: base64, prompt: string, seed: number, ref_strength: float, text_magnitude: float}`
5. Show "generating" indicator (pulsing border on output panel)
6. When result arrives, display the generated image
7. Store result in recent history strip (max 5 thumbnails)

### 4.9 Output Display
- Full-size generated image displayed in the right panel
- "Generating..." state: subtle pulsing border animation
- Download button: saves the current generated image as PNG
- Seed display: shows the seed used for the current result (user can re-enter for reproducibility)
- Timing display: shows inference time in milliseconds

### 4.10 Recent History
- Thumbnail strip below the main panels (max 5 items)
- Each thumbnail is clickable — clicking loads it into the main output display
- Newest items appear on the left
- No persistence across page reloads

### 4.11 Prompt Presets
- 4 small buttons below the prompt field with common style presets:
  - "Photorealistic" → `"a photorealistic photograph of"`
  - "Oil painting" → `"an oil painting of"`
  - "Watercolor" → `"a watercolor painting of"`
  - "Pencil sketch" → `"a detailed pencil sketch of"`
- Clicking a preset prepends the style to the current prompt (or replaces if a preset was already prepended)

---

## 5. Performance Requirements

### 5.1 Target Latency
| Metric | RTX 4090 | H100 (expected) |
|--------|----------|-----------------|
| Model load (one-time) | < 15s | < 10s |
| Inference (28 steps, 768×768) | ~8–15s | ~3–6s |
| Network round-trip (LAN) | < 50ms | < 50ms |
| Canvas encode + decode | < 30ms | < 30ms |
| **Total user-perceived latency (768×768)** | **~8–16s** | **~3–7s** |

### 5.2 Resource Usage
| Resource | Target |
|----------|--------|
| GPU VRAM | ~29GB (model weights + inference buffers, ~20GB with FP8) |
| System RAM | ~8GB (Python process overhead) |
| Frontend payload | < 100KB total (no frameworks) |
| WebSocket message size | < 500KB per direction (768×768 JPEG at 75%) |

---

## 6. Error Handling

### 6.1 Backend
- If model fails to load: log error, set status to `model_loading` or `error`, reject generation requests with error message
- If inference fails: return `{"type": "error", "message": "..."}`, do not crash the server
- If WebSocket disconnects: clean up resources, log
- If request payload exceeds `MAX_PAYLOAD_MB`: close WebSocket with error code

### 6.2 Frontend
- WebSocket auto-reconnect with exponential backoff (1s, 2s, 4s, 8s, max 30s)
- Show connection status indicator (green = connected, red = disconnected)
- If generation times out (no response in 30s): show error message, reset generating state
- If browser doesn't support Pointer Events: show a banner suggesting a modern browser

---

## 7. Security Considerations

- No user authentication (local network tool)
- CORS origins configurable to restrict access
- No file system access from frontend
- Backend only accepts JPEG images via WebSocket
- No persistence of user data or generated images on the server
- Content filtering is the model's built-in safety training; no additional server-side filter is implemented

---

## 8. Testing Strategy

### 8.1 Backend
- Unit test: `pipeline.py` — verify model loads, verify inference produces a valid PIL Image
- Integration test: WebSocket client sends a sketch + prompt + parameters, verifies response format and image validity
- Performance test: measure inference latency over 10 consecutive requests at 768×768 and 1024×1024

### 8.2 Frontend
- Manual testing on iPad with Apple Pencil (primary)
- Manual testing on Chrome desktop with mouse
- Verify Pointer Events produce correct canvas output
- Verify WebSocket reconnection after backend restart
- Verify config.json and window.REALTIMESKETCH_CONFIG override behavior
- Verify slider values are correctly included in `generate` messages
