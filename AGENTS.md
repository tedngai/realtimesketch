# AGENTS.md

## Project Overview

RealTimeSketch is a real-time sketch-to-image rendering webapp. A user draws on an HTML5 canvas, provides a text/style instruction, and the FLUX.2-klein-4B model renders the sketch into a fully realized image via WebSocket communication.

**Key constraint**: The frontend (static HTML/CSS/JS) and backend (Python FastAPI + GPU inference) are designed to run on **separate servers**. Never assume they share a filesystem or origin.

**Always use subagents (Task tool) whenever possible** 

## Repository Structure

```
realtimesketch/
├── backend/
│   ├── server.py          # FastAPI app, WebSocket handler, CORS
│   ├── pipeline.py        # FLUX.2-klein-4B model loading + diffusers image-edit inference
│   ├── config.py          # Backend configuration (env vars, defaults)
│   └── requirements.txt   # Python dependencies
├── frontend/
│   ├── index.html         # Main page
│   ├── config.json        # Frontend config (WebSocket URL, canvas size, etc.)
│   ├── style.css          # Frontend styling
│   ├── app.js             # WebSocket client, UI state, generation logic
│   └── canvas.js          # Drawing engine (pen, eraser, pointer events)
├── PRD.md                 # Product requirements
├── AGENTS.md              # This file
├── progress.xml           # Machine-readable progress tracker
└── README.md              # Setup guide
```

## Working Method

- **Always use subagents (Task tool) whenever possible** — delegate file writing, code research, multi-step operations, and parallel work to subagents. Only handle trivial single-file edits directly.
- Launch multiple subagents in parallel when tasks are independent (e.g., write backend files and frontend files simultaneously).
- Use the `general` subagent type for implementation tasks, `explore` for codebase research.

## Code Style

### Python (backend)
- Python 3.12+ with type hints on all function signatures
- Use `async/await` for all I/O-bound operations
- No comments in code unless explicitly requested
- Line length: 120 characters max
- Use `logging` module, not `print()` (except for uvicorn access logs)
- All configuration via environment variables, never hardcoded values

### JavaScript (frontend)
- ES2020+ (use optional chaining, nullish coalescing, etc.)
- No frameworks, no build step, no npm
- No comments in code unless explicitly requested
- Use `const` by default, `let` only when reassignment is needed, never `var`
- Use template literals for string interpolation
- **DOM references must be cached inside `init()` functions, never at module top level** — the DOM is not available at module parse time. Caching at module scope yields `null` references and silent failures.
- Event listeners use `{ passive: true }` where appropriate (scroll, touch), **except** `pointerdown` and `pointermove` which must call `e.preventDefault()` to block browser scroll/zoom
- Pointer Events only — never use `mousedown/mouseup/mousemove` or `touchstart/touchend/touchmove` directly
- **No duplicate global variable names across script files** — `canvas.js` and `app.js` share the same global scope. Use prefixed names like `canvasConfig` / `appConfig` instead of both declaring `config`. Same rule applies to any other shared identifiers.

### CSS
- No preprocessors, no CSS-in-JS
- CSS custom properties for theming (defined in `:root`)
- Mobile-first responsive: use `@media (min-width: 1024px)` for desktop layout
- No `!important` — fix specificity properly

## Architecture Rules

### Separated Deployment
- Frontend and backend communicate **only** via WebSocket
- Frontend has **zero** knowledge of the backend's filesystem or process state
- Backend has **zero** knowledge of the frontend's hosting mechanism
- WebSocket URL is configured via `frontend/config.json` and overridable via `window.REALTIMESKETCH_CONFIG`
- Backend CORS origins are configurable via `CORS_ORIGINS` env var
- Never import or reference backend code from frontend or vice versa

### WebSocket Protocol
All messages are JSON. Message types:
- Client → Server: `generate` (currently with `image`, `prompt`, `seed`, `ref_strength`, `text_magnitude`, `guidance`)
- Server → Client: `result` (currently with `image`, `timing_ms`, `seed`), `error` (with `message`), `status` (with `state`, `message`)
- Planned next protocol extension: optional per-request `width` and `height`, with the backend returning effective `width` and `height` in `result`

### Model Inference
- The HuggingFace **diffusers** `Flux2KleinPipeline` is the inference backend
- The current model is **`black-forest-labs/FLUX.2-klein-4B`** (distilled, 4-step). It is the current working configuration because it is fast enough for near-realtime interaction.
- The sketch uses **reference image conditioning**, not traditional img2img. The sketch is VAE-encoded into latent reference tokens, which are concatenated with the noisy latents along the sequence dimension.
- The current implementation follows the official diffusers image-edit path directly: `pipe(image=sketch, prompt=prompt, ...)`
- Distilled-model guidance is baked in. **`guidance_scale > 1.0` is ignored** for this model.
- Diffusers does **not** expose `ref_strength` or `text_magnitude`; those request fields are currently accepted by the WebSocket API for compatibility but are not applied by the pipeline.
- **Config defaults**: `DEFAULT_NUM_STEPS=4`, `DEFAULT_GUIDANCE=1.0`, `DEFAULT_REF_STRENGTH=5`, `DEFAULT_TEXT_MAGNITUDE=0.85`
- The backend logs sketch bitmap stats and effective noise/reference token counts during inference for debugging.
- The model stays loaded in GPU memory for the session lifetime

### Latest-Wins Queue
- Only one inference runs at a time on the GPU
- If a new request arrives while inference is in-flight, the current request is marked superseded
- After the current inference completes, its result is discarded if superseded, and the new request begins immediately
- Implementation: use an `asyncio.Lock` plus a `pending_request` variable and a `superseded` flag

## Key Implementation Details

### Apple Pencil Support
- All canvas events use Pointer Events API (`pointerdown`, `pointermove`, `pointerup`)
- Pressure sensitivity: `event.pressure` (0–1) scales stroke width when `event.pointerType === "pen"`
- Palm rejection: ignore `pointerType === "touch"` when a pen pointer is active
- CSS `touch-action: none` on the canvas to prevent scroll/zoom
- `e.preventDefault()` **must** be called on `pointerdown` and `pointermove` handlers to prevent browser scroll/zoom
- Use `getCoalescedEvents()` for higher-fidelity stroke capture where available

### Canvas Tools
Only two tools — no fill, no color, no texture, no layers:
1. **Pen**: black strokes, pressure-sensitive, quadratic curve interpolation, size slider (1–50px)
2. **Eraser**: white strokes (composite operation or white circles), same size slider

### Generation Controls (Frontend)
The current UI uses style buttons only (`realistic`, `anime`, `comic`) and does not expose sketch-strength, prompt-strength, or guidance sliders anymore. For WebSocket compatibility with the current distilled diffusers model, the frontend still sends default values in the request payload:
1. **Sketch Strength** (`ref_strength`) is sent as a fixed compatibility value and ignored by the pipeline
2. **Prompt Strength** (`text_magnitude`) is sent as a fixed compatibility value and ignored by the pipeline
3. **Guidance** (`guidance`) is sent as a fixed compatibility value of `1.0`; values above `1.0` are ignored by the distilled model anyway

### Current Frontend Behavior
- The current preferred backend setup is `black-forest-labs/FLUX.2-klein-4B` with `DEFAULT_NUM_STEPS=4` because it is fast enough for near-realtime interaction.
- The current frontend already uses **style buttons only**: `realistic`, `anime`, `comic`.
- The frontend should build the prompt automatically as:
  `Convert sketch to <style reference>. Stick to the natural proportions of the objects and take only their mutual positioning from the sketch.`
- The sketch canvas should be displayed as a **transparent overlay directly on top of the rendered image** in a single shared stage.
- The sketch should remain visible after generation and should be **slightly auto-faded** so the render remains readable underneath.
- The current visual design is now a fullscreen light sketchbook workspace with floating glass panels, a top-right status cluster, a top-center style rail, a floating primary tool rail, and a collapsible secondary drawer.
- The only drawing tools now exposed are **pen** and **eraser**. Lasso has been removed.
- The clear button currently clears both the sketch canvas and the displayed render metadata/output state.
- The rendered `<img>` element is hidden until an actual result arrives, so the stage does not show a broken image placeholder on first load.
- The visible stage is responsive, but it is still **hard-coded to square** and the actual exported sketch bitmap is still **fixed at 768x768**.
- Because the canvas becomes a transparent overlay, `canvas.js` must preserve backend compatibility by flattening the exported sketch to a white background only at export time.

### Upcoming Dynamic Sizing / Aspect Ratio Phase
- Keep the current preferred backend setup: `black-forest-labs/FLUX.2-klein-4B` with `DEFAULT_NUM_STEPS=4`.
- Keep the current style-button prompt flow and prompt template unchanged.
- Replace the square-only stage with a stage that can fit the **largest rectangle for a selected aspect ratio** inside the available viewport.
- Detect the available browser viewport size dynamically and size the visible artboard to be just smaller than the usable stage area after accounting for floating controls.
- Add an aspect-ratio picker with preset ratios. Recommended starting presets: `1:1`, `4:5`, `3:4`, `16:9`, `9:16`.
- Add a real canvas backing-store resize path in `canvas.js`. The visible stage resizing alone is not enough because the current exported sketch bitmap is still fixed-size.
- Extend the WebSocket `generate` payload with optional `width` and `height` so generation size can track the chosen aspect ratio and fitted stage size.
- Validate and clamp request dimensions on the backend. Do not trust raw browser pixel sizes.
- Snap requested sizes to model-safe multiples, likely `16`, before rendering.
- Add backend limits for max side length and max pixel count so large Retina / desktop viewports do not accidentally request huge renders.
- Prefer a conservative default generation cap around `~1 MP` to `~1.5 MP` for responsiveness, instead of jumping straight to `2048x2048`.
- Have the backend return the effective `width` and `height` in the `result` payload after clamping.
- Suppress resize/orientation thrash from spamming auto-generate while the viewport is changing.
- Preserve the transparent sketch overlay, sketch auto-fade, white-flatten export behavior, and floating workspace UI.

### Dynamic Sizing Implementation Order
1. Add backend support for per-request `width` and `height` with strict validation and clamping.
2. Add frontend aspect-ratio state and a ratio-picker UI.
3. Fit the visible stage to the largest rectangle of the chosen ratio inside the usable viewport.
4. Resize the canvas backing store to match the effective drawing/export size.
5. Send computed `width` and `height` with `generate` requests.
6. Return effective dimensions from the backend so the frontend stays aligned with server-side clamping.
7. Test desktop resize, mobile rotation, auto-generate, history, save, and latency regressions.

### Dynamic Sizing Open Questions
- When the user changes aspect ratio, should the existing sketch be preserved with padding, cleared immediately, or cleared after confirmation?
- Should aspect ratio persist across reloads?
- What max resolution cap is acceptable for this low-latency mode on the current hardware?
- Should there be a minimum quality floor on mobile even when the visible viewport is small?

## Discoveries

### Seed overflow
`torch.randint(0, 2**63, ...)` overflows signed C `long long` in `Generator.manual_seed()`. Use `2**31` instead, and wrap with `int()`.

### FP8 kernel crash with newer transformers
`transformers>=5.x` breaks the Qwen3-4B-FP8 text encoder with `AttributeError: 'NoneType' object has no attribute 'w8a8_fp8_matmul'`. Must pin `transformers==4.56.1`.

### Duplicate global variable names across script files
`let config` declared in both `canvas.js` and `app.js` sharing the same global scope caused a SyntaxError that killed `app.js` entirely. Use prefixed names: `canvasConfig` / `appConfig`.

### DOM refs cached at module parse time are null
DOM refs cached at module top level are null before DOMContentLoaded. Must cache inside `init()` functions.

### Canvas default size 300x150
Canvas element was 300x150 (browser defaults) because `init()` never ran due to SyntaxError. After fixing, also needed CSS `aspect-ratio: 1/1`, `max-width/max-height: 100%`, and `width/height: 100%` on the canvas.

### `:has()` CSS selector browser support
`:has()` CSS selector for output placeholder doesn't work cross-browser. Use a `.hidden` CSS class toggled via JS instead.

### WSL2 networking for LAN access
WSL2 uses internal 172.25.x.x addresses not accessible from LAN. Windows `netsh interface portproxy` needed to forward ports 3000/8000 to WSL2 IP. Also need Windows firewall rule.

### BFL flux2 package egg name
The egg name is `flux` not `flux2` — use `pip install -e git+https://github.com/black-forest-labs/flux2.git#egg=flux --no-deps` to avoid torch version pin conflict (BFL pins `torch==2.8.0` but `2.11.0` works fine).

### Distilled vs base model sketch adherence
The distilled 4-step model follows the text prompt over the sketch. KV scaling helps, but switching to the base model with CFG + higher guidance provides much better sketch adherence at the cost of slower inference.

### CFG empty prompt encoding required
`denoise_cfg` expects `txt` tensor to be `cat([txt_empty, txt_prompt])`, giving effective batch size of 2. The empty prompt encoding **must** be prepended; omitting it causes a tensor size mismatch RuntimeError at inference time.

### Current distilled 4B configuration is the working low-latency setup
The current local configuration uses `black-forest-labs/FLUX.2-klein-4B` with `DEFAULT_NUM_STEPS=4`. This setup is fast enough for near-realtime interaction and is currently preferred over the slower base-model experiments.

### Diffusers pipeline ignores ref_strength and text_magnitude
The official `Flux2KleinPipeline` does not expose custom weighting controls for reference-image strength or text-magnitude scaling. Those fields remain in the client/server protocol, but the current distilled diffusers path does not apply them.

### Blank sketch payload was caused by frontend export, not backend transport
The backend was correctly receiving the client payload, but the frontend `exportJPEG()` path briefly returned a blank white image instead of the live canvas bitmap. That caused `non_white_pixels=0` on the server and made it appear that the model ignored the sketch. Export now uses the live canvas bitmap correctly.

### Distilled-model warning is expected with guidance above 1.0
The warning `Guidance scale 5.0 is ignored for step-wise distilled models.` is expected when the frontend sends values above `1.0` while the backend is running `FLUX.2-klein-4B`.

### KV scaling presets from community
ComfyUI-Flux2Klein-Enhancer validated the KV scaling approach with empirically-tested presets: PRESERVE (ref=1.5, text=0.85), SUBTLE (ref=1.2, text=1.0), BALANCED (ref=1.0, text=1.1), FOLLOW (ref=0.7, text=1.2), FORCE (ref=0.3, text=1.35).

### True aspect-ratio support requires backend changes
The current visible stage already responds to viewport size, but true aspect-ratio-aware generation is not frontend-only. The drawing/export bitmap is still fixed at `768x768`, the frontend does not send `width` or `height`, and the backend still renders at fixed `IMAGE_WIDTH` / `IMAGE_HEIGHT` from config.

### FLUX.2 klein sizing notes for the next phase
Diffusers `Flux2KleinPipeline` already supports `width` and `height`, and the model docs describe `1024x1024` as the default best-results size. The current pipeline code also shows model-friendly rounding behavior: latent/token math is based on `/16`, and the condition image path already rounds to safe multiples and caps condition-image area around `~1 MP`.

## Commands

### Run backend
```bash
cd backend
source .venv/bin/activate
python server.py
```
Default: `0.0.0.0:8000`

### Serve frontend (development)
```bash
cd frontend
python -m http.server 3000
```
Any static file server works — the frontend has no server-side logic.

### Run frontend (production)
Serve `frontend/` via nginx, Caddy, S3, GitHub Pages, etc. Update `config.json` to point `wsUrl` at the backend server.

### WSL2 deployment (LAN access from Windows host)
If the backend runs inside WSL2 and must be reachable from other devices on the LAN, Windows portproxy is required since WSL2 uses a virtual NIC:
```powershell
netsh interface portproxy add v4tov4 listenport=8000 listenaddress=0.0.0.0 connectport=8000 connectaddress=$(wsl hostname -I)
```
Also ensure the Windows Firewall allows inbound TCP on port 8000.

## Dependencies

### Backend
```
fastapi>=0.104
uvicorn[standard]>=0.24
websockets>=12.0
torch>=2.6
torchvision
einops>=0.8.1
transformers==4.56.1
safetensors>=0.4.5
accelerate>=1.12
Pillow>=10.0
sentencepiece
diffusers>=0.37
```

**Critical**: `transformers` must be pinned to `==4.56.1`. Newer versions break the FP8 Triton kernels used in the text encoder.
**Note**: The 9B base model requires ~29GB VRAM (~20GB with FP8). It uses the 8B Qwen3 text encoder, not the 4B-FP8.

### Frontend
None. Zero dependencies.

## Linting / Type Checking

### Backend
```bash
cd backend
ruff check .
mypy . --ignore-missing-imports
```

### Frontend
No linter configured (vanilla JS, no build step). Follow the style rules above manually.

## Progress Tracking

Progress is tracked in `progress.xml` at the repository root. After completing any task, update the corresponding `<task>` element's `status` attribute from `pending` to `in_progress` to `completed`. Add `notes` elements for any blockers or decisions.

## Pre-commit Checklist

Before considering any task complete:
1. Backend: `ruff check .` passes, `mypy . --ignore-missing-imports` passes
2. Frontend: no console errors in browser dev tools
3. WebSocket messages conform to the protocol defined in PRD.md
4. No hardcoded localhost URLs — all configurable via config.json or env vars
5. Canvas uses Pointer Events exclusively, never mouse/touch events directly
6. `progress.xml` updated to reflect the current state
7. DOM refs are cached inside `init()`, never at module scope
8. No duplicate global variable names across `canvas.js` and `app.js`
