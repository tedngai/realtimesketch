let CANVAS_EL = null;
let SIZE_SLIDER = null;
let SIZE_VALUE = null;
let UNDO_BTN = null;
let TOOL_BTNS = null;

let canvasConfig = {
  canvasSize: 768,
  maxUndoSteps: 20,
  jpegQuality: 0.75,
};

let ctx = null;
let currentTool = "pen";
let penSize = 8;
let isDrawing = false;
let lastPoint = null;
let penActive = false;
let activePenIds = new Set();
let undoStack = [];

function canvasLoadConfig() {
  return fetch("config.json")
    .then((r) => r.json())
    .then((base) => {
      const override = window.REALTIMESKETCH_CONFIG;
      if (override && typeof override === "object") {
        canvasConfig = { ...base, ...override };
      } else {
        canvasConfig = { ...canvasConfig, ...base };
      }
    })
    .catch(() => {});
}

function cacheDomRefs() {
  CANVAS_EL = document.getElementById("sketch-canvas");
  SIZE_SLIDER = document.getElementById("size-slider");
  SIZE_VALUE = document.getElementById("size-value");
  UNDO_BTN = document.getElementById("undo-btn");
  TOOL_BTNS = document.querySelectorAll(".rail-btn[data-tool]");
}

function initCanvas() {
  const size = canvasConfig.canvasSize;
  CANVAS_EL.width = size;
  CANVAS_EL.height = size;
  CANVAS_EL.style.touchAction = "none";
  ctx = CANVAS_EL.getContext("2d");
  ctx.clearRect(0, 0, size, size);
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  undoStack = [];
}

function resizeBackingStore(width, height) {
  CANVAS_EL.width = width;
  CANVAS_EL.height = height;
  ctx = CANVAS_EL.getContext("2d");
  ctx.clearRect(0, 0, width, height);
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  undoStack = [];
}

function pushUndo() {
  const snapshot = ctx.getImageData(0, 0, CANVAS_EL.width, CANVAS_EL.height);
  undoStack.push(snapshot);
  if (undoStack.length > canvasConfig.maxUndoSteps) {
    undoStack.shift();
  }
}

function getPointerPos(e) {
  const rect = CANVAS_EL.getBoundingClientRect();
  const scaleX = CANVAS_EL.width / rect.width;
  const scaleY = CANVAS_EL.height / rect.height;
  return {
    x: (e.clientX - rect.left) * scaleX,
    y: (e.clientY - rect.top) * scaleY,
  };
}

function getEffectiveWidth(e) {
  if (currentTool === "pen" && e.pointerType === "pen" && e.pressure > 0) {
    return penSize * (0.3 + 0.7 * e.pressure);
  }
  return penSize;
}

function drawSegment(from, to, width) {
  ctx.lineWidth = width;
  ctx.beginPath();
  ctx.moveTo(from.x, from.y);
  const midX = (from.x + to.x) / 2;
  const midY = (from.y + to.y) / 2;
  ctx.quadraticCurveTo(from.x, from.y, midX, midY);
  ctx.stroke();
}

function drawEraserSegment(from, to, width) {
  ctx.save();
  ctx.globalCompositeOperation = "destination-out";
  const dist = Math.hypot(to.x - from.x, to.y - from.y);
  const steps = Math.max(1, Math.ceil(dist / (width * 0.25)));
  for (let i = 0; i <= steps; i++) {
    const t = i / steps;
    const x = from.x + (to.x - from.x) * t;
    const y = from.y + (to.y - from.y) * t;
    ctx.beginPath();
    ctx.arc(x, y, width / 2, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.restore();
}

function setCanvasFaded(faded) {
  if (faded) {
    CANVAS_EL.classList.add("canvas-faded");
  } else {
    CANVAS_EL.classList.remove("canvas-faded");
  }
}

function onPointerDown(e) {
  e.preventDefault();
  if (e.pointerType === "touch" && penActive) {
    return;
  }

  if (CANVAS_EL.classList.contains("canvas-faded")) {
    setCanvasFaded(false);
  }

  if (e.pointerType === "pen") {
    activePenIds.add(e.pointerId);
    penActive = true;
  }

  isDrawing = true;
  pushUndo();
  const pos = getPointerPos(e);

  if (currentTool === "pen") {
    const w = getEffectiveWidth(e);
    ctx.strokeStyle = "#000000";
    ctx.fillStyle = "#000000";
    ctx.lineWidth = w;
    ctx.beginPath();
    ctx.arc(pos.x, pos.y, w / 2, 0, Math.PI * 2);
    ctx.fill();
  } else if (currentTool === "eraser") {
    ctx.save();
    ctx.globalCompositeOperation = "destination-out";
    ctx.beginPath();
    ctx.arc(pos.x, pos.y, penSize / 2, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  lastPoint = pos;
  CANVAS_EL.setPointerCapture(e.pointerId);
}

function onPointerMove(e) {
  e.preventDefault();
  if (e.pointerType === "touch" && penActive) {
    return;
  }

  if (!isDrawing) return;

  const pos = getPointerPos(e);

  if (currentTool === "pen") {
    const w = getEffectiveWidth(e);
    ctx.strokeStyle = "#000000";
    drawSegment(lastPoint, pos, w);
  } else if (currentTool === "eraser") {
    drawEraserSegment(lastPoint, pos, penSize);
  }

  lastPoint = pos;
}

function onPointerUp(e) {
  if (e.pointerType === "pen") {
    activePenIds.delete(e.pointerId);
    if (activePenIds.size === 0) {
      penActive = false;
    }
  }

  if (!isDrawing) return;
  isDrawing = false;
  lastPoint = null;

  if (typeof window.SketchCanvas?.onStrokeEnd === "function") {
    window.SketchCanvas.onStrokeEnd();
  }
}

function onPointerCancel(e) {
  if (e.pointerType === "pen") {
    activePenIds.delete(e.pointerId);
    if (activePenIds.size === 0) {
      penActive = false;
    }
  }

  isDrawing = false;
  lastPoint = null;
}

function setTool(toolName) {
  if (!["pen", "eraser"].includes(toolName)) return;

  currentTool = toolName;

  TOOL_BTNS.forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tool === toolName);
  });

  CANVAS_EL.style.cursor = toolName === "eraser" ? "crosshair" : "crosshair";
}

function clearCanvas() {
  pushUndo();
  ctx.clearRect(0, 0, CANVAS_EL.width, CANVAS_EL.height);
}

function undo() {
  if (undoStack.length === 0) return;
  const snapshot = undoStack.pop();
  ctx.putImageData(snapshot, 0, 0);
}

function getBitmapStats() {
  const imageData = ctx.getImageData(0, 0, CANVAS_EL.width, CANVAS_EL.height).data;
  let nonWhitePixels = 0;
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;

  for (let y = 0; y < CANVAS_EL.height; y++) {
    for (let x = 0; x < CANVAS_EL.width; x++) {
      const index = (y * CANVAS_EL.width + x) * 4;
      const a = imageData[index + 3];
      if (a > 10) {
        nonWhitePixels += 1;
        if (x < minX) minX = x;
        if (y < minY) minY = y;
        if (x > maxX) maxX = x;
        if (y > maxY) maxY = y;
      }
    }
  }

  return {
    width: CANVAS_EL.width,
    height: CANVAS_EL.height,
    nonWhitePixels,
    bbox: nonWhitePixels > 0 ? { minX, minY, maxX, maxY } : null,
  };
}

function exportJPEG() {
  const tempCanvas = document.createElement("canvas");
  tempCanvas.width = CANVAS_EL.width;
  tempCanvas.height = CANVAS_EL.height;
  const tempCtx = tempCanvas.getContext("2d");
  tempCtx.fillStyle = "#ffffff";
  tempCtx.fillRect(0, 0, tempCanvas.width, tempCanvas.height);
  tempCtx.drawImage(CANVAS_EL, 0, 0);
  return tempCanvas.toDataURL("image/jpeg", canvasConfig.jpegQuality);
}

function getTool() {
  return currentTool;
}

function getPenSize() {
  return penSize;
}

function setupToolButtons() {
  TOOL_BTNS.forEach((btn) => {
    btn.addEventListener("click", () => {
      setTool(btn.dataset.tool);
    });
  });
}

function setupSizeSlider() {
  SIZE_SLIDER.addEventListener("input", () => {
    penSize = parseInt(SIZE_SLIDER.value, 10);
    SIZE_VALUE.textContent = penSize;
  });
}

function setupButtons() {
  UNDO_BTN.addEventListener("click", undo);
}

function setupKeyboard() {
  document.addEventListener("keydown", (e) => {
    if (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA") return;

    if ((e.ctrlKey || e.metaKey) && e.key === "z") {
      e.preventDefault();
      undo();
      return;
    }

    if (!e.ctrlKey && !e.metaKey && !e.altKey) {
      switch (e.key.toLowerCase()) {
        case "p":
          setTool("pen");
          break;
        case "e":
          setTool("eraser");
          break;
      }
    }
  });
}

function setupPointerEvents() {
  CANVAS_EL.addEventListener("pointerdown", onPointerDown, { passive: false });
  CANVAS_EL.addEventListener("pointermove", onPointerMove, { passive: false });
  CANVAS_EL.addEventListener("pointerup", onPointerUp, { passive: false });
  CANVAS_EL.addEventListener("pointercancel", onPointerCancel, { passive: false });
}

function canvasInit() {
  return canvasLoadConfig().then(() => {
    cacheDomRefs();
    initCanvas();
    setupPointerEvents();
    setupToolButtons();
    setupSizeSlider();
    setupButtons();
    setupKeyboard();
    setTool("pen");
  });
}

window.SketchCanvas = {
  init: canvasInit,
  exportJPEG,
  getBitmapStats,
  onStrokeEnd: null,
  setTool,
  clearCanvas,
  undo,
  getTool,
  getPenSize,
  setCanvasFaded,
  resizeBackingStore,
  getWidth: () => CANVAS_EL.width,
  getHeight: () => CANVAS_EL.height,
};
