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
// Display names and CSS color variables of the searches a case runs.
const METHODS = {
  ea: { label: "Evolutionary search", short: "Evolutionary", color: "run-ea" },
  random: { label: "Random search", short: "Random", color: "run-random" },
  single: { label: "Single evaluation", short: "Single", color: "run-ea", note: "1 WFC score per input" },
  fixed5: { label: "Fixed five", short: "Fixed five", color: "run-fixed", note: "mean of 5 WFC scores per input" },
  racing: { label: "Racing", short: "Racing", color: "run-racing", note: "spare calls re-score the leaders" },
  uniform: { label: "No search", short: "No search", color: "muted" },
};
// What the final check counts for each level, as rows of the report's tables.
const MEASURES = {
  connected: { label: "Connected", short: "connected", pass: l => l.connected, count: row => row.connected ?? 0 },
  path16: { label: "Connected · path ≥16", short: "path ≥16", pass: l => l.connected && l.path >= 16, count: row => row.path16 ?? 0 },
  path32: { label: "Connected · path ≥32", short: "path ≥32", pass: l => l.connected && l.path >= 32, count: row => row.path32 ?? 0 },
  solvable: { label: "Solvable", short: "solvable", pass: l => l.solvable, count: row => row.solvable ?? 0 },
  score: { label: "Mean score", value: levels => levels.reduce((sum, l) => sum + l.score, 0) / levels.length,
    record: row => row.scoreSum / row.attempts },
  variety: { label: "Wall variety", value: levels => wallVariety(levels.filter(l => l.solvable).map(l => l.level)),
    record: row => row.wallVariety },
};
let REF = null, referenceLoad = null;
// runs[m].generations grow while the workers stream; total may shrink on cancel.
const emptyRun = () => ({ runs: {}, domain: "maze", gen: 0, total: 0, timer: null, views: null,
  reference: null, params: null, pending: null, cancelled: false, running: false, walls: null, revealed: 0 });
let state = emptyRun(), draftTarget = null, activeCase = null;
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

const fmt = x => (Math.abs(x) < 0.0005 ? 0 : x).toFixed(3); // no "-0.000"
const LIVE_GENERATIONS = 100; // playback frames of every live search
const PAPER_SEARCHES = { ea: { method: "ea", generations: 100 }, random: { method: "random", generations: 100 } };
// Cases 3 and 4 rerun the report's searches on its search seeds, and their final check uses the report's held-out seeds,
// so one run reproduces one row of the report's per-seed records.
const CASES = Object.freeze({
  maze: { title: "Maze · EA vs. Random", domain: "maze", searches: PAPER_SEARCHES, reference: true,
    checks: ["connected", "path32"] },
  zelda: { title: "Zelda · EA vs. Random", domain: "zelda", searches: PAPER_SEARCHES, reference: true, checks: ["solvable"] },
  e39: { report: "Table 1 · E39", title: "Maze re-evaluation", domain: "maze", seeds: [4000, 4029], callAxis: true,
    table: "Table 1", checks: ["connected", "path16", "path32"],
    searches: {
      single: { method: "ea", generations: 100 },
      fixed5: { method: "ea", evaluation: "repeat", repeats: 5, generations: 20 },
      racing: { method: "ea", evaluation: "racing", generations: 50 },
    },
    holdout: () => [5000, 100] },
  e38: { report: "Table 2 · E38", title: "Zelda with placement", domain: "zelda", seeds: [4100, 4129],
    table: "Table 2", checks: ["solvable", "score", "variety"], rows: ["uniform", "ea", "random"], extra: "random",
    timing: "Table 2's time per distinct solvable level (No search 2.3 ms, EA 19 ms) was measured on the report's " +
      "machine, search included, and is not recomputed here.",
    searches: {
      ea: { method: "ea", pipeline: "placement", generations: 100 },
      random: { method: "random", pipeline: "placement", generations: 100 },
    },
    holdout: seed => [5100 + (seed - 4100) * 100, 100] },
  e24: { report: "Table 3 · E24", title: "Search representation", seeds: [0, 29] },
});
const DEFAULT_SEEDS = Object.freeze({ maze: 25, zelda: 7, e39: 4000, e38: 4100 });
const seeds = { ...DEFAULT_SEEDS };
const maxSeed = Number.MAX_SAFE_INTEGER;
const seedRange = id => CASES[id].seeds ?? [0, maxSeed];
const decimal = (value, min, max) => {
  const n = /^\d+$/.test(value) ? Number(value) : NaN;
  return Number.isSafeInteger(n) && n >= min && n <= max ? n : null;
};
const settingKeyOf = run => `${run.params.domain}/${run.symmetry}/${run.input_periodic ? "wrap" : "open"}`;
const methods = () => Object.keys(state.runs);
const lastGen = () => state.total - 1;
const generationNumber = index => index + 1; // Display only; run records and links use zero-based indices.
// The 100 playback frames represent equal increments of the search budget. A method's result is visible
// only after the last call of its generation, which can take 10, 20 or 50 calls in Case 3.
const genCount = run => run.params.generations;
const checkpointFrame = (run, completed) => completed * LIVE_GENERATIONS / genCount(run) - 1;
const genAt = (run, frame) => Math.min(genCount(run), Math.floor((frame + 1) * genCount(run) / LIVE_GENERATIONS)) - 1;
// Frames before the next not-yet-computed checkpoint can display the previous result (or a placeholder).
const framesReady = run => Math.min(LIVE_GENERATIONS, Math.ceil(checkpointFrame(run, run.generations.length + 1)));
const available = () => methods().length ? Math.min(...methods().map(m => framesReady(state.runs[m]))) : 0;
const complete = () => methods().length > 0 && methods().every(m => state.runs[m].final);
const shownGeneration = (run, frame = state.gen) => run.generations[genAt(run, frame)];
const methodColor = m => palette[METHODS[m].color];
const callsAt = frame => (frame + 1) * 1000 / LIVE_GENERATIONS; // Case 3: every search spends 1,000 WFC calls
const frameText = frame => CASES[activeCase].callAxis ? `${number(callsAt(frame))} / 1,000 WFC calls` :
  `Generation ${generationNumber(frame)} / ${state.total}`;
const firstCheckpointNote = run => `First generation at ${number(callsAt(checkpointFrame(run, 1)))} WFC calls`;
const searchScoreLabel = m => m === "racing" ? "Incumbent estimate" : "Search score";

// Table 2's wall variety: turn each solvable level's wall mask to its smallest rotation or reflection, then average,
// over all ordered pairs of levels, the share of cells where exactly one of the two has a wall.
function wallVariety(levels) {
  const n = levels.length;
  if (n < 2) return null;
  const size = levels[0].length, counts = new Array(size * size).fill(0);
  for (const level of levels) {
    let best = null;
    for (let o = 0; o < 8; o++) {
      const mask = new Array(size * size);
      level.forEach((row, y) => row.forEach((tile, x) => {
        let ty = y, tx = o >= 4 ? size - 1 - x : x;
        for (let r = 0; r < o % 4; r++) [ty, tx] = [size - 1 - tx, ty];
        mask[ty * size + tx] = tile === 0 ? "1" : "0";
      }));
      const key = mask.join("");
      if (best == null || key < best) best = key;
    }
    for (let k = 0; k < best.length; k++) counts[k] += Number(best[k]);
  }
  return counts.reduce((sum, c) => sum + 2 * c * (n - c), 0) / (counts.length * n * (n - 1));
}
// Colors are read from the CSS variables once per theme, not once per tile.
const COLOR_NAMES = ["bg", "card", "text", "muted", "border", "ea", "random", "run-ea", "run-random", "run-fixed", "run-racing", "pass",
  "best-ring", "wall", "floor", "zelda-wall",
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
    title.innerHTML = `<span class="swatch" style="background:var(--${METHODS[m].color})"></span>${METHODS[m].short}`;
    title.title = `${METHODS[m].label}: ${m === "racing" ? searchScoreLabel(m) : "best so far"}`;
    const pipe = el("button", "pipeline"), input = newCanvas(4), level = newCanvas(size), arrow = el("span", "arrow", "↓");
    pipe.type = "button";
    pipe.title = "Enlarge input and output";
    pipe.addEventListener("click", () => openZoom(m));
    const v = { pipe, input, level, score: el("span", "score"), final: el("div", "final"), finalAt: null,
      notice: el("p", "pop-note muted") };
    pipe.append(input, arrow, level, v.score);
    card.append(title, pipe, v.final, v.notice);
    views.bests[m] = v;
    return card;
  }));
  $("population").replaceChildren(...methods().map(m => {
    const group = el("section", "population-group"), heading = el("div", "pop-heading");
    const title = el("h3", "", METHODS[m].label), grid = el("div", "population-grid"), note = el("span", "pop-note muted");
    group.style.setProperty("--swatch", `var(--${METHODS[m].color})`);
    heading.append(title, note);
    group.append(heading, grid);
    views.population[m] = { group, grid, note, individuals: null };
    return group;
  }));
  state.views = views;
}

function buildIndividuals(view, size, count) {
  const individuals = Array.from({ length: count }, () => {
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
  view.grid.replaceChildren(...individuals.map(v => v.card));
  return individuals;
}

// ---------- best-so-far cards ----------
// The maps take their size from the card (style.css), so they are drawn at that size in whole device pixels per
// cell, after the held-out lines that take room from them.
const cellFor = (canvas, n) => {
  const dpr = window.devicePixelRatio || 1;
  return Math.max(1, Math.floor(Math.min(canvas.clientWidth, canvas.clientHeight) * dpr / n)) / dpr;
};
function renderBests() {
  const end = state.gen === lastGen();
  for (const m of methods()) {
    const v = state.views.bests[m], run = state.runs[m], b = shownGeneration(run)?.best_so_far;
    const at = !end || !b ? "early" : state.cancelled ? "cancelled" : run.final ? "end" : "wait";
    if (v.finalAt !== at) {
      v.final.replaceChildren(...finalSummary(run.final, at));
      v.finalAt = at;
    }
    v.pipe.hidden = v.pipe.disabled = !b;
    v.notice.hidden = Boolean(b);
    if (!b) {
      v.notice.textContent = firstCheckpointNote(run);
      continue;
    }
    drawGrid(v.input, b.genotype, state.domain, cellFor(v.input, 4));
    drawGrid(v.level, b.level, state.domain, cellFor(v.level, run.level_size));
    v.score.textContent = fmt(b.fitness);
    v.score.title = searchScoreLabel(m);
  }
  if ($("zoom").open && $("zoom").dataset.method) drawZoom();
}

// The enlarged view follows the displayed generation, so playback keeps it current.
function drawZoom() {
  const zoom = $("zoom"), m = zoom.dataset.method, size = state.runs[m].level_size;
  const b = shownGeneration(state.runs[m])?.best_so_far;
  if (!b) {
    delete zoom.dataset.method;
    if (zoom.open) zoom.close();
    return false;
  }
  const at = CASES[activeCase].callAxis ? `${number(callsAt(state.gen))} WFC calls` : `generation ${generationNumber(state.gen)}`;
  paintZoom({ title: `${METHODS[m].short} · ${m === "racing" ? "incumbent" : "best"} after ${at}`,
    domain: state.domain, size, input: b.genotype, level: b.level, scoreText: `${searchScoreLabel(m)} ${fmt(b.fitness)}` });
  return true;
}

function paintZoom({ title, domain, size, input, level, scoreText }) {
  $("zoomTitle").textContent = title;
  $("zoomInputFigure").hidden = $("zoomArrow").hidden = !input;
  if (input) drawGrid($("zoomInput"), input, domain, 48);
  $("zoomLevel").dataset.n = size;
  drawGrid($("zoomLevel"), level, domain, 384 / size);
  $("zoomOutputLabel").textContent = `${size}×${size} ${input ? "output" : "map"}`;
  $("zoomScore").textContent = scoreText;
}

function openZoom(m) {
  $("zoom").dataset.method = m;
  if (drawZoom()) $("zoom").showModal();
}

// The held-out WFC seeds of the final check, as the run's first level and count.
const heldOutText = levels => `seeds ${levels[0].seed}–${levels.at(-1).seed}`;

// The final check regenerates the search's final elite on held-out seeds without reselecting it.
function finalSummary(result, at) {
  if (at === "early") return [];
  if (at === "wait") return [el("p", "muted", "Checking on new seeds…")];
  if (at === "cancelled") return [el("p", "muted", "Final check not run")];
  const line = (className, text, title) => {
    const p = el("p", className, text);
    p.title = title;
    return p;
  };
  return [
    line("final-label", `Held-out ${fmt(result.mean)}`, `Mean score on new WFC ${heldOutText(result.levels)}`),
    ...CASES[activeCase].checks.filter(key => MEASURES[key].pass).map(key => {
      const count = result.levels.filter(MEASURES[key].pass).length;
      return line("facts", `${count}/${result.levels.length} ${MEASURES[key].short}`,
        `${MEASURES[key].label} levels`);
    }),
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
  const L = 46, R = CASES[activeCase].callAxis ? 22 : 12, T = 10, B = 44;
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
  if (CASES[activeCase].callAxis) {
    for (let calls = 200; calls <= 1000; calls += 200) ctx.fillText(number(calls), sx(calls / 10 - 1), h - B + 6);
    ctx.fillText("WFC calls", L + (w - L - R) / 2, h - 18);
  } else {
    const xstep = n > 200 ? 100 : n > 50 ? 20 : n > 12 ? 5 : 1;
    ctx.fillText(1, sx(0), h - B + 6);
    for (let g = Math.max(2, xstep); g <= n; g += xstep) ctx.fillText(g, sx(g - 1), h - B + 6);
    ctx.fillText("generation", L + (w - L - R) / 2, h - 18);
  }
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
    const run = state.runs[m], color = methodColor(m), last = genAt(run, state.gen);
    const scores = run.generations.slice(0, last + 1).map(g => g.record.best_so_far);
    chartLine(ctx, scores, g => sx(checkpointFrame(run, g + 1)), sy, color, 3, []);
    // Mark the latest completed checkpoint, including when there is only one point and no line yet.
    if (CASES[activeCase].callAxis && scores.length) {
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(sx(checkpointFrame(run, scores.length)), sy(scores.at(-1)), 3, 0, 2 * Math.PI);
      ctx.fill();
    }
  }
  ctx.strokeStyle = palette.muted;
  ctx.setLineDash([2, 4]);
  ctx.beginPath(); ctx.moveTo(sx(state.gen), T); ctx.lineTo(sx(state.gen), h - B); ctx.stroke();
  ctx.setLineDash([]);
  const legend = legendHTML(band, paper);
  if (legend !== chartLegend) $("chartLegend").innerHTML = chartLegend = legend;
}

function legendHTML(band, paper) {
  const { domain, seed } = state.runs[methods()[0]].params;
  const name = m => m === "ea" ? "EA" : m === "racing" ? `Racing · ${searchScoreLabel(m)}` : METHODS[m].short;
  const item = (layer, m, color, label, title) =>
    `<button type="button" class="legend-item" data-series="${layer}:${m}" aria-pressed="${shown(layer, m)}" title="${title}">` +
    `<span style="color:var(--${color})">${LINE_SAMPLES[layer]}</span>${label}</button>`;
  const group = (head, layer, color, label, title) => `<div class="legend-group"><span class="legend-head">${head}</span>` +
    methods().map(m => item(layer, m, color(m), label(m), title(m))).join("") + "</div>";
  const runs = band && REF.search_seeds[1] - REF.search_seeds[0] + 1;
  const hasRacing = methods().includes("racing");
  return group(`seed ${seed} · ${hasRacing ? "search scores" : "best so far"}`, "run", m => METHODS[m].color, name,
      m => m === "racing" ? "Incumbent estimate after re-evaluation. It can increase or decrease." :
        `Highest search score of this ${METHODS[m].label.toLowerCase()} so far, as the search measures it`) +
    (band ? group(`${runs} runs median · 25–75%`, "band", m => m, name,
      m => `${METHODS[m].label} in ${band.source}: median best so far over ${runs} runs, band from the 25th to the 75th percentile`) : "") +
    (paper ? group(`Paper · Fig. ${domain === "maze" ? 2 : 3}`, "paper", m => m, name,
      m => `${METHODS[m].label} curve read from the paper's figure (one run)`) : "") +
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
  const calls = CASES[activeCase].callAxis;
  $("popTitle").textContent = calls ? `Populations after ${number(callsAt(state.gen))} WFC calls` :
    `Generation ${generationNumber(state.gen)} population`;
  $("popNote").textContent = "";
  for (const m of methods()) {
    const run = state.runs[m], index = genAt(run, state.gen), g = shownGeneration(run), view = state.views.population[m];
    view.grid.hidden = !g;
    if (!g) {
      delete view.group.dataset.generation;
      view.note.textContent = firstCheckpointNote(run);
      continue;
    }
    view.group.dataset.generation = index;
    if (calls) view.note.textContent = `generation ${generationNumber(index)} / ${genCount(run)} · ${METHODS[m].note}`;
    view.individuals ??= buildIndividuals(view, run.level_size, g.individuals.length);
    g.individuals.forEach((ind, k) => {
      const v = view.individuals[k], [kind, label, detail] = originText(run, ind, index);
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

// ---------- Cases 3 and 4: from one final check to the report's table ----------
// The final check shows each best input's held-out levels one by one; the table then places this search seed's counts
// among the 30 recorded search seeds whose totals are the report's numbers.
const tables = {};
let measure = null, revealTimer = null;
const tableRows = spec => spec.rows ?? Object.keys(spec.searches);
const heat = (cell, ratio) => cell.style.setProperty("--heat", `${Math.round(ratio * 60)}%`);
const cellText = (key, value) => MEASURES[key].pass ? String(value) : value == null ? "—" : value.toFixed(2).replace(/^0/, "");

function openTable(id) {
  const spec = CASES[id];
  $("reportPanel").hidden = !spec.table;
  if (!spec.table) return;
  $("measures").replaceChildren(el("span", "", "Table row"), ...spec.checks.map(key => {
    const button = el("button", "", MEASURES[key].label);
    button.type = "button";
    button.dataset.measure = key;
    return button;
  }));
  const table = tables[id] ??= {};
  if (!table.data && !table.loading) {
    table.loading = true;
    table.error = "";
    const version = scriptVersion ? `?v=${encodeURIComponent(scriptVersion)}` : "";
    fetch(`replays/${id}.json${version}`).then(response => {
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return response.json();
    }).then(body => {
      table.data = body;
      table.rows = new Map(body.runs.map(row => [`${row.condition}/${row.seed}`, row]));
    }).catch(err => {
      table.error = err.message;
    }).finally(() => {
      table.loading = false;
      if (activeCase === id) renderReport();
    });
  }
  renderReport();
}

function renderReport() {
  if (!CASES[activeCase].table) return;
  for (const button of $("measures").querySelectorAll("button")) button.setAttribute("aria-pressed", String(button.dataset.measure === measure));
  renderWalls();
  renderMatrix();
}

// Live values of one search's final check, counted over the levels revealed so far.
function liveValue(m, key, upTo = Infinity) {
  const levels = state.runs[m].final.levels.slice(0, upTo), M = MEASURES[key];
  return M.pass ? levels.filter(M.pass).length : M.value(levels);
}

function startReveal() {
  const total = state.runs[methods()[0]].final.levels.length, current = state;
  buildWalls();
  const step = () => {
    current.revealed = Math.min(total, current.revealed + 2);
    renderReport();
    if (current.revealed < total) revealTimer = setTimeout(step, 25);
  };
  if (reducedMotion.matches) {
    current.revealed = total;
    renderReport();
  } else step();
}

function buildWalls() {
  const size = state.runs[methods()[0]].level_size, cell = size === 8 ? 3 : 2;
  state.walls = Object.fromEntries(methods().map(m => {
    const run = state.runs[m], card = el("article", "wall-card"), title = el("h3"), from = el("div", "wall-input");
    const input = newCanvas(4), wall = el("div", "level-wall"), tally = el("p", "wall-tally");
    title.innerHTML = `<span class="swatch" style="background:var(--${METHODS[m].color})"></span>${METHODS[m].label}`;
    const genotype = run.generations.at(-1).best_so_far.genotype;
    drawGrid(input, genotype, state.domain, 7);
    input.title = "Best input of the search";
    from.append(input, el("span", "muted", `→ WFC with ${run.final.levels.length} new seeds`));
    const tiles = run.final.levels.map((level, k) => {
      const canvas = newCanvas(size);
      canvas.dataset.k = k;
      canvas.title = heldOutTitle(level);
      drawGrid(canvas, level.level, state.domain, cell);
      return canvas;
    });
    wall.append(...tiles);
    wall.addEventListener("click", e => {
      const k = e.target.dataset.k;
      if (k == null) return;
      const level = run.final.levels[k];
      delete $("zoom").dataset.method;
      paintZoom({ title: `${METHODS[m].short} · held-out seed ${level.seed}`, domain: state.domain, size, input: genotype,
        level: level.level, scoreText: heldOutTitle(level) });
      $("zoom").showModal();
    });
    card.append(title, from, wall, tally);
    return [m, { card, tiles, tally }];
  }));
  $("checkWalls").replaceChildren(...methods().map(m => state.walls[m].card));
}

function heldOutTitle(level) {
  const facts = !level.level ? ["WFC failed"] : state.domain === "maze" ?
    [level.connected ? `connected · longest path ${level.path}` : "not connected"] :
    [level.solvable ? "solvable" : "not solvable"];
  return [`Seed ${level.seed}`, `score ${fmt(level.score)}`, ...facts].join(" · ");
}

function renderWalls() {
  const spec = CASES[activeCase], [start, count] = spec.holdout(state.params?.seed ?? seeds[activeCase]);
  const seedsText = `WFC seeds ${start}–${start + count - 1}`;
  if (!state.walls) {
    $("checkWalls").replaceChildren();
    $("checkNote").textContent = state.running ? `Each best input will generate ${count} levels on ${seedsText} after the search.` :
      `Final check shows ${count} levels per best input on ${seedsText}.`;
    return;
  }
  const M = MEASURES[measure], shown = state.revealed;
  $("checkNote").textContent = `Each best input generated ${count} levels with ${seedsText}. Click a level to enlarge it.`;
  for (const m of methods()) {
    const { tiles, tally } = state.walls[m], levels = state.runs[m].final.levels;
    tiles.forEach((tile, k) => {
      tile.hidden = k >= shown;
      tile.classList.toggle("pass", Boolean(M.pass?.(levels[k])));
      tile.classList.toggle("dim", Boolean(M.pass) && !M.pass(levels[k]));
    });
    const value = liveValue(m, measure, shown), done = shown === levels.length;
    tally.textContent = M.pass ? `${value} / ${shown} ${M.short}${done ? "" : " so far"}` :
      `${M.label} ${done || measure === "score" ? fmt(value) : "…"}` +
      (measure === "variety" && done ? ` over ${liveValue(m, "solvable")} solvable levels` : "");
  }
}

function renderMatrix() {
  const spec = CASES[activeCase], table = tables[activeCase], M = MEASURES[measure];
  $("tableTitle").textContent = `${spec.table}: 30 search seeds × 100 new seeds`;
  if (!table?.data) {
    $("seedMatrix").replaceChildren();
    $("tableNote").textContent = table?.error ? `Could not load the recorded searches. ${table.error}` : "Loading the recorded searches…";
    $("tableSum").textContent = "";
    return;
  }
  const [lo, hi] = spec.seeds, current = state.params?.seed ?? seeds[activeCase];
  const live = state.walls && state.revealed === state.runs[methods()[0]].final.levels.length;
  const list = Array.from({ length: hi - lo + 1 }, (_, k) => lo + k);
  const head = el("tr");
  head.append(el("th", "", "Search seed"), ...list.map(seed => {
    const th = el("th"), button = el("button", "", String(seed));
    button.type = "button";
    button.dataset.seed = seed;
    button.title = seed === current ? "This run's search seed" : `Open search seed ${seed}`;
    th.classList.toggle("current", seed === current);
    th.append(button);
    return th;
  }), el("th", "", "All 30"));
  const body = tableRows(spec).map(m => {
    const tr = el("tr"), name = el("th");
    name.innerHTML = `<span class="swatch" style="background:var(--${METHODS[m].color})"></span>${METHODS[m].label}` +
      (m === spec.extra ? ` <small class="muted">not in ${spec.table}</small>` : "");
    tr.append(name);
    let count = 0, attempts = 0;
    const values = [];
    for (const seed of list) {
      const row = table.rows.get(`${m}/${seed}`), td = el("td");
      const value = M.pass ? M.count(row) : M.record(row);
      td.textContent = cellText(measure, value);
      heat(td, M.pass ? value / row.attempts : value ?? 0);
      td.classList.toggle("current", seed === current);
      if (seed === current && live && state.runs[m]) {
        const mine = cellText(measure, liveValue(m, measure));
        td.classList.add(mine === td.textContent ? "match" : "differs");
        td.title = `This run: ${mine} · recorded: ${td.textContent}`;
      }
      count += value ?? 0;
      attempts += row.attempts;
      if (value != null) values.push(value);
      tr.append(td);
    }
    const total = el("td", "total", M.pass ? `${percent(count / attempts)} · ${number(count)} / ${number(attempts)}` :
      fmt(values.reduce((a, b) => a + b, 0) / values.length));
    tr.append(total);
    return tr;
  });
  const thead = el("thead"), tbody = el("tbody");
  thead.append(head);
  tbody.append(...body);
  $("seedMatrix").replaceChildren(thead, tbody);
  $("tableNote").textContent = `Each column is one search on its own seed. Each cell ` + (M.pass ?
    `counts how many of its best input's 100 new levels are ${M.short.replace("path", "connected with a path")}` :
    `is the ${M.label.toLowerCase()} of its best input's 100 new levels`) + `. The highlighted column, seed ${current}, is the search above` +
    (live ? "; a tick means the live run matched the recording." : ". Its live values are checked when the final check ends.") +
    (spec.extra ? " No search uses one random input per seed and is recorded only." : "");
  $("tableSum").textContent = M.pass ?
    `The last column adds the 30 counts in a row: levels that are ${M.short.replace("path", "connected with a path")} out of ` +
      `30 × 100 = 3,000. These are ${spec.table}'s percentages.` :
    `The last column averages the 30 cells in a row, as ${spec.table} does.` + (measure === "variety" ?
      " Wall variety is the share of cells where two solvable levels differ in having a wall, averaged over all pairs " +
      "after each level is turned to a standard orientation." : "") + (spec.timing ? ` ${spec.timing}` : "");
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
    // Links from before the case list only described the two Figure 1 searches.
    const fixed = { method: "both", setting: "8/wrap", gens: String(LIVE_GENERATIONS), pipeline: "standard", evals: "single" };
    const allowed = ["domain", "preset", "seed", "gen", "view", "run", ...Object.keys(fixed)];
    if (!CASES[id].reference || (preset != null && preset !== id) || [...h.keys()].some(key => !allowed.includes(key)) ||
        Object.entries(fixed).some(([key, expected]) => h.has(key) && h.get(key) !== expected)) {
      throw new Error("This link's settings are not available in the five report cases.");
    }
  } else {
    const allowed = canonical ? live ? ["case", "seed", "gen"] : ["case"] : ["view"];
    if ([...h.keys()].some(key => !allowed.includes(key) || h.getAll(key).length !== 1)) {
      throw new Error("Only the seed and playback generation can be set for a Figure 1 case.");
    }
  }
  const seed = h.has("seed") ? decimal(h.get("seed"), ...seedRange(id)) : legacy ? preset == null ? 0 : DEFAULT_SEEDS[id] : null;
  if (h.has("seed") && seed == null) throw new Error("Invalid search seed.");
  const gen = h.has("gen") ? decimal(h.get("gen"), 0, LIVE_GENERATIONS - 1) : null;
  if (h.has("gen") && gen == null) throw new Error("Invalid playback generation for this search.");
  return { id, seed, gen };
}

function settingsFor(id) {
  if (CASES[id].reference) {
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
      ["Search", "EA · 10 candidates per generation"],
      ["Budget", "1,000 WFC calls per search"],
      ["Search seeds", "4000–4029"],
      ["Final check", "100 new seeds per input"],
    ];
  }
  return id === "e38" ? [
    ["Level", "16×16 · WFC symmetry 8"],
    ["After WFC", "Place player, key and door"],
    ["Search", "100 generations × 10 candidates"],
    ["Search seeds", "4100–4129"],
    ["Final check", "100 new seeds per input"],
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
}

function seedOptions(id) {
  const [min, max] = seedRange(id);
  return Array.from({ length: max - min + 1 }, (_, k) => {
    const value = String(min + k), option = el("option", "", value);
    option.value = value;
    return option;
  });
}

// The line under the title says whether the shown results are computed now or read from the report's recording.
function setCaseMode(recorded, note) {
  const mode = $("caseMode");
  mode.dataset.mode = recorded ? "recorded" : "live";
  mode.replaceChildren(el("b", "", recorded ? "Recorded replay" : "Live run"), ` · ${note}`);
}

function selectCase(id, seed = null, gen = null) {
  const changed = activeCase !== id;
  if (changed) {
    if ($("zoom").open) $("zoom").close();
    pauseReplay();
    resetLive();
  }
  activeCase = id;
  draftTarget = gen;
  const spec = CASES[id];
  $("caseTitle").textContent = spec.title;
  $("caseKicker").textContent = spec.report ?? "";
  $("caseKicker").hidden = !spec.report;
  $("caseSettings").replaceChildren(...settingsFor(id).map(([label, value]) => {
    const item = el("div");
    item.append(el("dt", "", label), el("dd", "", value));
    return item;
  }));
  $("liveCase").hidden = !spec.domain;
  $("replayCase").hidden = Boolean(spec.domain);
  $("chartTitle").textContent = spec.callAxis ? "Search score over WFC calls" : "Fitness over generations";
  $("bestTitle").textContent = spec.callAxis ? "Best so far / incumbent" : "Best so far";
  showSpeed();
  for (const button of document.querySelectorAll("[data-case]")) {
    if (button.dataset.case === id) button.setAttribute("aria-current", "true");
    else button.removeAttribute("aria-current");
  }
  if (spec.domain) {
    setCaseMode(false, spec.table ? `computed in your browser, then compared with the recorded ${spec.table}` :
      "computed in your browser");
    if (seed != null) seeds[id] = seed;
    const reportSeed = $("reportSeed");
    const [min, max] = seedRange(id);
    $("seed").hidden = Boolean(spec.table);
    reportSeed.hidden = !spec.table;
    $("seedLabel").htmlFor = spec.table ? "reportSeed" : "seed";
    if (spec.table) {
      reportSeed.replaceChildren(...seedOptions(id));
      reportSeed.value = String(seeds[id]);
    } else {
      [$("seed").min, $("seed").max] = [min, max];
      $("seed").value = String(seeds[id]);
    }
    requestProgress();
    if (changed) measure = spec.checks[0];
    openTable(id);
    launchDraft(gen ?? LIVE_GENERATIONS - 1);
  } else if (changed) openReplay(id);
}

const seedControl = () => $(CASES[activeCase].table ? "reportSeed" : "seed");
const seedError = () => `Seed must be a whole number from ${seedRange(activeCase).join(" to ")}.`;

function draftParams() {
  const seed = decimal(seedControl().value, ...seedRange(activeCase));
  if (seed == null) throw new Error(seedError());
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
  const label = frameText(state.gen);
  const scrub = $("scrub");
  scrub.value = state.gen;
  scrub.setAttribute("aria-valuetext", label);
  paintScrub();
  $("genLabel").textContent = label;
  renderPopulation();
  renderBests();
  renderChart();
  if (CASES[activeCase].table && !state.walls && state.gen === lastGen() && complete()) startReveal();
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

function needsLiveRun() {
  const seed = decimal(seedControl().value, ...seedRange(activeCase));
  return !state.running && (!state.params || state.cancelled || seed !== state.params.seed);
}

// Step and Final check can start the search without starting playback.
function canStartManually() {
  return Boolean(CASES[activeCase]?.domain) && needsLiveRun();
}

function stepLive() {
  if (canStartManually()) { launchDraft(0); return; }
  const gen = paint?.gen ?? state.gen;
  const ready = available();
  const next = state.pending?.final || !ready || gen >= lastGen() ? 0 : gen + 1;
  if (next < ready) stepTo(next);
  else if (state.running) {
    pause(false);
    state.pending = { gen: next, final: false };
    requestProgress();
    writeHash(next);
  }
}

function seekEnd() {
  if (canStartManually()) { launchDraft(LIVE_GENERATIONS - 1); return; }
  if (!state.total) return;
  if (!state.running) { stepTo(lastGen()); return; }
  pause(false);
  state.pending = { gen: lastGen(), final: true };
  requestProgress();
  writeHash(lastGen());
}

function clearRunViews() {
  clearTimeout(revealTimer);
  for (const id of ["bests", "population", "chartLegend", "checkWalls"]) $(id).replaceChildren();
  $("popTitle").textContent = "Population";
  $("popNote").textContent = "Press Play, Step, or Final check to start the search.";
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
  const manualStart = canStartManually();
  if (first) {
    buildViews();
    paint = { gen: state.gen };
    if (!state.pending) writeHash(state.gen);
  } else if (!state.views) {
    $("popNote").textContent = state.running ? (state.pending?.final ? "Computing the final check…" : "Computing the first generation…") :
      "Press Play, Step, or Final check to start the search.";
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
  $("step").disabled = !manualStart && !state.running && (ready === 0 || lastGen() === 0);
  const end = $("end");
  end.disabled = !manualStart && (!state.total || (ready === 0 && !state.running));
  const cancelled = state.cancelled && !manualStart;
  end.textContent = cancelled ? "Last generation" : "Final check";
  end.title = cancelled ? "Jump to the last recorded generation" : "Jump to the last generation and its held-out evaluation";
}

async function start(params, target = null) {
  if (state.running) return;
  pause(false);
  const spec = CASES[params.domain], { domain } = spec, { seed } = params, list = Object.keys(spec.searches);
  const [holdout_start, holdout] = spec.holdout?.(seed) ?? [];
  const runs = {};
  for (const m of list) {
    const p = { domain, seed, symmetry: 8, input_periodic: true, ...spec.searches[m], ...(holdout && { holdout_start, holdout }) };
    runs[m] = { params: p, generations: [], final: null, level_size: domain === "maze" ? 8 : 16,
      symmetry: p.symmetry, input_periodic: p.input_periodic };
  }
  const token = ++runToken;
  const pending = target == null ? null : { gen: target, final: target === LIVE_GENERATIONS - 1 };
  const reference = () => spec.reference ? referenceFor(runs[list[0]]) : {};
  const current = state = { ...emptyRun(), runs, domain, total: LIVE_GENERATIONS, pending, running: true,
    reference: reference(), params };
  setRunError();
  clearRunViews();
  renderReport();
  requestProgress();
  writeHash(target);
  if (!pending) play();
  if (spec.reference) loadReference().then(ref => {
    if (!ref || state !== current) return;
    current.reference = reference();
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

function launchDraft(target = draftTarget) {
  try {
    const params = draftParams();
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
  if (needsLiveRun()) {
    if (allowStart) launchDraft();
    return;
  }
  play();
}

// ---------- recorded and live Table 3 comparisons ----------
const replayStates = {};
let replayTimer = null;
const percent = value => `${(value * 100).toFixed(1).replace(/\.0$/, "")}%`;
const number = value => value.toLocaleString("en-US");
const titleCase = name => name[0].toUpperCase() + name.slice(1);
const REP_NAMES = { direct: "Direct maps", wfc_symmetry1: "WFC · symmetry 1", wfc_symmetry8: "WFC · symmetry 8" };
const E24_ALGORITHMS = ["ea", "random", "ga", "es"];
const E24_PLAN = ["maze", "zelda"].flatMap(domain => Object.keys(REP_NAMES).flatMap(rep =>
  E24_ALGORITHMS.map(method => `${domain}/${rep}/${method}`)));
const E24_SIZE = E24_PLAN.length, E24_ARCHIVED_SEED = 0;
const e24Buttons = document.querySelectorAll("[data-e24-domain], [data-e24-rep]");
const REPLAY_COLORS = ["ea", "random", "bat", "door"];

const finiteScore = n => Number.isFinite(n) && n >= 0 && n <= 1;

function checkReplay(id, data) {
  const [min, max] = seedRange(id);
  if (data?.version !== 2 || data.case !== id || data.conditions?.length !== E24_SIZE || data.runs?.length !== E24_SIZE * (max - min + 1)) {
    throw new Error("Unexpected recording format.");
  }
  if (!data.conditions.every((c, i) => c?.id === E24_PLAN[i] && c.id.startsWith(`${c.domain}/${c.representation}/`))) {
    throw new Error("Unexpected Table 3 conditions.");
  }
  for (const [i, run] of data.runs.entries()) {
    const condition = data.conditions[i % E24_SIZE];
    const seed = min + Math.floor(i / E24_SIZE);
    const searchCalls = 1000;
    const attempts = condition?.representation === "direct" ? 0 : 30;
    if (!condition || !run || typeof condition.id !== "string" || typeof condition.label !== "string" ||
        !["maze", "zelda"].includes(condition.domain) || !Object.hasOwn(REP_NAMES, condition.representation) ||
        run.condition !== condition.id || run.seed !== seed || condition.searchCalls !== searchCalls ||
        run.searchCalls !== searchCalls || condition.attempts !== attempts || run.attempts !== attempts ||
        !finiteScore((run.scoreSum ?? 0) / (attempts || 1)) ||
        (run.wallVariety != null && !finiteScore(run.wallVariety))) throw new Error("Invalid recorded experiment result.");
    const counts = ["path32", "path16", "connected"].map(key => run[key] ?? 0);
    const solvable = run.solvable ?? 0, distinct = run.distinct ?? 0;
    if (![...counts, solvable, distinct].every(n => Number.isInteger(n) && n >= 0 && n <= attempts) ||
        counts[0] > counts[1] || counts[1] > counts[2] || distinct > solvable) throw new Error("Invalid recorded counts.");
    if (seed !== E24_ARCHIVED_SEED) {
      if (run.search || run.samples || run.input || run.level) throw new Error("Unexpected extra replay frames.");
    } else checkE24Frames(condition, run, seed);
  }
  return data;
}

function checkE24Frames(condition, run, seed) {
  const { searchCalls, attempts } = condition;
  const [size, maxTile] = condition.domain === "maze" ? [8, 1] : [16, 7];
  const validGrid = (grid, width) => grid === undefined || (Array.isArray(grid) && grid.length === width &&
    grid.every(row => Array.isArray(row) && row.length === width && row.every(tile => Number.isInteger(tile) && tile >= 0 && tile <= maxTile)));
  if (run?.condition !== condition.id || run.seed !== seed || run.searchCalls !== searchCalls || run.attempts !== attempts ||
      !finiteScore((run.scoreSum ?? 0) / (attempts || 1))) throw new Error("Invalid Table 3 search result.");
  const points = run.search, samples = run.samples ?? [];
  if (!Array.isArray(points) || points.length !== searchCalls / 100 ||
      !points.every((p, j) => p?.calls === (j + 1) * 100 && finiteScore(p.score) && validGrid(p.level, size) &&
        (attempts ? p.input && validGrid(p.input, 4) && (p.level || p.score === 0) : p.level && !p.input)) ||
      !validGrid(run.input, 4) || (attempts && !run.input) || !validGrid(run.level, size) ||
      !Array.isArray(samples) || samples.length !== attempts || !samples.every((s, j) =>
        s?.at === j + 1 && s.seed === 30 + j && finiteScore(s.score) && typeof s.status === "string" &&
        validGrid(s.raw, size) && validGrid(s.level, size) && (s.status === "success" ? Boolean(s.level) : !s.level && s.score === 0))) {
    throw new Error("Invalid Table 3 search or validation frames.");
  }
  return run;
}

function pauseReplay() {
  if (replayTimer != null) clearTimeout(replayTimer);
  replayTimer = null;
}

function openReplay(id) {
  const replay = replayStates[id] ??= { position: 0, cache: new Map() };
  if (replay.data) {
    const { domain = "maze", representation = "wfc_symmetry8", seed = E24_ARCHIVED_SEED } = replay.e24 ?? {};
    setE24Group(replay, domain, representation, seed);
    return;
  }
  renderReplay(id);
  if (replay.loading || replay.error) return;
  replay.loading = true;
  const version = scriptVersion ? `?v=${encodeURIComponent(scriptVersion)}` : "";
  fetch(`replays/${id}.json${version}`).then(response => {
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.json();
  }).then(body => {
    replay.data = checkReplay(id, body);
    if (activeCase === id) setE24Group(replay, "maze", "wfc_symmetry8", E24_ARCHIVED_SEED);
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
  const delay = 500;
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

function setE24Group(replay, domain, representation, seed) {
  pauseReplay();
  if ($("zoom").open) $("zoom").close();
  if (replay.e24?.computing && replay.e24.token === runToken) cancelSearch();
  const data = replay.data;
  const first = data.conditions.findIndex(c => c.domain === domain && c.representation === representation);
  const count = E24_ALGORITHMS.length;
  const conditions = data.conditions.slice(first, first + count);
  const means = conditions.map(c => {
    const rows = data.runs.filter(run => run.condition === c.id);
    return rows.reduce((sum, row) => sum + (row.scoreSum ?? 0) / (row.attempts || 1), 0) / rows.length;
  });
  const group = replay.e24 = { domain, representation, seed, conditions, means, views: null, completed: 0 };
  replay.frames = null;
  replay.position = 0;
  replay.error = "";
  const finish = runs => {
    group.computing = false;
    group.runs = runs;
    // The slider covers search checkpoints; held-out maps appear with the last one.
    replay.frames = runs[0].search.map(({ calls }) => ({ calls }));
    replay.position = group.target ?? replay.frames.length - 1;
    renderReplay("e24");
  };
  if (seed === E24_ARCHIVED_SEED) {
    finish(data.runs.slice(first, first + count));
    return;
  }
  const key = `${domain}/${representation}/${seed}`;
  const cached = replay.cache.get(key);
  if (cached) { finish(cached); return; }
  const token = group.token = ++runToken;
  const isCurrent = () => activeCase === "e24" && token === runToken && replay.e24 === group;
  group.computing = true;
  renderReplay("e24");
  Promise.all(conditions.map(async (condition, k) => {
    const run = await searchIn(k, { case: "e24", condition: condition.id, seed }, () => {}, token);
    const checked = checkE24Frames(condition, run, seed);
    if (isCurrent()) {
      group.completed++;
      renderReplay("e24");
    }
    return checked;
  })).then(runs => {
    if (!isCurrent()) return;
    replay.cache.set(key, runs);
    finish(runs);
  }).catch(err => {
    if (!isCurrent()) return;
    cancelSearch();
    group.computing = false;
    replay.error = err.message;
    renderReplay("e24");
  });
}

function selectE24Group(button) {
  const replay = replayStates.e24;
  if (activeCase !== "e24" || !replay?.data) return;
  const domain = button.dataset.e24Domain ?? replay.e24.domain;
  const representation = button.dataset.e24Rep ?? replay.e24.representation;
  if (domain === replay.e24.domain && representation === replay.e24.representation) return;
  setE24Group(replay, domain, representation, replay.e24.seed);
}

function e24MapPart(className, size, title) {
  const wrapper = el("span", className);
  const label = el("span", "e24-map-label", title), canvas = newCanvas(size);
  canvas.setAttribute("aria-hidden", "true");
  wrapper.append(canvas, label);
  return { wrapper, label, canvas };
}

function buildE24Views(group, scene) {
  const heading = el("h2", "", `${titleCase(group.domain)} · ${REP_NAMES[group.representation]}`);
  const grid = el("div", "e24-map-grid");
  const size = group.domain === "maze" ? 8 : 16;
  const cards = group.conditions.map((condition, i) => {
    const card = el("article", "e24-map-card");
    card.dataset.algorithm = E24_ALGORITHMS[i];
    const name = el("h3", "replay-lane-heading");
    const swatch = el("i", "swatch");
    swatch.setAttribute("aria-hidden", "true");
    name.append(swatch, el("span", "", condition.label));
    const button = el("button", "e24-map-button");
    button.type = "button";
    const input = e24MapPart("e24-input-map", 4, "4×4 input"), level = e24MapPart("e24-level-map", size, "");
    const arrow = el("span", "map-arrow", "→");
    arrow.setAttribute("aria-hidden", "true");
    const direct = group.representation === "direct";
    input.wrapper.hidden = arrow.hidden = direct;
    button.append(input.wrapper, arrow, level.wrapper);
    const meta = el("p", "e24-map-meta");
    const heldOut = direct ? null : buildE24HeldOut(group, i, size);
    const mean = el("p", "e24-table-mean", `Table 3 mean ${fmt(group.means[i])} · 30 seeds`);
    card.append(name, button, meta, ...(heldOut ? [heldOut] : []), mean);
    grid.append(card);
    const v = { card, swatch, button, input, level, meta, heldOut, size, current: null };
    button.addEventListener("click", () => {
      if (!v.current?.level) return;
      pauseReplay();
      renderReplay("e24");
      paintZoom(v.current);
      $("zoom").showModal();
    });
    return v;
  });
  scene.replaceChildren(heading, grid);
  return { heading, cards };
}

// The 30 maps the final input generates on the held-out WFC seeds; their mean is this seed's Table 3 entry.
function buildE24HeldOut(group, i, size) {
  const run = group.runs[i], condition = group.conditions[i], domain = group.domain, samples = run.samples;
  const section = el("div", "e24-held-out"), wall = el("div", "level-wall");
  wall.append(...samples.map((sample, k) => {
    const canvas = newCanvas(size);
    canvas.dataset.k = k;
    canvas.title = e24SampleText(sample);
    drawGrid(canvas, sample.level, domain, size === 8 ? 3 : 2);
    return canvas;
  }));
  wall.addEventListener("click", e => {
    const sample = samples[e.target.dataset.k];
    if (!sample) return;
    paintZoom({ title: `${condition.label} · held-out seed ${sample.seed}`, domain, size, input: run.input,
      level: sample.level, scoreText: e24SampleText(sample) });
    $("zoom").showModal();
  });
  section.append(el("p", "e24-map-meta", `Held-out maps · WFC seeds ${samples[0].seed}–${samples.at(-1).seed}`), wall,
    el("p", "e24-held-out-mean", `Held-out mean ${fmt(run.scoreSum / run.attempts)} · this seed`));
  return section;
}

function e24SampleText(sample) {
  return `Seed ${sample.seed} · ${sample.level ? "" : `WFC ${sample.status} · `}score ${fmt(sample.score)}`;
}

function e24FrameLabel(frame) {
  return `${number(frame.calls)} / 1,000 evaluations`;
}

function renderE24Scene(replay, frame, scene) {
  const group = replay.e24;
  const views = group.views && scene.children[0] === group.views.heading ? group.views :
    (group.views = buildE24Views(group, scene));
  const domain = group.domain, done = replay.position === replay.frames.length - 1;
  for (const [i, v] of views.cards.entries()) {
    const condition = group.conditions[i], point = group.runs[i].search[replay.position];
    const { input, level } = point;
    const label = !level ? "No map generated" : input ? "Search output" : "Best map";
    const scoreText = `Best search score ${fmt(point.score)}`;
    v.swatch.style.background = palette[REPLAY_COLORS[i]];
    v.button.disabled = !level;
    v.button.setAttribute("aria-label", condition.label + (level ? ` · enlarge ${label.toLowerCase()}` : ` · ${label}`));
    v.level.label.textContent = label;
    if (input) drawGrid(v.input.canvas, input, domain, 11);
    drawGrid(v.level.canvas, level, domain, 160 / v.size);
    v.meta.textContent = scoreText;
    if (v.heldOut) v.heldOut.hidden = !done;
    v.current = { title: `${condition.label} · ${e24FrameLabel(frame)}`, domain, size: v.size, input, level, scoreText };
  }
}

function renderReplay(id) {
  const replay = replayStates[id], frame = replay.frames?.[replay.position];
  const group = replay.e24, canSeek = Boolean(frame || group?.computing);
  const playing = replayTimer != null;
  const play = $("replayPlay"), scrub = $("replayScrub"), scene = $("replayScene");
  const seed = group?.seed ?? E24_ARCHIVED_SEED, recorded = seed === E24_ARCHIVED_SEED;
  setCaseMode(recorded, recorded ? "loaded from the report's recording" : "computed in your browser");
  $("e24Seed").value = String(seed);
  $("e24Seed").disabled = !replay.data;
  $("e24Final").disabled = !canSeek;
  for (const button of e24Buttons) {
    button.disabled = !replay.data;
    const { e24Domain, e24Rep } = button.dataset;
    const selected = e24Domain ? e24Domain === (group?.domain ?? "maze") :
      e24Rep === (group?.representation ?? "wfc_symmetry8");
    button.setAttribute("aria-pressed", String(selected));
  }
  play.disabled = !frame && !replay.error;
  play.textContent = replay.error ? "Retry" : playing ? "Pause" : "Play";
  $("replayStep").disabled = !canSeek;
  scrub.disabled = !frame;
  scrub.max = frame ? replay.frames.length - 1 : 0;
  scrub.value = String(replay.position);
  $("replayError").hidden = !replay.error;
  $("replayError").textContent = replay.error ?
    `${replay.data ? "Could not run the selected experiment." : "Could not load the recorded experiment."} ${replay.error}` : "";
  $("replayStatus").textContent = frame ? `Search seed ${seed} · ${e24FrameLabel(frame)}` :
    group?.computing ? `Running search seed ${seed} · ${group.completed} / ${group.conditions.length} algorithms complete` :
      replay.error ? "Experiment unavailable" : "Loading recorded experiment…";
  if (!frame) {
    scene.replaceChildren();
    scrub.removeAttribute("aria-valuetext");
    return;
  }
  scrub.setAttribute("aria-valuetext", e24FrameLabel(frame));
  renderE24Scene(replay, frame, scene);
}

$("replayPlay").addEventListener("click", playReplay);
function stepOrFinishReplay(final) {
  const replay = replayStates[activeCase];
  if (replay?.frames) seekReplay(final ? replay.frames.length - 1 : (replay.position + 1) % replay.frames.length);
  else if (replay?.e24?.computing) replay.e24.target = final ? null : 0;
}
$("replayStep").addEventListener("click", () => stepOrFinishReplay(false));
$("replayScrub").addEventListener("input", e => seekReplay(Number(e.target.value)));
$("e24Final").addEventListener("click", () => stepOrFinishReplay(true));
$("e24Seed").replaceChildren(...seedOptions("e24"));
$("e24Seed").addEventListener("change", e => {
  const replay = replayStates.e24, seed = decimal(e.target.value, ...seedRange("e24"));
  if (activeCase === "e24" && replay?.data && seed != null && seed !== replay.e24.seed) {
    setE24Group(replay, replay.e24.domain, replay.e24.representation, seed);
  }
});
for (const button of e24Buttons) button.addEventListener("click", () => selectE24Group(button));

const showSpeed = () => {
  const speed = $("speed");
  $("speedLabel").textContent = `${SPEEDS[speed.value] / 1000} s / ${CASES[activeCase]?.callAxis ? "10 WFC calls" : "generation"}`;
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
$("seed").addEventListener("input", () => {
  draftTarget = null;
  setRunError();
  const seed = decimal($("seed").value, ...seedRange(activeCase));
  if (seed != null) seeds[activeCase] = seed;
  if (!state.params) renderReport();
});
$("measures").addEventListener("click", e => {
  const key = e.target.closest("[data-measure]")?.dataset.measure;
  if (!key) return;
  measure = key;
  renderReport();
});
// Choosing a seed runs it to its final check, as opening the case does.
function selectSeed(value) {
  if (value == null) return;
  const seed = decimal(value, ...seedRange(activeCase));
  if (seed == null) { setRunError(seedError()); return; }
  if (seed === state.params?.seed) return;
  history.pushState(null, "", `${location.pathname}${location.search}${runHash({ domain: activeCase, seed })}`);
  loadLabLink();
}
$("seed").addEventListener("change", e => selectSeed(e.target.value));
$("reportSeed").addEventListener("change", e => selectSeed(e.target.value));
$("seedMatrix").addEventListener("click", e => selectSeed(e.target.closest("[data-seed]")?.dataset.seed));

$("play").addEventListener("click", e => toggleLivePlayback(e.isTrusted));
$("step").addEventListener("click", stepLive);
$("end").addEventListener("click", seekEnd);
$("scrub").addEventListener("input", e => stepTo(Number(e.target.value)));
$("chartLegend").addEventListener("click", e => {
  const key = e.target.closest("[data-series]")?.dataset.series;
  if (!key) return;
  toggleSeries(key);
  $("chartLegend").querySelector(`[data-series="${key}"]`).focus();
});
window.addEventListener("resize", () => {
  requestChart();
  if (state.views) requestShow(paint?.gen ?? state.gen); // the best-so-far maps are drawn at their displayed size
});
window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
  refreshPalette();
  if (state.views) {
    requestShow(paint?.gen ?? state.gen);
  }
  if (state.walls) {
    buildWalls();
    renderReport();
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
  if (e.key !== " " && !state.views && e.key !== "ArrowRight" && e.key !== "End") return;
  const gen = paint?.gen ?? state.gen;
  switch (e.key) {
    case " ": if (!e.repeat) toggleLivePlayback(e.isTrusted); break;
    case "ArrowRight": stepLive(); break;
    case "ArrowLeft": stepTo(gen - 1); break;
    case "Home": stepTo(0); break;
    case "End": seekEnd(); break;
    default: return;
  }
  e.preventDefault();
});
window.addEventListener("hashchange", loadLabLink);
loadLabLink();
