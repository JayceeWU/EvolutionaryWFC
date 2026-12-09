"use strict";

// ---------- Live lab search workers ----------
// Each search runs in its own worker.js, so EA and random search compute in parallel while the page stays
// responsive. Workers stream every generation as it is recorded; cancelling terminates them.
// Use the page script's version for the Worker as well, so a new message format cannot hit a cached old Worker.
const scriptVersion = document.currentScript && new URL(document.currentScript.src).searchParams.get("v");
const workerURL = scriptVersion ? `worker.js?v=${encodeURIComponent(scriptVersion)}` : "worker.js";
const pool = [];
let runToken = 0;
const cancelledError = () => Object.assign(new Error("Cancelled"), { cancelled: true });

function releaseWorker(k, slot, error) {
  if (pool[k] === slot) delete pool[k];
  slot.worker.terminate();
  slot.rejectReady(error);
  const job = slot.job;
  slot.job = null;
  job?.reject(error);
}

function workerFor(k) {
  if (pool[k]) return pool[k];
  const slot = { worker: new Worker(workerURL), job: null, loaded: false };
  slot.ready = new Promise((resolve, reject) => {
    slot.rejectReady = reject;
    slot.worker.onmessage = ({ data }) => {
      if (pool[k] !== slot) return;
      if (data.type === "ready") {
        slot.loaded = true;
        resolve();
        return;
      }
      if (data.type === "worker-error") return releaseWorker(k, slot, new Error(data.message));
      const job = slot.job;
      if (!job) return;
      if (data.type === "generation") return job.onGeneration(data.generation);
      slot.job = null;
      if (data.type === "error") job.reject(new Error(data.message));
      else job.resolve(data.run);
    };
    slot.worker.onerror = event => {
      event.preventDefault();
      releaseWorker(k, slot, new Error(event.message || "the search worker stopped"));
    };
  });
  pool[k] = slot;
  return slot;
}

async function searchIn(k, params, onGeneration, token) {
  const slot = workerFor(k);
  await slot.ready;
  if (token !== runToken || pool[k] !== slot) throw cancelledError();
  return new Promise((resolve, reject) => {
    slot.job = { resolve, reject, onGeneration };
    slot.worker.postMessage(params);
  });
}

function cancelSearch() {
  runToken++;
  pool.forEach((slot, k) => {
    if (slot.job || !slot.loaded) releaseWorker(k, slot, cancelledError());
  });
}

// ---------- state ----------
const $ = id => document.getElementById(id);
const SPEEDS = [2000, 1200, 700, 400, 200, 80, 20]; // ms per generation; the slider starts at 0.2 s
const LABELS = { ea: "Evolutionary search", random: "Random search" };
let REF = null, referenceLoad = null;
// runs[m].generations grow while the workers stream; total may shrink on cancel.
const emptyRun = () => ({ runs: {}, domain: "maze", gen: 0, total: 0, timer: null, views: null,
  reference: null, params: null, pending: null, cancelled: false, running: false });
let state = emptyRun(), draftTarget = null, activeCase = null;
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

const fmt = x => (Math.abs(x) < 0.0005 ? 0 : x).toFixed(3); // no "-0.000"
const LIVE_METHODS = ["ea", "random"], LIVE_GENERATIONS = 100;
const CASES = Object.freeze({
  maze: { title: "Maze · EA vs. Random", domain: "maze" },
  zelda: { title: "Zelda · EA vs. Random", domain: "zelda" },
  e39: { report: "Table 1 · E39", title: "Maze re-evaluation",
    intro: "Compare three strategies at equal WFC budgets, then test their best inputs on new seeds." },
  e38: { report: "Table 2 · E38", title: "Zelda with placement",
    intro: "Compare a random input with an EA-selected input, then watch WFC and entity placement build Zelda levels." },
  e24: { report: "Table 3 · E24", title: "Search representation",
    intro: "Compare how four algorithms search direct maps and WFC inputs for Maze and Zelda." },
});
const DEFAULT_SEEDS = Object.freeze({ maze: 25, zelda: 7 });
const seeds = { ...DEFAULT_SEEDS };
const maxSeed = Number.MAX_SAFE_INTEGER;
const decimal = (value, min, max) => {
  const n = /^\d+$/.test(value) ? Number(value) : NaN;
  return Number.isSafeInteger(n) && n >= min && n <= max ? n : null;
};
const settingKeyOf = run => `${run.params.domain}/${run.symmetry}/${run.input_periodic ? "wrap" : "open"}`;
const methods = () => Object.keys(state.runs);
const lastGen = () => state.total - 1;
const generationNumber = index => index + 1; // Display only; run records and links use zero-based indices.
const available = () => methods().length ? Math.min(...methods().map(m => state.runs[m].generations.length)) : 0;
const complete = () => methods().length > 0 && methods().every(m => state.runs[m].final);
// Colors are read from the CSS variables once per theme, not once per tile.
const COLOR_NAMES = ["bg", "card", "text", "muted", "border", "ea", "random", "run-ea", "run-random", "best-ring", "wall", "floor", "zelda-wall",
  "zelda-floor", "player", "key", "door", "bat", "scorpion", "spider", "fail", "edit"];
let palette = {};
function refreshPalette() {
  const style = getComputedStyle(document.documentElement);
  palette = Object.fromEntries(COLOR_NAMES.map(name => [name, style.getPropertyValue(`--${name}`).trim()]));
}
refreshPalette();

// ---------- tiles ----------
const ZELDA_TILES = [
  ["wall", "zelda-wall"], ["floor", "zelda-floor"], ["player", "player"], ["key", "key"],
  ["door", "door"], ["bat", "bat"], ["scorpion", "scorpion"], ["spider", "spider"]];

function drawTile(ctx, tile, x, y, s, domain) {
  if (domain === "maze") {
    ctx.fillStyle = palette[tile === 1 ? "floor" : "wall"];
    ctx.fillRect(x, y, s, s);
    return;
  }
  ctx.fillStyle = palette[tile === 0 ? "zelda-wall" : "zelda-floor"];
  ctx.fillRect(x, y, s, s);
  if (tile < 2) return;
  const c = palette[ZELDA_TILES[tile][1]], cx = x + s / 2, cy = y + s / 2, r = s * 0.36;
  ctx.fillStyle = c;
  ctx.strokeStyle = c;
  ctx.lineWidth = Math.max(1, s / 10);
  ctx.beginPath();
  switch (tile) {
    case 2: // player: head and body
      ctx.arc(cx, cy - r * 0.35, r * 0.45, 0, 2 * Math.PI);
      ctx.fill();
      ctx.beginPath();
      ctx.moveTo(cx - r * 0.75, cy + r);
      ctx.quadraticCurveTo(cx, cy - r * 0.2, cx + r * 0.75, cy + r);
      ctx.fill();
      break;
    case 3: // key: ring and shaft
      ctx.arc(cx - r * 0.45, cy, r * 0.42, 0, 2 * Math.PI);
      ctx.stroke();
      ctx.fillRect(cx - r * 0.05, cy - ctx.lineWidth / 2, r * 1.05, ctx.lineWidth);
      ctx.fillRect(cx + r * 0.6, cy, ctx.lineWidth, r * 0.45);
      break;
    case 4: // door with knob
      ctx.fillRect(x + s * 0.18, y + s * 0.1, s * 0.64, s * 0.85);
      ctx.fillStyle = palette.key;
      ctx.beginPath();
      ctx.arc(x + s * 0.68, y + s * 0.55, s * 0.06, 0, 2 * Math.PI);
      ctx.fill();
      break;
    case 5: // bat: two wings
      ctx.moveTo(cx, cy);
      ctx.lineTo(cx - r * 1.1, cy - r * 0.6);
      ctx.lineTo(cx - r * 0.6, cy + r * 0.3);
      ctx.lineTo(cx, cy + r * 0.1);
      ctx.lineTo(cx + r * 0.6, cy + r * 0.3);
      ctx.lineTo(cx + r * 1.1, cy - r * 0.6);
      ctx.closePath();
      ctx.fill();
      break;
    case 6: // scorpion: body and raised tail
      ctx.ellipse(cx - r * 0.2, cy + r * 0.3, r * 0.6, r * 0.35, 0, 0, 2 * Math.PI);
      ctx.fill();
      ctx.beginPath();
      ctx.arc(cx + r * 0.35, cy - r * 0.15, r * 0.55, Math.PI * 0.5, Math.PI * 1.6, true);
      ctx.stroke();
      break;
    case 7: // spider: body and legs
      ctx.arc(cx, cy, r * 0.42, 0, 2 * Math.PI);
      ctx.fill();
      ctx.beginPath();
      for (const dy of [-0.5, 0, 0.5]) {
        ctx.moveTo(cx - r, cy + r * dy - r * 0.2);
        ctx.lineTo(cx + r, cy - r * dy - r * 0.2);
      }
      ctx.stroke();
      break;
  }
}

// Resizes the backing store only when the size changes, so repeated draws reuse the canvas.
function sizeCanvas(canvas, w, h) {
  const dpr = window.devicePixelRatio || 1, bw = Math.round(w * dpr), bh = Math.round(h * dpr);
  if (canvas.width !== bw || canvas.height !== bh) {
    canvas.width = bw;
    canvas.height = bh;
  }
  canvas.style.width = `${w}px`;
  canvas.style.height = `${h}px`;
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return ctx;
}

function drawGrid(canvas, grid, domain, cell, changed = []) {
  const n = grid ? grid.length : canvas.dataset.n | 0;
  const ctx = sizeCanvas(canvas, n * cell, n * cell);
  if (!grid) { // WFC contradiction: no level
    ctx.fillStyle = palette.border;
    ctx.fillRect(0, 0, n * cell, n * cell);
    ctx.strokeStyle = palette.fail;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(4, 4); ctx.lineTo(n * cell - 4, n * cell - 4);
    ctx.moveTo(n * cell - 4, 4); ctx.lineTo(4, n * cell - 4);
    ctx.stroke();
    return;
  }
  grid.forEach((row, y) => row.forEach((t, x) => drawTile(ctx, t, x * cell, y * cell, cell, domain)));
  if (n === 4) { // genotype: show cell borders
    ctx.strokeStyle = palette.border;
    ctx.lineWidth = 1;
    for (let i = 1; i < 4; i++) {
      ctx.beginPath();
      ctx.moveTo(i * cell, 0); ctx.lineTo(i * cell, 4 * cell);
      ctx.moveTo(0, i * cell); ctx.lineTo(4 * cell, i * cell);
      ctx.stroke();
    }
  }
  ctx.strokeStyle = palette.edit;
  ctx.lineWidth = Math.max(1, cell / 7);
  const inset = ctx.lineWidth;
  for (const [y, x] of changed) {
    ctx.strokeRect(x * cell + inset, y * cell + inset, cell - 2 * inset, cell - 2 * inset);
  }
}

function newCanvas(size) {
  const c = document.createElement("canvas");
  c.dataset.n = size;
  return c;
}

function el(tag, className = "", text = "") {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

// ---------- reference data ----------
function loadReference() {
  referenceLoad ??= new Promise(resolve => {
    const script = document.createElement("script");
    script.src = "reference.js";
    script.onload = () => resolve(REF = window.EWFC_REFERENCE);
    script.onerror = () => {
      script.remove();
      referenceLoad = null;
      resolve(null);
    };
    document.head.append(script);
  });
  return referenceLoad;
}

// Our 30 runs and the paper's curve describe the standard 100-generation search; a cancelled run shows their first
// generations.
function referenceFor(run) {
  const { domain, generations, pipeline, evaluation } = run.params;
  if (!REF || generations !== LIVE_GENERATIONS ||
      (pipeline && pipeline !== "standard") || (evaluation && evaluation !== "single")) return {};
  return { setting: REF.settings[settingKeyOf(run)], paper: REF.paper[domain] };
}

// ---------- views (built once per run, updated every generation) ----------
const thumbnailCell = domain => domain === "maze" ? 5 : 3;

function buildViews() {
  const views = { bests: {}, population: {} };
  const size = state.runs[methods()[0]].level_size;
  $("bests").replaceChildren(...methods().map(m => {
    const card = el("article", "best-card"), title = el("h3");
    title.innerHTML = `<span class="swatch" style="background:var(--run-${m})"></span>${m === "ea" ? "Evolutionary" : "Random"}`;
    title.title = `${LABELS[m]}: best so far`;
    const pipe = el("button", "pipeline"), input = newCanvas(4), level = newCanvas(size), arrow = el("span", "arrow", "↓");
    pipe.type = "button";
    pipe.title = "Enlarge input and output";
    pipe.addEventListener("click", () => openZoom(m));
    const v = { input, level, score: el("span", "score"), final: el("div", "final"), finalAt: null };
    pipe.append(input, arrow, level, v.score);
    card.append(title, pipe, v.final);
    views.bests[m] = v;
    return card;
  }));
  $("population").replaceChildren(...methods().map(m => {
    const group = el("section", `population-group ${m}`), heading = el("div", "pop-heading");
    const title = el("h3", "", LABELS[m]), grid = el("div", "population-grid");
    const individuals = state.runs[m].generations[0].individuals.map(() => {
      const card = el("div", "indiv"), head = el("div", "indiv-heading"), number = el("b"), badge = el("span", "badge");
      const row = el("div", "row"), inputBlock = el("div", "mini-input"), input = newCanvas(4), level = newCanvas(size);
      const fit = el("span", "fit"), samples = el("span", "samples");
      samples.title = "WFC generations averaged";
      head.append(number, badge);
      input.title = "4×4 input";
      row.append(inputBlock, el("span", "map-arrow", "→"), level, fit);
      inputBlock.append(input, samples);
      card.append(head, row);
      return { card, number, badge, input, level, fit, samples };
    });
    heading.append(title);
    grid.replaceChildren(...individuals.map(v => v.card));
    group.append(heading, grid);
    views.population[m] = { group, individuals };
    return group;
  }));
  state.views = views;
}

// ---------- best-so-far cards ----------
function renderBests() {
  const end = state.gen === lastGen();
  for (const m of methods()) {
    const v = state.views.bests[m], run = state.runs[m], b = run.generations[state.gen].best_so_far;
    drawGrid(v.input, b.genotype, state.domain, 9);
    drawGrid(v.level, b.level, state.domain, 80 / run.level_size);
    v.score.textContent = fmt(b.fitness);
    v.score.title = "Search score";
    const at = !end ? "early" : state.cancelled ? "cancelled" : run.final ? "end" : "wait";
    if (v.finalAt !== at) {
      v.final.replaceChildren(...finalSummary(run.final, at));
      v.finalAt = at;
    }
  }
  if ($("zoom").open) drawZoom();
}

// The enlarged view follows the displayed generation, so playback keeps it current.
function drawZoom() {
  const m = $("zoom").dataset.method, size = state.runs[m].level_size;
  const b = state.runs[m].generations[state.gen].best_so_far;
  $("zoomTitle").textContent = `${m === "ea" ? "Evolutionary" : "Random"} · best at generation ${generationNumber(state.gen)}`;
  drawGrid($("zoomInput"), b.genotype, state.domain, 48);
  $("zoomLevel").dataset.n = size;
  drawGrid($("zoomLevel"), b.level, state.domain, 384 / size);
  $("zoomOutputLabel").textContent = `${size}×${size} output`;
  $("zoomScore").textContent = `Search score ${fmt(b.fitness)}`;
}

function openZoom(m) {
  $("zoom").dataset.method = m;
  drawZoom();
  $("zoom").showModal();
}

// The final check regenerates the search's final elite on held-out seeds 30–59 without reselecting it.
function finalSummary(result, at) {
  if (at === "early") return [];
  if (at === "wait") return [el("p", "muted", "Checking on new seeds…")];
  if (at === "cancelled") return [el("p", "muted", "Final check not run")];
  const attempts = result.scores.length, q = result.qualifications;
  const line = (className, text, title) => {
    const p = el("p", className, text);
    p.title = title;
    return p;
  };
  return [
    line("final-label", `Held-out ${fmt(result.mean)}`, "Mean score on new WFC seeds 30–59"),
    ...(state.domain === "maze" ? [
      line("facts", `${q.connected}/${attempts} connected`, "Levels that are one connected region"),
      line("facts", `${q.path_32}/${attempts} path ≥32`, "Connected levels whose longest path is at least 32"),
    ] : [line("facts", `${q.solvable}/${attempts} solvable`, "Statically solvable levels")]),
  ];
}

// ---------- chart ----------
// Three layers per method: this run in the run colors, and in the method colors the archived runs of the same setting
// (median line, interquartile band) and the paper's figure (dashed). Each legend button hides or shows one series.
const LINE_SAMPLES = {
  run: '<svg width="26" height="8" aria-hidden="true"><line x1="0" y1="4" x2="26" y2="4" stroke="currentColor" stroke-width="3"/></svg>',
  band: '<svg width="26" height="10" aria-hidden="true"><rect x="0" y="1" width="26" height="8" fill="currentColor" opacity=".18"/><line x1="0" y1="5" x2="26" y2="5" stroke="currentColor" stroke-width="1.5"/></svg>',
  paper: '<svg width="26" height="8" aria-hidden="true"><line x1="0" y1="4" x2="26" y2="4" stroke="currentColor" stroke-width="2" stroke-dasharray="7 4"/></svg>',
};
const hiddenSeries = new Set(["band:ea", "band:random", "paper:ea", "paper:random"]); // reference layers start hidden
const shown = (layer, m) => !hiddenSeries.has(`${layer}:${m}`);
function toggleSeries(key) {
  if (!hiddenSeries.delete(key)) hiddenSeries.add(key);
  renderChart();
}

// The score axis fits everything plotted: every streamed generation of this run (not only those played so far,
// so playback never moves the axis) and the visible reference layers.
function chartValues(band, paper) {
  const values = [];
  for (const m of methods()) {
    for (const g of state.runs[m].generations) values.push(g.record.best_so_far);
    if (band) values.push(...band[m].q25.slice(0, state.total), ...band[m].q75.slice(0, state.total));
    if (paper) values.push(...paper[m].slice(0, state.total));
  }
  return values;
}

function chartFrame(w, h, n, range) {
  const { lo, hi, ticks } = range;
  const L = 46, R = 12, T = 10, B = 44;
  const sx = g => L + (w - L - R) * g / Math.max(n - 1, 1);
  const sy = v => h - B - (h - T - B) * (v - lo) / (hi - lo);
  return { ticks, L, R, T, B, sx, sy };
}

function chartLine(ctx, values, sx, sy, color, width, dash, alpha = 1) {
  ctx.globalAlpha = alpha;
  ctx.strokeStyle = color; ctx.lineWidth = width; ctx.setLineDash(dash);
  ctx.beginPath();
  values.forEach((v, g) => (g ? ctx.lineTo(sx(g), sy(v)) : ctx.moveTo(sx(g), sy(v))));
  ctx.stroke();
  ctx.setLineDash([]);
  ctx.globalAlpha = 1;
}

function drawChartBackground(ctx, w, h, n, axes, band, paper) {
  const { ticks, L, R, T, B, sx, sy } = axes;
  ctx.font = "12px system-ui, sans-serif";
  ctx.fillStyle = palette.muted;
  ctx.lineWidth = 1;
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (const v of ticks) {
    ctx.strokeStyle = palette.border;
    ctx.beginPath(); ctx.moveTo(L, sy(v)); ctx.lineTo(w - R, sy(v)); ctx.stroke();
    ctx.fillText(v.toFixed(1), L - 6, sy(v));
  }
  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  const xstep = n > 200 ? 100 : n > 50 ? 20 : n > 12 ? 5 : 1;
  ctx.fillText(1, sx(0), h - B + 6);
  for (let g = Math.max(2, xstep); g <= n; g += xstep) ctx.fillText(g, sx(g - 1), h - B + 6);
  ctx.fillText("generation", L + (w - L - R) / 2, h - 18);
  for (const m of methods()) {
    const color = palette[m];
    if (band && shown("band", m)) {
      const [q25, q75, median] = [band[m].q25, band[m].q75, band[m].median].map(values => values.slice(0, n));
      ctx.globalAlpha = 0.16;
      ctx.fillStyle = color;
      ctx.beginPath();
      q75.forEach((v, g) => (g ? ctx.lineTo(sx(g), sy(v)) : ctx.moveTo(sx(g), sy(v))));
      for (let g = q25.length - 1; g >= 0; g--) ctx.lineTo(sx(g), sy(q25[g]));
      ctx.closePath();
      ctx.fill();
      ctx.globalAlpha = 1;
      chartLine(ctx, median, sx, sy, color, 1.5, [], 0.85);
    }
    if (paper && shown("paper", m)) chartLine(ctx, paper[m].slice(0, n), sx, sy, color, 2, [7, 4]);
  }
}

// Score-axis bounds snapped to tenths around the plotted values.
function scoreRange(values) {
  const min = Math.min(...values), max = Math.max(...values);
  let lo = Math.floor((min - 0.02) * 10) / 10;
  const hi = Math.min(1, Math.ceil((max + 0.02) * 10) / 10);
  if (min >= 0) lo = Math.max(0, lo);
  if (hi - lo < 0.3) lo = hi - 0.3;
  const step = hi - lo > 0.6 ? 0.2 : 0.1, ticks = [];
  for (let k = Math.ceil(lo / step - 1e-9); k * step <= hi + 1e-9; k++) ticks.push(k * step);
  return { lo, hi, ticks };
}

// Cached axes, paper traces and reference bands do not depend on the playback position.
const chartBackground = document.createElement("canvas");
let chartCache, chartLegend = "";
function renderChart() {
  const canvas = $("chart"), w = canvas.clientWidth, h = canvas.clientHeight, dpr = window.devicePixelRatio || 1;
  if (!w || !h) return;
  const bw = Math.round(w * dpr), bh = Math.round(h * dpr), n = state.total;
  if (canvas.width !== bw || canvas.height !== bh) {
    canvas.width = bw;
    canvas.height = bh;
  }
  const { setting: band, paper } = state.reference;
  const range = scoreRange(chartValues(band, paper));
  const key = [w, h, dpr, n, range.lo, range.hi, methods().join("/"), [...hiddenSeries].join("/")].join(":");
  if (!chartCache || chartCache.key !== key || chartCache.band !== band || chartCache.paper !== paper || chartCache.palette !== palette) {
    if (chartBackground.width !== bw || chartBackground.height !== bh) {
      chartBackground.width = bw;
      chartBackground.height = bh;
    }
    const axes = chartFrame(w, h, n, range), background = chartBackground.getContext("2d");
    background.setTransform(dpr, 0, 0, dpr, 0, 0);
    background.clearRect(0, 0, w, h);
    drawChartBackground(background, w, h, n, axes, band, paper);
    chartCache = { key, band, paper, palette, axes };
  }
  const ctx = canvas.getContext("2d"), { sx, sy, T, B } = chartCache.axes;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  ctx.drawImage(chartBackground, 0, 0, w, h);
  for (const m of methods()) {
    if (!shown("run", m)) continue;
    const run = state.runs[m].generations.slice(0, state.gen + 1);
    chartLine(ctx, run.map(g => g.record.best_so_far), sx, sy, palette[`run-${m}`], 3, []);
  }
  ctx.strokeStyle = palette.muted;
  ctx.setLineDash([2, 4]);
  ctx.beginPath(); ctx.moveTo(sx(state.gen), T); ctx.lineTo(sx(state.gen), h - B); ctx.stroke();
  ctx.setLineDash([]);
  const legend = legendHTML(band, paper);
  if (legend !== chartLegend) $("chartLegend").innerHTML = chartLegend = legend;
}

function legendHTML(band, paper) {
  const { domain, seed } = state.runs[methods()[0]].params, name = m => (m === "ea" ? "EA" : "Random");
  const item = (layer, m, color, label, title) =>
    `<button type="button" class="legend-item" data-series="${layer}:${m}" aria-pressed="${shown(layer, m)}" title="${title}">` +
    `<span style="color:var(--${color})">${LINE_SAMPLES[layer]}</span>${label}</button>`;
  const group = (head, layer, color, label, title) => `<div class="legend-group"><span class="legend-head">${head}</span>` +
    methods().map(m => item(layer, m, color(m), label(m), title(m))).join("") + "</div>";
  const runs = band && REF.search_seeds[1] - REF.search_seeds[0] + 1;
  return group(`seed ${seed} · best so far`, "run", m => `run-${m}`, name,
      m => `Highest single-evaluation score of this ${LABELS[m].toLowerCase()} so far, drawn up to the current generation`) +
    (band ? group(`${runs} runs median · 25–75%`, "band", m => m, name,
      m => `${LABELS[m]} in ${band.source}: median best so far over ${runs} runs, band from the 25th to the 75th percentile`) : "") +
    (paper ? group(`Paper · Fig. ${domain === "maze" ? 2 : 3}`, "paper", m => m, name,
      m => `${LABELS[m]} curve read from the paper's figure (one run)`) : "") +
    '<p class="legend-hint">Click an item to hide or show it.</p>';
}

// ---------- population ----------
function originText(run, ind, g) {
  const o = ind.origin;
  switch (o.kind) {
    case "random": return ["random", "New"];
    case "copy": return ["copy", `Copy #${o.parent + 1}`];
    case "elite": return ["elite", `Keep #${o.parent + 1}`];
    case "mutant": {
      const prev = run.generations[g - 1]?.individuals[o.parent];
      const same = prev && JSON.stringify(prev.genotype) === JSON.stringify(ind.genotype);
      return ["mutant", `Mutate #${o.parent + 1}`, same ? "Mutation left the input unchanged" : ""];
    }
  }
  return ["", o.kind];
}

function renderPopulation() {
  $("popTitle").textContent = `Generation ${generationNumber(state.gen)} population`;
  $("popNote").textContent = "";
  for (const m of methods()) {
    const run = state.runs[m], g = run.generations[state.gen], view = state.views.population[m];
    view.group.dataset.generation = state.gen;
    g.individuals.forEach((ind, k) => {
      const v = view.individuals[k], [kind, label, detail] = originText(run, ind, state.gen);
      v.card.classList.toggle("best", k === g.best_index);
      v.number.textContent = `#${k + 1}`;
      v.badge.className = `badge ${kind}`;
      v.badge.textContent = label + (detail ? " =" : "");
      v.badge.title = detail ? `${label} · ${detail}` : label;
      drawGrid(v.input, ind.genotype, state.domain, 7);
      drawGrid(v.level, ind.level, state.domain, thumbnailCell(state.domain));
      v.level.title = ind.level ? "WFC output" : "WFC contradiction";
      v.level.setAttribute("aria-label", v.level.title);
      v.level.setAttribute("role", "img");
      v.fit.textContent = fmt(ind.fitness);
      v.fit.title = "Fitness";
      v.samples.textContent = ind.samples > 1 ? `×${ind.samples}` : "";
    });
  }
}

// ---------- case navigation and fixed settings ----------
function runHash(p, gen = null) {
  const h = new URLSearchParams({ case: p.domain, seed: p.seed });
  if (gen != null) h.set("gen", gen);
  return `#${h}`;
}

function writeHash(gen = null) {
  if (!state.params) return;
  history.replaceState(null, "", `${location.pathname}${location.search}${runHash(state.params, gen)}`);
}

function parseLabLink(h) {
  const canonical = h.has("case");
  const domain = h.get("domain"), preset = h.get("preset");
  const legacy = !canonical && (domain != null || preset != null);
  const id = canonical ? h.get("case") : domain ?? preset ?? "maze";
  if (!Object.hasOwn(CASES, id)) throw new Error("Unknown report case.");
  const live = Boolean(CASES[id].domain);
  if (legacy) {
    const fixed = { method: "both", setting: "8/wrap", gens: String(LIVE_GENERATIONS), pipeline: "standard", evals: "single" };
    const allowed = ["domain", "preset", "seed", "gen", "view", "run", ...Object.keys(fixed)];
    if (!live || (preset != null && preset !== id) || [...h.keys()].some(key => !allowed.includes(key)) ||
        Object.entries(fixed).some(([key, expected]) => h.has(key) && h.get(key) !== expected)) {
      throw new Error("This link's settings are not available in the five report cases.");
    }
  } else {
    const allowed = canonical ? live ? ["case", "seed", "gen"] : ["case"] : ["view"];
    if ([...h.keys()].some(key => !allowed.includes(key) || h.getAll(key).length !== 1)) {
      throw new Error("Only the seed and playback generation can be set for a Figure 1 case.");
    }
  }
  const seed = h.has("seed") ? decimal(h.get("seed"), 0, maxSeed) : legacy ? preset == null ? 0 : DEFAULT_SEEDS[id] : null;
  if (h.has("seed") && seed == null) throw new Error("Invalid search seed.");
  const gen = h.has("gen") ? decimal(h.get("gen"), 0, LIVE_GENERATIONS - 1) : null;
  if (h.has("gen") && gen == null) throw new Error("Invalid playback generation for this search.");
  return { id, seed, gen };
}

function settingsFor(id) {
  if (CASES[id].domain) {
    return [
      ["Level", id === "maze" ? "8×8 · path target 32" : "16×16 · 8 tile types"],
      ["WFC", "4×4 input · symmetry 8"],
      ["Boundaries", "Periodic input · non-periodic output"],
      ["Search", "100 generations × 10 candidates"],
      ["Validation", "30 new seeds per input"],
    ];
  }
  if (id === "e39") {
    return [
      ["Level", "8×8 · path target 32"],
      ["Strategies", "Single · fixed five · racing"],
      ["Budget", "1,000 WFC calls per search"],
      ["Search seeds", "4000–4029"],
      ["Validation", "100 new seeds per elite"],
    ];
  }
  return id === "e38" ? [
    ["Level", "16×16 · WFC symmetry 8"],
    ["Post-processing", "Place player, key and door"],
    ["Comparison", "Random inputs vs. EA"],
    ["Validation", "30 inputs × 100 new seeds"],
  ] : [
    ["Domains", "Maze and Zelda"],
    ["Representations", "Direct · WFC symmetry 1 or 8"],
    ["Algorithms", "Paper EA · Random · GA · ES"],
    ["Search", "30 seeds × 1,000 evaluations"],
    ["Validation", "WFC scores on unseen seeds"],
  ];
}

function setRunError(message = "") {
  const alert = $("runError");
  alert.hidden = !message;
  alert.textContent = message;
}

function resetLive() {
  cancelSearch();
  pause(false);
  state = emptyRun();
  clearRunViews();
  setRunning(false);
}

function selectCase(id, seed = null, gen = null) {
  const changed = activeCase !== id;
  if (changed) {
    pauseReplay();
    resetLive();
  }
  activeCase = id;
  draftTarget = gen;
  const spec = CASES[id];
  $("caseTitle").textContent = spec.title;
  for (const [node, text] of [["caseKicker", spec.report], ["caseIntro", spec.intro]]) {
    $(node).textContent = text ?? "";
    $(node).hidden = !text;
  }
  $("caseSettingsTitle").hidden = Boolean(spec.domain) || id === "e39";
  $("caseSettings").replaceChildren(...settingsFor(id).map(([label, value]) => {
    const item = el("div");
    item.append(el("dt", "", label), el("dd", "", value));
    return item;
  }));
  $("liveCase").hidden = !spec.domain;
  $("replayCase").hidden = Boolean(spec.domain);
  for (const button of document.querySelectorAll("[data-case]")) {
    if (button.dataset.case === id) button.setAttribute("aria-current", "true");
    else button.removeAttribute("aria-current");
  }
  if (spec.domain) {
    if (seed != null) seeds[id] = seed;
    $("seed").value = String(seeds[id]);
    requestProgress();
  } else if (changed) openReplay(id);
}

function draftParams() {
  const seed = decimal($("seed").value, 0, maxSeed);
  if (seed == null) throw new Error(`Seed must be a whole number from 0 to ${maxSeed}.`);
  return { domain: activeCase, seed };
}

// ---------- playback ----------
// The slider always spans every planned generation; its lighter track marks the generations computed so far.
function paintScrub() {
  const scrub = $("scrub"), span = Math.max(1, state.total - 1);
  scrub.style.setProperty("--played", `${100 * state.gen / span}%`);
  scrub.style.setProperty("--ready", `${100 * Math.max(0, available() - 1) / span}%`);
}

function show(gen) {
  state.gen = Math.max(0, Math.min(gen, available() - 1));
  const label = `Generation ${generationNumber(state.gen)} / ${state.total}`;
  const scrub = $("scrub");
  scrub.value = state.gen;
  scrub.setAttribute("aria-valuetext", label);
  paintScrub();
  $("genLabel").textContent = label;
  renderPopulation();
  renderBests();
  renderChart();
}

let frame = 0, paint = null, progressDirty = false, chartDirty = false;
function requestFrame() {
  if (frame) return;
  frame = requestAnimationFrame(() => {
    frame = 0;
    if (progressDirty) renderProgress();
    if (state.views && paint) show(paint.gen);
    else if (state.views && chartDirty) renderChart();
    paint = null;
    progressDirty = chartDirty = false;
  });
}

function requestShow(gen) {
  paint = { gen };
  requestFrame();
}

function requestProgress() {
  progressDirty = true;
  requestFrame();
}

function requestChart() {
  chartDirty = true;
  requestFrame();
}

function pause(updateAddress = true) {
  const wasPlaying = state.timer != null;
  clearTimeout(state.timer);
  state.timer = null;
  if (wasPlaying && paint) paint = { gen: state.gen };
  $("play").textContent = "Play";
  if (wasPlaying && updateAddress) writeHash(state.views ? state.gen : null);
}

function play() {
  if (lastGen() < 1) return;
  if (state.pending) requestProgress();
  state.pending = null;
  if (state.gen >= lastGen()) requestShow(0);
  $("play").textContent = "Pause";
  if (state.views) writeHash(paint?.gen ?? state.gen);
  const tick = () => {
    if (state.gen >= lastGen()) return pause();
    if (state.gen + 1 >= available()) { // playback caught up with the search: wait for the next generation
      state.timer = setTimeout(tick, 40);
      return;
    }
    const delay = SPEEDS[$("speed").value];
    requestShow(state.gen + 1);
    state.timer = setTimeout(tick, delay);
  };
  state.timer = setTimeout(tick, SPEEDS[$("speed").value]);
}

function stepTo(gen) {
  if (!available()) return;
  pause(false);
  state.pending = null;
  const target = Math.max(0, Math.min(gen, available() - 1));
  requestShow(target);
  requestProgress();
  writeHash(target);
}

function seekEnd() {
  if (!state.total) return;
  if (!state.running) { stepTo(lastGen()); return; }
  pause(false);
  state.pending = { gen: lastGen(), final: true };
  requestProgress();
  writeHash(lastGen());
}

function setRunning(running) {
  $("seed").disabled = running;
}

function clearRunViews() {
  for (const id of ["bests", "population", "chartLegend"]) $(id).replaceChildren();
  $("popTitle").textContent = "Population";
  $("popNote").textContent = "Press Play to start the search.";
  const canvas = $("chart");
  canvas.getContext("2d").clearRect(0, 0, canvas.width, canvas.height);
  $("genLabel").textContent = "Generation –";
  $("scrub").value = 0;
  $("scrub").removeAttribute("aria-valuetext");
  paintScrub();
  chartLegend = "";
  paint = null;
}

// One update per frame even when the two Workers deliver many messages in a row.
function renderProgress() {
  const ready = available(), first = !state.views && ready > 0;
  if (first) {
    buildViews();
    paint = { gen: state.gen };
    if (!state.pending) writeHash(state.gen);
  } else if (!state.views) {
    $("popNote").textContent = state.running ? "Computing the first generation…" : "Press Play to start the search.";
  }
  const pending = state.pending;
  if (pending && ready > pending.gen && (!pending.final || complete())) {
    state.pending = null;
    paint = { gen: pending.gen };
    writeHash(pending.gen);
  }
  $("scrub").max = Math.max(0, state.total - 1);
  $("scrub").disabled = ready === 0;
  paintScrub();
  $("step").disabled = ready === 0 || lastGen() === 0;
  const end = $("end");
  end.disabled = !state.total || (ready === 0 && !state.running);
  end.textContent = state.cancelled ? "Last generation" : "Final check";
  end.title = state.cancelled ? "Jump to the last recorded generation" : "Jump to the last generation and its held-out evaluation";
}

async function start(params, target = null) {
  if (state.running) return;
  pause(false);
  const { domain, seed } = params, generations = LIVE_GENERATIONS, list = LIVE_METHODS;
  const runs = {};
  for (const method of list) {
    const p = { domain, method, seed, generations, symmetry: 8, input_periodic: true };
    runs[method] = { params: p, generations: [], final: null, level_size: domain === "maze" ? 8 : 16,
      symmetry: p.symmetry, input_periodic: p.input_periodic };
  }
  const token = ++runToken;
  const pending = target == null ? null : { gen: target, final: target === generations - 1 };
  const current = state = { ...emptyRun(), runs, domain, total: generations, pending, running: true,
    reference: referenceFor(runs[list[0]]), params };
  setRunError();
  clearRunViews();
  setRunning(true);
  requestProgress();
  writeHash(target);
  if (!pending) play();
  loadReference().then(ref => {
    if (!ref || state !== current) return;
    current.reference = referenceFor(runs[list[0]]);
    if (current.views) {
      requestShow(paint?.gen ?? current.gen);
    }
  });
  try {
    await Promise.all(list.map(async (m, k) => {
      const reply = await searchIn(k, runs[m].params, generation => {
        if (token !== runToken) return;
        runs[m].generations.push(generation);
        requestProgress();
      }, token);
      if (token !== runToken) return;
      const run = runs[m];
      Object.assign(run, reply, { generations: run.generations });
    }));
    if (token !== runToken) return;
    if (current.views) requestShow(paint?.gen ?? current.gen);
  } catch (err) {
    if (state !== current) return;
    if (token === runToken) cancelSearch(); // an error in one search stops the other
    current.cancelled = true;
    current.total = available();
    current.pending = null;
    pause(false);
    current.gen = Math.max(0, Math.min(paint?.gen ?? current.gen, lastGen()));
    if (current.views) {
      requestShow(current.gen);
    }
    if (!err.cancelled) setRunError(`Error: ${err.message}`);
    writeHash(current.total ? current.gen : null);
  } finally {
    if (state === current) {
      current.running = false;
      setRunning(false);
      requestProgress();
    }
  }
}

function loadLabLink() {
  try {
    const { id, seed, gen } = parseLabLink(new URLSearchParams(location.hash.slice(1)));
    setRunError();
    if (id === activeCase && state.params && seed === state.params.seed &&
        (state.running || (available() && (gen == null || gen < available())))) {
      pause(false);
      if (gen != null) {
        if (gen < available() && (gen !== lastGen() || !state.running || complete())) stepTo(gen);
        else state.pending = { gen, final: gen === lastGen() };
      }
      requestProgress();
      return;
    }
    if (id === activeCase && state.params) resetLive();
    selectCase(id, seed, gen);
  } catch (err) {
    if (activeCase == null) selectCase("maze");
    setRunError(`Could not open the lab link. ${err.message}`);
  }
}

function launchDraft() {
  try {
    const params = draftParams(), target = draftTarget;
    draftTarget = null;
    seeds[activeCase] = params.seed;
    start(params, target);
  } catch (err) {
    setRunError(err.message);
  }
}

function toggleLivePlayback(allowStart) {
  if (!CASES[activeCase]?.domain) return;
  if (state.timer != null) { pause(); return; }
  const seed = decimal($("seed").value, 0, maxSeed);
  if (!state.running && (!state.params || state.cancelled || seed !== state.params.seed)) {
    if (allowStart) launchDraft();
    return;
  }
  play();
}

// ---------- recorded report experiments ----------
const REPLAY_PLAN = {
  e39: { size: 3, seed: 4000, group: 3 },
  e38: { size: 2, seed: 4100, group: 2 },
  e24: { size: 24, seed: 0, group: 4 },
};
const replayStates = {};
let replayTimer = null;
const percent = value => `${(value * 100).toFixed(1).replace(/\.0$/, "")}%`;
const number = value => value.toLocaleString("en-US");
const titleCase = name => name[0].toUpperCase() + name.slice(1);
const REP_NAMES = { direct: "Direct maps", wfc_symmetry1: "WFC · symmetry 1", wfc_symmetry8: "WFC · symmetry 8" };
const REPLAY_COLORS = ["ea", "random", "bat", "door"];

function resultBar(label, value, ratio, series) {
  const row = el("div", "result-row");
  const track = el("span", "result-track");
  const fill = el("span", `result-fill series-${series + 1}`);
  track.setAttribute("aria-hidden", "true");
  fill.style.width = `${Math.min(100, Math.max(0, ratio * 100))}%`;
  track.append(fill);
  row.append(el("span", "result-label", label), track, el("strong", "result-value", value));
  return row;
}

function metricCard(title, bars) {
  const card = el("div", "metric-card");
  const group = el("div", "result-bars");
  group.append(...bars);
  card.append(el("h3", "", title), group);
  return card;
}

function makeReplayFrames(data, groupSize) {
  const frames = [];
  for (let group = 0; group < data.conditions.length; group += groupSize) {
    const details = data.runs.slice(group, group + groupSize);
    frames.push({ group, stage: "ready", calls: 0, at: 0, completed: group });
    for (const calls of new Set(details.flatMap(run => run.search?.map(point => point.calls) ?? []))) {
      frames.push({ group, stage: "search", calls, at: 0, completed: group });
    }
    const checkpoints = [...new Set(details.flatMap(run => run.samples?.map(s => s.at) ?? []))].sort((a, b) => a - b);
    for (const at of checkpoints) frames.push({ group, stage: "validation", calls: 1000, at, completed: group });
    frames.push({ group, stage: "seed-complete", calls: 1000, at: checkpoints.at(-1) ?? 0, completed: group + groupSize });
  }
  for (let completed = 2 * data.conditions.length; completed <= data.runs.length; completed += data.conditions.length) {
    frames.push({ ...frames.at(-1), stage: "batch", completed });
  }
  return frames;
}

function checkReplay(id, data) {
  const plan = REPLAY_PLAN[id];
  const validGrid = (grid, size, maxTile) => grid === undefined || (Array.isArray(grid) && grid.length === size &&
    grid.every(row => Array.isArray(row) && row.length === size && row.every(tile => Number.isInteger(tile) && tile >= 0 && tile <= maxTile)));
  const finiteScore = n => Number.isFinite(n) && n >= 0 && n <= 1;
  if (data?.version !== 1 || data.case !== id || data.conditions?.length !== plan.size || data.runs?.length !== plan.size * 30 ||
      new Set(data.conditions.map(c => c?.id)).size !== plan.size) throw new Error("Unexpected recording format.");
  for (const [i, run] of data.runs.entries()) {
    const condition = data.conditions[i % plan.size];
    const seed = plan.seed + Math.floor(i / plan.size);
    const searchCalls = id === "e38" && condition?.id === "uniform" ? 0 : 1000;
    const attempts = id !== "e24" ? 100 : condition?.representation === "direct" ? 0 : 30;
    if (!condition || !run || typeof condition.id !== "string" || typeof condition.label !== "string" ||
        !["maze", "zelda"].includes(condition.domain) || (id === "e24" && !Object.hasOwn(REP_NAMES, condition.representation)) ||
        run.condition !== condition.id || run.seed !== seed || condition.searchCalls !== searchCalls ||
        run.searchCalls !== searchCalls || condition.attempts !== attempts || run.attempts !== attempts ||
        !finiteScore((run.scoreSum ?? 0) / (attempts || 1)) ||
        (run.wallVariety != null && !finiteScore(run.wallVariety))) throw new Error("Invalid recorded experiment result.");
    const counts = ["path32", "path16", "connected"].map(key => run[key] ?? 0);
    const solvable = run.solvable ?? 0, distinct = run.distinct ?? 0;
    if (![...counts, solvable, distinct].every(n => Number.isInteger(n) && n >= 0 && n <= attempts) ||
        counts[0] > counts[1] || counts[1] > counts[2] || distinct > solvable) throw new Error("Invalid recorded counts.");
    if (i >= plan.size) {
      if (run.search || run.samples || run.input || run.level) throw new Error("Unexpected extra replay frames.");
      continue;
    }
    const [size, maxTile] = condition.domain === "maze" ? [8, 1] : [16, 7];
    const points = run.search ?? [], samples = run.samples ?? [];
    if (!Array.isArray(points) || points.length !== searchCalls / 100 ||
        !points.every((p, j) => p?.calls === (j + 1) * 100 && finiteScore(p.score)) ||
        !validGrid(run.input, 4, maxTile) || !validGrid(run.level, size, maxTile) ||
        !Array.isArray(samples) || (attempts ? samples.at(-1)?.at !== attempts : samples.length !== 0)) {
      throw new Error("Invalid search or validation frames.");
    }
    const firstAttemptSeed = id === "e39" ? 5000 : id === "e38" ? 5100 : 30;
    if (!samples.every((s, j) => s && Number.isInteger(s.at) && s.at > (samples[j - 1]?.at ?? 0) &&
        s.seed === firstAttemptSeed + s.at - 1 && finiteScore(s.score) && typeof s.status === "string" &&
        validGrid(s.raw, size, maxTile) && validGrid(s.level, size, maxTile))) throw new Error("Invalid validation sample.");
  }
  return data;
}

function pauseReplay() {
  if (replayTimer != null) clearTimeout(replayTimer);
  replayTimer = null;
}

function openReplay(id) {
  const replay = replayStates[id] ??= { position: 0 };
  renderReplay(id);
  if (replay.data || replay.loading || replay.error) return;
  replay.loading = true;
  const version = scriptVersion ? `?v=${encodeURIComponent(scriptVersion)}` : "";
  fetch(`replays/${id}.json${version}`).then(response => {
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.json();
  }).then(body => {
    replay.data = checkReplay(id, body);
    replay.frames = makeReplayFrames(replay.data, REPLAY_PLAN[id].group);
  }).catch(err => {
    replay.data = null;
    replay.error = err.message;
  }).finally(() => {
    replay.loading = false;
    if (activeCase === id) renderReplay(id);
  });
}

function seekReplay(position) {
  const replay = replayStates[activeCase];
  if (!replay?.frames) return;
  pauseReplay();
  replay.position = Math.max(0, Math.min(replay.frames.length - 1, position));
  renderReplay(activeCase);
}

function playReplay() {
  const id = activeCase, replay = replayStates[id];
  if (!replay) return;
  if (replay.error) {
    replay.error = "";
    openReplay(id);
    return;
  }
  if (!replay.frames) return;
  if (replayTimer != null) {
    pauseReplay();
    renderReplay(id);
    return;
  }
  if (replay.position === replay.frames.length - 1) replay.position = 0;
  const delay = Math.round(20000 / (replay.frames.length - 1));
  const advance = () => {
    replayTimer = null;
    if (id !== activeCase) return;
    replay.position++;
    if (replay.position < replay.frames.length - 1) replayTimer = setTimeout(advance, delay);
    renderReplay(id);
  };
  replayTimer = setTimeout(advance, delay);
  renderReplay(id);
}

function replayChart(rows, calls, id) {
  const figure = el("div", "replay-trace");
  const caption = id === "e24" ? "Search score by evaluations" : "Search score by WFC calls";
  const chart = el("canvas", "replay-curve");
  const w = 680, h = 130, left = 48, right = w - 16, top = 10, bottom = h - 28;
  chart.setAttribute("role", "img");
  chart.setAttribute("aria-label", caption + " · " + number(calls) + " recorded evaluations");
  const ctx = sizeCanvas(chart, w, h);
  // Override the renderer's pixel sizing so the trace scales on narrow screens.
  chart.style.width = "";
  chart.style.height = "";
  ctx.font = "15px system-ui";
  ctx.lineWidth = 1;
  ctx.strokeStyle = palette.border;
  ctx.fillStyle = palette.muted;
  const x = value => left + (right - left) * value / 1000;
  const y = value => bottom - (bottom - top) * value;
  for (const score of [0, 0.5, 1]) {
    ctx.beginPath(); ctx.moveTo(left, y(score)); ctx.lineTo(right, y(score)); ctx.stroke();
    ctx.fillText(score.toFixed(1), 5, y(score) + 5);
  }
  ctx.textAlign = "center";
  for (const n of [0, 250, 500, 750, 1000]) ctx.fillText(number(n), x(n), h - 5);
  for (const [i, row] of rows.entries()) {
    const trace = (row.search ?? []).filter(point => point.calls <= calls);
    if (!trace.length) continue;
    const color = palette[REPLAY_COLORS[i]];
    ctx.strokeStyle = color; ctx.fillStyle = color; ctx.lineWidth = 2.5;
    ctx.beginPath();
    for (const [j, p] of trace.entries()) {
      if (j) ctx.lineTo(x(p.calls), y(p.score));
      else ctx.moveTo(x(p.calls), y(p.score));
    }
    ctx.stroke();
    const last = trace.at(-1);
    ctx.beginPath(); ctx.arc(x(last.calls), y(last.score), 3, 0, 2 * Math.PI); ctx.fill();
  }
  figure.append(el("h3", "", caption), chart);
  return figure;
}

function replayMap(label, grid, domain, changed = []) {
  const figure = el("figure");
  figure.append(el("figcaption", "", label));
  if (grid) {
    const canvas = newCanvas(grid.length);
    canvas.setAttribute("role", "img");
    canvas.setAttribute("aria-label", label);
    drawGrid(canvas, grid, domain, grid.length === 16 ? 5 : grid.length === 8 ? 8 : 11, changed);
    figure.append(canvas);
  } else {
    figure.append(el("div", "replay-empty-map muted", "No map generated"));
  }
  return figure;
}

function replayScene(id, replay, frame) {
  const { data } = replay, groupSize = REPLAY_PLAN[id].group;
  const details = data.runs.slice(frame.group, frame.group + groupSize);
  const conditions = data.conditions.slice(frame.group, frame.group + groupSize);
  const heading = el("div", "replay-subhead");
  const first = conditions[0];
  const title = id === "e24" ? `${titleCase(first.domain)} · ${REP_NAMES[first.representation]}` : "Search and validation";
  const seed = details[0].seed;
  const context = frame.stage === "ready" ? "Ready to review the recorded search." :
    frame.stage === "search" ? `${number(frame.calls)} / 1,000 ${id === "e24" ? "evaluations" : "WFC calls"}` :
    frame.stage === "validation" ? `Held-out attempt ${frame.at} / ${first.attempts}` :
    frame.stage === "seed-complete" ? "Recorded example complete. Its results now count in the summary." :
    frame.completed === data.runs.length ? "All recorded seeds are included in the final results below." :
    "The remaining recorded seeds are being added to the summary below.";
  heading.append(el("h2", "", title), el("p", "muted", `Example seed ${seed} · ${context}`));
  const lanes = el("div", "replay-grid");
  for (const [i, row] of details.entries()) {
    const { label, domain } = conditions[i];
    const lane = el("div", "metric-card replay-lane");
    const color = el("i", "swatch");
    color.setAttribute("aria-hidden", "true");
    color.style.background = palette[REPLAY_COLORS[i]];
    const name = el("h3", "replay-lane-heading");
    name.append(color, el("span", "", label));
    const point = row.search?.findLast(item => item.calls <= frame.calls);
    lane.append(name, el("p", "facts", point ? `${row.condition === "racing" ? "Incumbent estimate" : "Best search score"} ${fmt(point.score)}` :
      row.searchCalls ? "Search not started" : "Fixed random input · no search"));
    const maps = el("div", "replay-maps");
    const addMap = (...params) => {
      if (maps.children.length) maps.append(el("span", "map-arrow", "→"));
      maps.append(replayMap(...params));
    };
    if (row.input && (!row.searchCalls || frame.calls >= row.searchCalls)) addMap("Selected input", row.input, domain);
    const sample = row.samples?.findLast(item => item.at <= frame.at);
    if (sample) {
      lane.append(el("p", "facts", sample.status === "success" ?
        `Seed ${sample.seed} · score ${fmt(sample.score)}${sample.placement ? ` · placement ${sample.placement}` : ""}` :
        `Seed ${sample.seed} · WFC ${sample.status}`));
      if (id === "e38" && sample.raw) {
        const changed = [];
        sample.level?.forEach((tiles, y) => tiles.forEach((tile, x) => {
          if (tile !== sample.raw[y][x]) changed.push([y, x]);
        }));
        addMap("WFC terrain", sample.raw, domain);
        addMap("After placement", sample.level, domain, changed);
      } else {
        addMap("Held-out level", sample.level, domain);
      }
    } else if (row.searchCalls && frame.calls >= row.searchCalls && id !== "e38") {
      addMap(row.input ? "Selected search output" : "Selected map", row.level, domain);
    }
    if (maps.children.length) lane.append(maps);
    lanes.append(lane);
  }
  const scene = $("replayScene");
  scene.dataset.stage = frame.stage;
  scene.replaceChildren(heading, replayChart(details, frame.calls, id), lanes);
}

function replayMetrics(id, data, frame) {
  const rowsByCondition = new Map(data.conditions.map(c => [c.id, []]));
  for (const row of data.runs.slice(0, frame.completed)) rowsByCondition.get(row.condition).push(row);
  const sums = (rows, key) => rows.reduce((sum, row) => sum + (row[key] ?? 0), 0);
  const rate = (count, total) => total ? count / total : 0;
  const ratioText = (count, total) => total ? `${percent(count / total)} · ${number(count)} / ${number(total)}` : "—";
  const metrics = el("div", "metric-grid");
  if (id === "e39") {
    for (const [key, label] of [["connected", "Connected"], ["path16", "Connected · path ≥16"], ["path32", "Connected · path ≥32"]]) {
      metrics.append(metricCard(label, data.conditions.map((c, i) => {
        const rows = rowsByCondition.get(c.id), total = sums(rows, "attempts"), count = sums(rows, key);
        return resultBar(c.label, ratioText(count, total), rate(count, total), i);
      })));
    }
  } else if (id === "e38") {
    for (const [key, label] of [["solvable", "Statically solvable"], ["scoreSum", "Mean score"], ["wallVariety", "Wall variety"]]) {
      metrics.append(metricCard(label, data.conditions.map((c, i) => {
        let rows = rowsByCondition.get(c.id);
        if (key === "wallVariety") rows = rows.filter(row => row.wallVariety != null);
        const count = sums(rows, key), total = key === "wallVariety" ? rows.length : sums(rows, "attempts");
        const value = rate(count, total);
        const text = key === "solvable" ? ratioText(count, total) : total ? fmt(value) : "—";
        return resultBar(c.label, text, value, i);
      })));
    }
    const timing = data.conditions.filter(c => Number.isFinite(c.reportTimeMs) && c.reportTimeMs > 0);
    if (timing.length === data.conditions.length) {
      const max = Math.max(...timing.map(c => c.reportTimeMs));
      const done = frame.completed === data.runs.length;
      const card = metricCard("Time per distinct solvable level", timing.map((c, i) => resultBar(c.label,
        done ? `${c.reportTimeMs.toFixed(c.reportTimeMs < 10 ? 1 : 0)} ms` : "—", done ? c.reportTimeMs / max : 0, i)));
      card.append(el("p", "facts", "Original report machine · includes search"));
      metrics.append(card);
    }
  } else {
    metrics.className += " representation-grid";
    for (const domain of ["maze", "zelda"]) {
      const panel = el("div", "result-panel");
      panel.append(el("h3", "", titleCase(domain)));
      for (const [representation, label] of Object.entries(REP_NAMES)) {
        const conditions = data.conditions.filter(c => c.domain === domain && c.representation === representation);
        const card = metricCard(label, conditions.map((c, i) => {
          const rows = rowsByCondition.get(c.id);
          const average = rate(rows.reduce((sum, row) => sum + (row.scoreSum ?? 0) / (row.attempts || 1), 0), rows.length);
          return resultBar(c.label, rows.length ? `${fmt(average)} · ${rows.length}/30 seeds` : "—", average, i);
        }));
        if (data.conditions[frame.group].domain === domain && data.conditions[frame.group].representation === representation) {
          card.className += " replay-focus";
        }
        panel.append(card);
      }
      metrics.append(panel);
    }
  }
  return metrics;
}

function renderReplay(id) {
  const replay = replayStates[id];
  const data = replay.data, frame = replay.frames?.[replay.position];
  const done = frame?.completed === data?.runs.length && !!frame;
  const playing = replayTimer != null;
  const play = $("replayPlay"), scrub = $("replayScrub");
  play.disabled = !frame && !replay.error;
  play.textContent = replay.error ? "Retry" : playing ? "Pause" : done ? "Replay" : "Play";
  $("replayStep").disabled = !frame || done;
  scrub.disabled = !frame;
  scrub.max = frame ? replay.frames.length - 1 : 0;
  scrub.value = String(replay.position);
  $("replayError").hidden = !replay.error;
  $("replayError").textContent = replay.error ? `Could not load the recorded experiment. ${replay.error}` : "";
  $("replayStatus").textContent = frame ?
    `Recorded replay · ${number(frame.completed)} / ${number(data.runs.length)} seed runs shown` :
    (replay.error ? `Recording unavailable · ${replay.error}` : "Loading recorded experiment…");
  if (!frame) {
    $("replayScene").replaceChildren();
    $("replayResults").replaceChildren();
    delete $("replayScene").dataset.stage;
    scrub.removeAttribute("aria-valuetext");
    return;
  }
  scrub.setAttribute("aria-valuetext", `Frame ${replay.position + 1} of ${replay.frames.length} · ${frame.completed} seed runs shown`);
  replayScene(id, replay, frame);
  const attempts = data.runs.slice(0, frame.completed).reduce((sum, row) => sum + row.attempts, 0);
  $("replayResults").replaceChildren(el("h2", "", done ? "Final results" : "Results so far"),
    el("p", "muted replay-results-meta", `${number(frame.completed)} completed seed runs · ${number(attempts)} held-out attempts included`),
    replayMetrics(id, data, frame));
}

$("replayPlay").addEventListener("click", playReplay);
$("replayStep").addEventListener("click", () => seekReplay((replayStates[activeCase]?.position ?? 0) + 1));
$("replayScrub").addEventListener("input", e => seekReplay(Number(e.target.value)));

const showSpeed = () => {
  const speed = $("speed");
  $("speedLabel").textContent = `${SPEEDS[speed.value] / 1000} s / generation`;
  speed.style.setProperty("--played", `${100 * speed.value / (SPEEDS.length - 1)}%`);
};
$("speed").addEventListener("input", showSpeed);
showSpeed();
for (const button of document.querySelectorAll("[data-case]")) {
  button.addEventListener("click", () => {
    const id = button.dataset.case;
    if (id === activeCase) return;
    const hash = CASES[id].domain ? runHash({ domain: id, seed: seeds[id] }) : `#case=${id}`;
    history.pushState(null, "", `${location.pathname}${location.search}${hash}`);
    loadLabLink();
  });
}
$("seed").max = maxSeed;
$("seed").addEventListener("input", () => {
  draftTarget = null;
  setRunError();
  const seed = decimal($("seed").value, 0, maxSeed);
  if (seed != null) seeds[activeCase] = seed;
});

$("play").addEventListener("click", e => toggleLivePlayback(e.isTrusted));
$("step").addEventListener("click", () => stepTo((paint?.gen ?? state.gen) + 1));
$("end").addEventListener("click", seekEnd);
$("scrub").addEventListener("input", e => stepTo(Number(e.target.value)));
$("chartLegend").addEventListener("click", e => {
  const key = e.target.closest("[data-series]")?.dataset.series;
  if (!key) return;
  toggleSeries(key);
  $("chartLegend").querySelector(`[data-series="${key}"]`).focus();
});
window.addEventListener("resize", requestChart);
window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
  refreshPalette();
  if (state.views) {
    requestShow(paint?.gen ?? state.gen);
  }
  if (replayStates[activeCase]?.data) renderReplay(activeCase);
});
reducedMotion.addEventListener("change", e => {
  if (!e.matches) return;
  pause();
  if (replayTimer != null) {
    pauseReplay();
    renderReplay(activeCase);
  }
});
$("zoom").addEventListener("click", e => { if (e.target === e.currentTarget) e.currentTarget.close(); });
document.addEventListener("keydown", e => {
  if (!CASES[activeCase]?.domain || e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey ||
    document.activeElement?.closest("input, select, button, summary, textarea, a")) return;
  if (e.key !== " " && !state.views) return;
  const gen = paint?.gen ?? state.gen;
  switch (e.key) {
    case " ": if (!e.repeat) toggleLivePlayback(e.isTrusted); break;
    case "ArrowRight": stepTo(gen + 1); break;
    case "ArrowLeft": stepTo(gen - 1); break;
    case "Home": stepTo(0); break;
    case "End": seekEnd(); break;
    default: return;
  }
  e.preventDefault();
});
window.addEventListener("hashchange", loadLabLink);
loadLabLink();
