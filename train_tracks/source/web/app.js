"use strict";

const $ = (id) => document.getElementById(id);
const directions = {
  N: [-1, 0, 2], E: [0, 1, 1], S: [1, 0, 8], W: [0, -1, 4],
};
const bits = {N: 2, E: 1, S: 8, W: 4};
const levels = {beginner: "Beginner", easy: "Easy", medium: "Medium", hard: "Hard", expert: "Expert"};
const statusText = {
  solved: "Đã tìm được nghiệm hợp lệ.",
  unsatisfiable: "Đề không có nghiệm.",
  limit: "Đã chạm giới hạn tìm kiếm.",
};
const tile = 68;
const margin = 62;
const maxJsonBytes = 512_000;
const canvas = $("grid");
const ctx = canvas.getContext("2d");
const number = new Intl.NumberFormat("vi-VN", {maximumFractionDigits: 2});
let cases = [];
let current;
let mode = "play";
let createMode = "manual";
let manualDraft;
let autoDraft;
let selected = new Set();
let result;
let frameIndex = 0;
let timer;
let boardWidth;
let boardHeight;

function notify(message = "", tone = "") {
  $("status").textContent = message;
  $("status").dataset.tone = tone;
}

async function api(url, payload) {
  const body = payload === undefined ? undefined : JSON.stringify(payload);
  if (body && new TextEncoder().encode(body).length > maxJsonBytes) {
    throw new Error("Dữ liệu JSON vượt quá dung lượng web hỗ trợ.");
  }
  const response = await fetch(url, payload === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json"}, body,
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Không đọc được phản hồi.");
  return data;
}

async function withButton(button, message, action) {
  button.disabled = true;
  notify(message);
  try {
    await action();
  } catch (error) {
    notify(error.message, "error");
  } finally {
    button.disabled = false;
  }
}

function inBoard(p, [row, col]) {
  return row >= 0 && col >= 0 && row < p.height && col < p.width;
}

function adjacent([row, col], side) {
  const [dr, dc] = directions[side];
  return [row + dr, col + dc];
}

function keyOf(a, b) {
  const forward = a[0] < b[0] || (a[0] === b[0] && a[1] < b[1]);
  return (forward ? [a, b] : [b, a]).flat().join(",");
}

function ends(p) {
  return [["A", p.entrance], ["B", p.exit]].map(([label, gate]) => {
    const cell = [gate.row, gate.col];
    const other = adjacent(cell, gate.side);
    return {label, cell, other, side: gate.side, key: keyOf(cell, other)};
  });
}

function edgesOf(p) {
  const endpoints = ends(p);
  const internal = [];
  const fixed = new Map(endpoints.map(({key}) => [key, 1]));
  for (let r = 0; r < p.height; r += 1) {
    for (let c = 0; c < p.width; c += 1) {
      const cell = [r, c];
      for (const [side, [, , bit]] of Object.entries(directions)) {
        const other = adjacent(cell, side);
        if (!inBoard(p, other)) continue;
        const key = keyOf(cell, other);
        if (side === "E" || side === "S") internal.push({cell, other, key, side});
        const mask = p.givens[r][c];
        if (mask !== null) fixed.set(key, Number(Boolean(mask & bit)));
      }
    }
  }
  return {internal, endpoints, fixed};
}

function shownCase() {
  if (mode === "create") return (createMode === "manual" ? manualDraft : autoDraft) || current;
  return current;
}

function currentDraft() {
  const draft = createMode === "manual" ? manualDraft : autoDraft;
  if (!draft) throw new Error("Hãy sinh đề trước.");
  return draft;
}

function center([row, col]) {
  return [margin + tile * (col + 0.5), margin + tile * (row + 0.5)];
}

function label(text, x, y, color = "#304763", size = 16) {
  ctx.fillStyle = color;
  ctx.font = `700 ${size}px system-ui, sans-serif`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(text, x, y);
}

function segment(x1, y1, x2, y2, color, width, dashed = false) {
  ctx.beginPath();
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.lineCap = "round";
  ctx.setLineDash(dashed ? [3, 5] : []);
  ctx.moveTo(x1, y1);
  ctx.lineTo(x2, y2);
  ctx.stroke();
  ctx.setLineDash([]);
}

function halfTrack(cell, other, color) {
  const [x, y] = center(cell);
  const [tx, ty] = center(other);
  segment(x, y, (x + tx) / 2, (y + ty) / 2, color, 6);
}

function drawBoard() {
  if (!current) return;
  const p = shownCase().input;
  const {endpoints, internal, fixed} = edgesOf(p);
  ctx.clearRect(0, 0, boardWidth, boardHeight);
  for (let r = 0; r < p.height; r += 1) {
    for (let c = 0; c < p.width; c += 1) {
      const x = margin + c * tile;
      const y = margin + r * tile;
      ctx.fillStyle = p.givens[r][c] === null ? ((r + c) % 2 ? "#f5f8fe" : "#ffffff") : "#deeaff";
      ctx.fillRect(x, y, tile, tile);
      ctx.strokeStyle = "#cfdbed";
      ctx.lineWidth = 1;
      ctx.strokeRect(x, y, tile, tile);
    }
  }
  ctx.strokeStyle = "#6984ac";
  ctx.lineWidth = 2;
  ctx.strokeRect(margin, margin, p.width * tile, p.height * tile);
  p.column_counts.forEach((value, c) => {
    const shift = endpoints.some((gate) => gate.side === "N" && gate.cell[1] === c) ? -15 : 0;
    label(value, center([0, c])[0] + shift, margin - 16);
  });
  p.row_counts.forEach((value, r) => {
    const shift = endpoints.some((gate) => gate.side === "E" && gate.cell[0] === r) ? -13 : 0;
    label(value, margin + p.width * tile + 17, center([r, 0])[1] + shift);
  });

  const frame = mode === "solve" && result ? result.frames[frameIndex] : null;
  const frameValues = frame ? new Map(result.edges.map(([a, b], i) => [keyOf(a, b), frame.values[i]])) : null;
  for (const {cell, other, key} of internal) {
    const given = fixed.get(key);
    if (given === 1) {
      if (p.givens[cell[0]][cell[1]] !== null) halfTrack(cell, other, "#172d4d");
      if (p.givens[other[0]][other[1]] !== null) halfTrack(other, cell, "#172d4d");
    }
    const placed = frame ? frameValues.get(key) === 1 : mode === "play" && selected.has(key);
    if (placed) {
      const [ax, ay] = center(cell);
      const [bx, by] = center(other);
      segment(ax, ay, bx, by, given === 1 ? "#253f67" : "#1765d0", 6);
    } else if (frame && given === undefined && frameValues.get(key) === 0) {
      const [ax, ay] = center(cell);
      const [bx, by] = center(other);
      const x = (ax + bx) / 2;
      const y = (ay + by) / 2;
      segment(x - 3, y - 3, x + 3, y + 3, "#ae504a", 1.8);
      segment(x + 3, y - 3, x - 3, y + 3, "#ae504a", 1.8);
    }
  }
  for (const gate of endpoints) {
    const [x, y] = center(gate.cell);
    const [dr, dc] = directions[gate.side];
    segment(x + dc * tile * .52, y + dr * tile * .52,
      x + dc * tile * .75, y + dr * tile * .75, "#172d4d", 6);
    if (frame || p.givens[gate.cell[0]][gate.cell[1]] !== null || mode === "play") {
      halfTrack(gate.cell, gate.other, "#172d4d");
    }
    const offset = gate.side === "N" || gate.side === "E" ? 12 : 0;
    label(gate.label, x + dc * tile * .98 + Math.abs(dr) * offset,
      y + dr * tile * .98 + Math.abs(dc) * offset, "#173765", 15);
  }
}

function targetAt(x, y, w, h, name, action) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "target";
  button.setAttribute("aria-label", name);
  Object.assign(button.style, {left: `${100 * x / boardWidth}%`, top: `${100 * y / boardHeight}%`,
    width: `${100 * w / boardWidth}%`, height: `${100 * h / boardHeight}%`});
  button.addEventListener("click", action);
  $("targets").append(button);
  return button;
}

function buildTargets(p) {
  $("targets").replaceChildren();
  if (mode === "play") {
    const {internal, fixed} = edgesOf(p);
    for (const {cell, other, key, side} of internal) {
      if (fixed.has(key)) continue;
      const [x1, y1] = center(cell);
      const [x2, y2] = center(other);
      const button = targetAt((x1 + x2) / 2, (y1 + y2) / 2, side === "E" ? 26 : 44,
        side === "S" ? 26 : 44, `Cạnh giữa ô ${cell.join(", ")} và ${other.join(", ")}`, () => {
          if (!selected.delete(key)) selected.add(key);
          button.setAttribute("aria-pressed", String(selected.has(key)));
          notify();
          drawBoard();
        });
      button.setAttribute("aria-pressed", String(selected.has(key)));
    }
  }
  if (mode !== "create" || createMode !== "manual") return;

  const tool = $("piece").value;
  for (let r = 0; r < p.height; r += 1) {
    for (let c = 0; c < p.width; c += 1) {
      const cell = [r, c];
      const [x, y] = center(cell);
      if (tool === "entrance" || tool === "exit") {
        for (const [side, [dr, dc]] of Object.entries(directions)) {
          if (inBoard(p, adjacent(cell, side))) continue;
          targetAt(x + dc * tile * .5, y + dr * tile * .5, 30, 30,
            `Đặt cửa ở hàng ${r}, cột ${c}, hướng ${side}`, () => {
              p[tool] = {row: r, col: c, side};
              notify();
              drawBoard();
            });
        }
      } else {
        targetAt(x, y, 50, 50, `Chọn ô hàng ${r}, cột ${c}`, () => {
          p.givens[r][c] = tool ? Number(tool) : null;
          notify();
          drawBoard();
        });
      }
    }
  }
}

function refreshBoard() {
  const c = shownCase();
  const p = c.input;
  boardWidth = p.width * tile + 2 * margin;
  boardHeight = p.height * tile + 2 * margin;
  const displayScale = $("board").getBoundingClientRect().width / boardWidth;
  const ratio = Math.min(displayScale * (window.devicePixelRatio || 1), 3,
    4096 / boardWidth, 4096 / boardHeight);
  canvas.width = Math.ceil(boardWidth * ratio);
  canvas.height = Math.ceil(boardHeight * ratio);
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  $("board-name").textContent = levels[c.difficulty]
    ? `${levels[c.difficulty]} · Bài ${c.source.number}` : c.id;
  $("board-size").textContent = `${p.height} hàng × ${p.width} cột`;
  buildTargets(p);
  drawBoard();
}

function stopPlayback() {
  clearInterval(timer);
  timer = undefined;
  $("toggle").textContent = "Phát";
}

function invalidateReplay() {
  stopPlayback();
  result = undefined;
  frameIndex = 0;
  $("replay").hidden = true;
}

function load(c) {
  current = c;
  selected = new Set();
  invalidateReplay();
  refreshBoard();
}

function shareable(input, id = "Đề nhập tay") {
  return {schema_version: 1, direction_bits: bits, id, difficulty: "custom", input};
}

function setupManual() {
  manualDraft ||= shareable(structuredClone(current.input));
  const p = manualDraft.input;
  $("manual-form").elements.height.value = p.height;
  $("manual-form").elements.width.value = p.width;
  $("row-counts").value = p.row_counts.join(", ");
  $("col-counts").value = p.column_counts.join(", ");
  updateEditorHint();
}

function updateEditorHint() {
  $("editor-hint").textContent = ["entrance", "exit"].includes($("piece").value)
    ? "Chọn một cạnh ngoài cùng của lưới." : "Chọn công cụ rồi bấm vào ô cần sửa.";
}

function updateCreateTabs() {
  const manual = createMode === "manual";
  $("manual-form").hidden = !manual;
  $("manual-controls").hidden = !manual;
  $("auto-form").hidden = manual;
  $("draft-actions").hidden = !manual && !autoDraft;
  for (const button of document.querySelectorAll("[data-create]")) {
    button.setAttribute("aria-pressed", String(button.dataset.create === createMode));
  }
}

function setMode(next) {
  mode = next;
  stopPlayback();
  for (const value of ["play", "create", "solve"]) {
    $(value + "-panel").hidden = value !== mode;
  }
  for (const button of document.querySelectorAll("[data-mode]")) {
    button.setAttribute("aria-pressed", String(button.dataset.mode === mode));
  }
  $("source-controls").hidden = mode === "create";
  if (mode === "create") {
    setupManual();
    updateCreateTabs();
  }
  $("live-legend").lastChild.textContent = mode === "solve" ? " Ray đang thử" : " Ray đang đặt";
  $("empty-legend").hidden = mode !== "solve";
  notify();
  refreshBoard();
}

function parsedCounts(field, expected, max) {
  const values = $(field).value.trim().split(/[\s,]+/);
  if (values.length !== expected || values.some((part) => !/^\d+$/.test(part) || Number(part) > max)) {
    throw new Error(`Nhập đúng ${expected} số từ 0 đến ${max}, cách nhau bằng dấu phẩy.`);
  }
  return values.map(Number);
}

function syncCounts() {
  const p = manualDraft.input;
  p.row_counts = parsedCounts("row-counts", p.height, p.width);
  p.column_counts = parsedCounts("col-counts", p.width, p.height);
}

function readDimensions(form) {
  const height = Number(form.elements.height.value);
  const width = Number(form.elements.width.value);
  if (!Number.isSafeInteger(height) || !Number.isSafeInteger(width) || height < 1 || width < 1) {
    throw new Error("Số hàng và số cột phải là số nguyên dương.");
  }
  return {height, width};
}

function userGrid() {
  const p = current.input;
  const {fixed} = edgesOf(p);
  return Array.from({length: p.height}, (_, r) => Array.from({length: p.width}, (_, c) => {
    const cell = [r, c];
    let mask = 0;
    for (const [side, [, , bit]] of Object.entries(directions)) {
      const key = keyOf(cell, adjacent(cell, side));
      if (fixed.get(key) === 1 || selected.has(key)) mask |= bit;
    }
    return mask;
  }));
}

function selectFrame(index) {
  frameIndex = Math.max(0, Math.min(index, result.frames.length - 1));
  $("frame").value = frameIndex;
  $("previous").disabled = frameIndex === 0;
  $("next").disabled = frameIndex === result.frames.length - 1;
  const frame = result.frames[frameIndex];
  $("step-state").textContent = `Bước ${frame.step} · ${frame.message}`;
  drawBoard();
}

function startPlayback() {
  if (!result || result.frames.length < 2) return;
  stopPlayback();
  if (frameIndex === result.frames.length - 1) selectFrame(0);
  $("toggle").textContent = "Tạm dừng";
  timer = setInterval(() => {
    selectFrame(frameIndex + 1);
    if (frameIndex === result.frames.length - 1) stopPlayback();
  }, 160 / Number($("speed").value));
}

for (const button of document.querySelectorAll("[data-mode]")) {
  button.addEventListener("click", () => current && setMode(button.dataset.mode));
}
for (const button of document.querySelectorAll("[data-create]")) {
  button.addEventListener("click", () => {
    createMode = button.dataset.create;
    updateCreateTabs();
    notify();
    refreshBoard();
  });
}

$("preset").addEventListener("change", () => {
  const found = cases.find((c) => c.id === $("preset").value);
  if (found) {
    load(found);
    notify();
  }
});
$("import-json").addEventListener("change", async () => {
  const file = $("import-json").files[0];
  if (!file) return;
  try {
    const data = JSON.parse(await file.text());
    const input = data.input || data;
    if (data.direction_bits && Object.keys(bits).some((k) => data.direction_bits[k] !== bits[k])) {
      throw new Error("Bảng mã hướng trong tệp không tương thích.");
    }
    const answer = await api("/api/validate", {input});
    if (!answer.valid) throw new Error(answer.message);
    $("preset").value = "";
    load(shareable(input, data.id || file.name.replace(/\.json$/i, "")));
    notify("Đã mở đề JSON.", "success");
  } catch (error) {
    notify(error.message, "error");
  } finally {
    $("import-json").value = "";
  }
});

$("check").addEventListener("click", () => withButton($("check"), "Đang kiểm tra…", async () => {
  const source = current;
  const answer = await api("/api/check", {input: source.input, grid: userGrid()});
  if (source === current && mode === "play") notify(answer.message, answer.valid ? "success" : "error");
}));
$("reset").addEventListener("click", () => {
  selected.clear();
  buildTargets(current.input);
  drawBoard();
  notify("Đã đặt lại bàn.");
});

$("manual-form").addEventListener("submit", (event) => {
  event.preventDefault();
  try {
    const {height, width} = readDimensions(event.currentTarget);
    // A new empty board stores "null," for almost every cell.
    if (5 * height * width > maxJsonBytes) throw new Error("Ma trận đề vượt quá dung lượng JSON của web.");
    manualDraft = shareable({height, width, row_counts: Array(height).fill(0),
      column_counts: Array(width).fill(0), entrance: {row: 0, col: 0, side: "W"},
      exit: {row: height - 1, col: width - 1, side: "S"},
      givens: Array.from({length: height}, () => Array(width).fill(null))});
  } catch (error) {
    notify(error.message, "error");
    return;
  }
  setupManual();
  refreshBoard();
  notify("Đã tạo lưới mới.");
});
$("piece").addEventListener("change", () => {
  updateEditorHint();
  buildTargets(manualDraft.input);
});
for (const field of ["row-counts", "col-counts"]) {
  $(field).addEventListener("change", () => {
    try {
      syncCounts();
      notify();
      drawBoard();
    } catch (error) {
      notify(error.message, "error");
    }
  });
}
$("auto-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  withButton(form.querySelector("button"), "Đang sinh và kiểm tra nghiệm duy nhất…", async () => {
    const seed = form.elements.seed.value;
    autoDraft = await api("/api/generate", {...readDimensions(form), seed: seed === "" ? null : Number(seed)});
    if (mode === "create" && createMode === "auto") {
      updateCreateTabs();
      refreshBoard();
      notify("Đã sinh đề có đúng một nghiệm.", "success");
    }
  });
});
for (const id of ["use-draft", "export-draft"]) {
  $(id).addEventListener("click", () => withButton($(id), "Đang kiểm tra đề…", async () => {
    if (createMode === "manual") syncCounts();
    const draft = structuredClone(currentDraft());
    const verdict = await api("/api/validate", {input: draft.input});
    if (!verdict.valid) throw new Error(verdict.message);
    if (id === "use-draft") {
      $("preset").value = "";
      load(draft);
      setMode("play");
    } else {
      const blob = new Blob([JSON.stringify(draft, null, 2)], {type: "application/json"});
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "train-tracks-custom.json";
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      notify("Đã chuẩn bị tải đề JSON.", "success");
    }
  }));
}

$("method").addEventListener("change", () => {
  invalidateReplay();
  drawBoard();
  notify();
});
$("solve").addEventListener("click", () => withButton($("solve"), "Đang giải đề…", async () => {
  invalidateReplay();
  drawBoard();
  const source = current;
  const method = $("method").value;
  const found = await api("/api/solve", {input: source.input, method});
  if (source !== current || method !== $("method").value) return;
  result = found;
  $("replay").hidden = false;
  $("nodes").textContent = number.format(found.nodes);
  $("elapsed").textContent = number.format(found.elapsed_ms) + " ms";
  $("frame").max = found.frames.length - 1;
  $("download-gif").href = found.gif_url;
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  selectFrame(reducedMotion ? found.frames.length - 1 : 0);
  if (mode === "solve") {
    notify(statusText[found.status], found.status === "solved" ? "success" : "");
    if (!reducedMotion) startPlayback();
  }
}));
$("toggle").addEventListener("click", () => timer ? stopPlayback() : startPlayback());
$("speed").addEventListener("change", () => { if (timer) startPlayback(); });
$("frame").addEventListener("input", () => {
  stopPlayback();
  selectFrame(Number($("frame").value));
});
for (const [id, delta] of [["previous", -1], ["next", 1]]) {
  $(id).addEventListener("click", () => {
    stopPlayback();
    selectFrame(frameIndex + delta);
  });
}

api("/api/puzzles").then((items) => {
  cases = items;
  $("preset").append(new Option("Đề đã mở", ""));
  for (const c of cases) {
    $("preset").append(new Option(`${levels[c.difficulty]} · Bài ${c.source.number}`, c.id));
  }
  $("preset").value = cases[0].id;
  load(cases[0]);
}).catch((error) => notify(error.message, "error"));
