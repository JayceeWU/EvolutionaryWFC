"use strict";

// ---------- Live lab search workers ----------
// Each search runs in its own worker.js, so EA and random search compute in parallel while the page stays
// responsive. Workers stream every generation as it is recorded; cancelling terminates them.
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
  const slot = { worker: new Worker("worker.js"), job: null, loaded: false };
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
const SHORT = { ea: "EA", random: "Random search" };
const TIE = 0.0005; // the experiments' tie tolerance for percentiles
let REF = null, referenceLoad = null;
// runs[m].generations grow while the workers stream; total may shrink on cancel.
const emptyRun = () => ({ runs: {}, domain: "maze", gen: 0, total: 0, timer: null, views: null,
  reference: null, params: null, pending: null, cancelled: false, running: false, status: "" });
let state = emptyRun(), draftTarget = null, draftSource = "custom", savedCustom = null;
let addressOnRun = false;
const drafts = { maze: new Map(), zelda: new Map() };
const choices = { method: "both", generations: "100", pipeline: "standard" };
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

const fmt = x => (Math.abs(x) < 0.0005 ? 0 : x).toFixed(3); // no "-0.000"
// Ways to spend a search's 1,000 WFC calls (E13, E15, E27); params are sent to Go as given.
const EVALUATIONS = {
  single: { gens: null, calls: 10, params: {} },
  repeat10: { gens: 10, calls: 100, params: { evaluation: "repeat", repeats: 10 } },
  racing: { gens: 50, calls: 20, params: { evaluation: "racing" } },
};
const DOMAINS = ["maze", "zelda"], METHODS = ["both", "ea", "random"];
const WFC_SETTINGS = ["8/wrap", "8/open", "1/wrap", "1/open"], PIPELINES = ["standard", "repair", "placement"];
const DEFAULT_SETTINGS = Object.freeze({ domain: "maze", method: "both", setting: "8/wrap", seed: 0,
  generations: 100, pipeline: "standard", evaluation: "single" });
const preset = params => Object.freeze({ ...DEFAULT_SETTINGS, seed: 25, ...params });
const PRESETS = {
  maze: preset({}),
  zelda: preset({ domain: "zelda", seed: 7 }),
  racing: preset({ method: "ea", seed: 29, evaluation: "racing", generations: 50 }),
  "zelda-placement": preset({ domain: "zelda", method: "ea", seed: 7, pipeline: "placement" }),
};
const maxSeed = Number.MAX_SAFE_INTEGER;
const decimal = (value, min, max) => {
  const n = /^\d+$/.test(value) ? Number(value) : NaN;
  return Number.isSafeInteger(n) && n >= min && n <= max ? n : null;
};
const tilesFor = (domain, pipeline) => domain === "maze" ? [0, 1] :
  pipeline === "placement" ? [0, 1, 5, 6, 7] : [0, 1, 2, 3, 4, 5, 6, 7];
const orderedLocks = entries => [...entries].sort(([a], [b]) => a - b)
  .map(([i, tile]) => ({ row: Math.floor(i / 4), col: i % 4, tile }));
const modeOf = run => ({ racing: "racing", repeat: "repeat10" })[run.params.evaluation] || "single";
const settingKeyOf = run => `${run.params.domain}/${run.symmetry}/${run.input_periodic ? "wrap" : "open"}`;
const methods = () => Object.keys(state.runs);
const lastGen = () => state.total - 1;
const available = () => methods().length ? Math.min(...methods().map(m => state.runs[m].generations.length)) : 0;
const complete = () => methods().length > 0 && methods().every(m => state.runs[m].final);
const mean = values => values.reduce((s, v) => s + v, 0) / values.length;
const median = values => {
  const s = [...values].sort((a, b) => a - b), m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};
function percentile(values, x) { // mid-rank percentile of x among values, as in the experiments
  let below = 0, ties = 0;
  for (const v of values) {
    if (v < x - TIE) below++;
    else if (Math.abs(v - x) <= TIE) ties++;
  }
  return 100 * (below + ties / 2) / values.length;
}
const ordinal = p => {
  const n = Math.round(p), v = n % 100, s = ["th", "st", "nd", "rd"];
  return n + (s[(v - 20) % 10] || s[v] || s[0]);
};

// Colors are read from the CSS variables once per theme, not once per tile.
const COLOR_NAMES = ["bg", "card", "text", "muted", "border", "ea", "random", "best-ring", "wall", "floor", "zelda-wall",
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

function zeldaFacts(level) {
  if (!level) return "WFC failed";
  const count = t => level.flat().filter(v => v === t).length;
  const enemies = count(5) + count(6) + count(7);
  return `${count(2)} player · ${count(3)} key · ${count(4)} door · ${enemies} enemies`;
}

// ---------- input locks ----------
const lockButtons = Array.from({ length: 16 }, (_, i) => {
  const button = document.createElement("button");
  button.type = "button";
  button.addEventListener("click", () => {
    const draft = drafts[$("domain").value], selected = $("lockTile").value;
    if (selected === "unlock") draft.delete(i);
    else draft.set(i, Number(selected));
    editedDraft();
    renderLockGrid();
  });
  return button;
});
$("lockGrid").append(...lockButtons);

function tileName(domain, tile) {
  return domain === "maze" ? ["wall", "floor"][tile] : ZELDA_TILES[tile][0];
}

function renderLockGrid() {
  const domain = $("domain").value, saved = drafts[domain], allowed = allowedTiles(domain);
  const racing = $("evaluation").value === "racing";
  const locks = new Map([...saved].filter(([, tile]) => !racing && allowed.includes(tile)));
  lockButtons.forEach((button, i) => {
    const locked = locks.has(i), tile = locks.get(i);
    button.setAttribute("aria-pressed", locked);
    button.setAttribute("aria-label", `Row ${Math.floor(i / 4) + 1}, column ${i % 4 + 1}: ` +
      (locked ? `locked ${tileName(domain, tile)}` : "unlocked"));
    button.disabled = racing;
    button.replaceChildren();
    if (locked) {
      const c = newCanvas(1);
      drawGrid(c, [[tile]], domain, 28);
      button.append(c);
    }
  });
  $("clearLocks").disabled = racing || saved.size === 0;
  $("lockStatus").textContent = racing ? "Racing does not use locks." :
    `${locks.size} of 16 input cells locked.` + (saved.size > locks.size ? " Other locks are retained for compatible pipelines." : "");
}

function allowedTiles(domain) {
  return tilesFor(domain, $("pipeline").value);
}

function configuredGenerations(evaluation) {
  return EVALUATIONS[evaluation].gens ?? decimal(choices.generations, 1, 500);
}

function renderBudget() {
  const mode = $("evaluation").value, info = EVALUATIONS[mode], generations = configuredGenerations(mode);
  if (generations == null) {
    $("runBudget").textContent = "Enter 1–500 generations to plan a search.";
    return;
  }
  const calls = info.calls * generations, compare = mode !== "racing" && $("method").value === "both";
  $("runBudget").textContent = `${generations} ${generations === 1 ? "generation" : "generations"} · ` +
    `${calls.toLocaleString()} WFC calls${compare ? " per method" : ""} · 30 held-out${compare ? " per method" : ""}`;
  $("runBudget").title = `${info.calls} WFC calls per generation · ${compare ? 2 * calls : calls} total search calls` +
    ` · ${compare ? 60 : 30} held-out attempts separately`;
}

// Racing is EA-only without locks; fixed-budget modes fix the generation count; only single evaluation
// supports Zelda's processing pipelines.
function syncControls() {
  const mode = $("evaluation").value, fixed = EVALUATIONS[mode].gens, gens = $("generations");
  gens.value = fixed ?? choices.generations;
  gens.disabled = fixed != null;
  $("method").value = mode === "racing" ? "ea" : choices.method;
  $("method").disabled = mode === "racing";
  $("pipeline").value = mode === "single" ? choices.pipeline : "standard";
  $("pipeline").disabled = mode !== "single";
  $("lockTile").disabled = mode === "racing";
  updatePalette();
  renderBudget();
}

function updatePalette() {
  const domain = $("domain").value, select = $("lockTile"), previous = select.value, allowed = allowedTiles(domain);
  $("pipelineSetting").hidden = domain !== "zelda";
  select.replaceChildren(...allowed.map(tile => new Option(tileName(domain, tile), tile)), new Option("Unlock cell", "unlock"));
  if (previous === "unlock" || (previous !== "" && allowed.includes(Number(previous)))) select.value = previous;
  renderLockGrid();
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

// Our 30 runs and the paper's curve describe the standard 100-generation search without locks.
function referenceFor(run, cancelled = false) {
  const p = run.params, standard = !p.pipeline || p.pipeline === "standard";
  if (cancelled) return { why: "Incomplete run. Endpoint and held-out comparisons need a completed run." };
  if (!REF) return { why: "Reference data (reference.js) is missing; see README." };
  if (modeOf(run) !== "single") {
    return { why: "Reference curves describe searches with one evaluation per input." };
  }
  if (!standard || (p.locked_tiles || []).length || p.generations !== 100) {
    return { why: "Reference curves describe the standard 100-generation search without locks." };
  }
  return { setting: REF.settings[settingKeyOf(run)], paper: REF.paper[p.domain] };
}

// ---------- views (built once per run, updated every generation) ----------
const thumbnailCell = domain => domain === "maze" ? 5 : 3;

function buildViews() {
  const views = { bests: {}, comparisons: {}, population: {} };
  const size = state.runs[methods()[0]].level_size;
  $("bests").replaceChildren(...methods().map(m => {
    const card = el("article", "best-card"), heading = el("div", "best-heading"), title = el("h3");
    const racing = modeOf(state.runs[m]) === "racing";
    title.innerHTML = `<span class="swatch" style="background:var(--${m})"></span>${m === "ea" ? (racing ? "EA incumbent" : "EA best") : "Random"}`;
    title.title = `${LABELS[m]}: ${racing ? "incumbent" : "best so far"}`;
    const pipe = el("div", "pipeline"), input = newCanvas(4), level = newCanvas(size), arrow = el("div", "arrow");
    arrow.textContent = "→";
    arrow.title = "WFC generation";
    input.title = "Selected 4×4 input";
    level.title = "Output from the selected input";
    pipe.append(input, arrow, level);
    const details = el("details", "result-details");
    const v = { input, level, score: el("span", "score"), facts: el("p", "facts"), ref: el("p", "facts ref"),
      final: el("div", "final"), finalDetails: el("div", "final-details"), finalAt: null };
    heading.append(title, v.score);
    details.append(el("summary", "", "Details"), v.facts, v.ref, v.finalDetails);
    card.append(heading, pipe, v.final, details);
    views.bests[m] = v;
    return card;
  }));
  $("comparisons").replaceChildren(...methods().map(m => {
    const card = el("article", "comparison-card"), maps = el("div", "comparison-maps");
    const v = { card, title: el("h3"), info: el("p", "comparison-info facts"), figures: [] };
    for (let k = 0; k < 2; k++) {
      const figure = el("figure"), caption = el("figcaption"), canvas = newCanvas(size), status = el("p", "facts");
      canvas.setAttribute("role", "img");
      figure.append(caption, canvas, status);
      maps.append(figure);
      v.figures.push({ caption, canvas, status });
    }
    card.append(v.title, maps, v.info);
    views.comparisons[m] = v;
    return card;
  }));
  $("population").replaceChildren(...methods().map(m => {
    const group = el("section", `population-group ${m}`), heading = el("div", "pop-heading");
    const title = el("h3", "", LABELS[m]), stats = el("span", "facts"), grid = el("div", "population-grid");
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
    heading.append(title, stats);
    grid.replaceChildren(...individuals.map(v => v.card));
    group.append(heading, grid);
    views.population[m] = { group, stats, individuals };
    return group;
  }));
  state.views = views;
}

// ---------- best-so-far cards ----------
function renderBests() {
  const outputCell = state.domain === "maze" ? 6 : 3, ref = state.reference, end = state.gen === lastGen();
  for (const m of methods()) {
    const v = state.views.bests[m], run = state.runs[m], g = run.generations[state.gen], b = g.best_so_far;
    drawGrid(v.input, b.genotype, state.domain, 7);
    drawGrid(v.level, b.level, state.domain, outputCell);
    v.score.textContent = fmt(b.fitness);
    v.score.title = "Search score";
    const mode = modeOf(run), winner = g.individuals[g.best_index];
    v.facts.textContent = (mode === "racing"
      ? `incumbent since generation ${b.generation} · mean of ${winner.samples} WFC generations this generation`
      : `found in generation ${b.generation}` + (mode === "repeat10" ? " · mean of 10 WFC generations" : "")) +
      (state.domain === "zelda" ? ` · ${zeldaFacts(b.level)}` : "") +
      (b.entity == null ? "" : ` · Rentity ${fmt(b.entity)}, Rplay ${fmt(b.play)}`) +
      ` · this generation's best ${fmt(g.record.best)}, mean ${fmt(g.record.mean)}`;
    if (ref.setting) {
      const ours = ref.setting[m];
      v.ref.textContent = end
        ? `Endpoint: ${ordinal(percentile(ours.terminal, b.fitness))} percentile of our 30 runs (median ${fmt(median(ours.terminal))}) · ` +
          `paper ${fmt(ref.paper[m][99])}` + (run.params.seed < 30 ? ` · seed ${run.params.seed} is one of these runs` : "")
        : `Our 30 runs at this generation: median ${fmt(ours.median[state.gen])} · paper ${fmt(ref.paper[m][state.gen])}`;
    } else {
      const strat = strategyRef(m);
      v.ref.textContent = strat && end ? `Search estimate: ${ordinal(percentile(strat.search, b.fitness))} percentile of ${strat.label} ` +
        `(median ${fmt(median(strat.search))})` + (run.params.seed < 30 ? ` · seed ${run.params.seed} is one of these runs` : "") : "";
    }
    v.ref.hidden = !v.ref.textContent;
    const at = !end ? "early" : state.cancelled ? "cancelled" : run.final ? "end" : "wait";
    if (v.finalAt !== at) {
      const { summary, details } = finalCheck(m, b, at);
      v.final.replaceChildren(...summary);
      v.finalDetails.replaceChildren(...details);
      v.finalAt = at;
    }
  }
}

// The search score is one noisy WFC generation; the final check regenerates the final elite on the held-out
// WFC seeds 30-59 (computed in Go, never used to reselect).
function finalCheck(m, best, at) {
  if (at === "early") return { summary: [], details: [] };
  if (at === "wait") {
    return { summary: [el("p", "muted", "Checking on new seeds…")], details: [] };
  }
  if (at === "cancelled") return { summary: [el("p", "muted", "Final check not run")], details: [] };
  const f = state.runs[m].final, ours = state.reference.setting && state.reference.setting[m];
  const attempts = f.scores.length, q = f.qualifications;
  const summary = [el("p", "final-label", `Held-out mean ${fmt(f.mean)}`),
    el("p", "facts", state.domain === "maze"
      ? `${q.connected}/${attempts} connected · ${q.path_32}/${attempts} connected with path ≥32`
      : `${q.solvable}/${attempts} statically solvable`)];
  const details = [el("p", "facts", `New seeds 30 to 59 · search score minus held-out mean ${fmt(best.fitness - f.mean)} · standard deviation ${fmt(f.std)}` +
    (f.success_rate < 1 ? ` · ${Math.round((1 - f.success_rate) * attempts)} of ${attempts} WFC runs failed` : "") + ".")];
  const strat = strategyRef(m);
  if (ours) {
    details.push(el("p", "facts", `${ordinal(percentile(ours.heldout, f.mean))} percentile of our 30 elites (mean ${fmt(mean(ours.heldout))}).`));
  } else if (strat) {
    details.push(el("p", "facts", `${ordinal(percentile(strat.heldout, f.mean))} percentile of ${strat.label} (mean ${fmt(mean(strat.heldout))}).`));
  }
  const land = landscapeNode(state.runs[m], f.mean, best);
  if (land) details.push(land);
  const strip = document.createElement("canvas"), w = 240, h = 34, ctx = sizeCanvas(strip, w, h);
  const bw = w / f.scores.length, lo = Math.min(0, ...f.scores), hi = Math.max(1, ...f.scores);
  const y = score => h - 1 - (score - lo) * (h - 2) / (hi - lo);
  ctx.fillStyle = palette[m];
  f.scores.forEach((v, i) => ctx.fillRect(i * bw + 1, Math.min(y(0), y(v)), bw - 2, Math.max(1, Math.abs(y(0) - y(v)))));
  strip.title = "Score on each held-out WFC seed 30-59";
  details.push(strip);
  return { summary, details };
}

// E27's 30 EA runs for a repeated or racing search with the same setting and budget, or null.
function strategyRef(m) {
  const run = state.runs[m], mode = modeOf(run), s = REF?.strategies[settingKeyOf(run)];
  if (mode === "single" || m !== "ea" || !s || run.params.generations !== EVALUATIONS[mode].gens ||
    (run.params.locked_tiles || []).length) return null;
  return { ...s[mode], label: `our 30 EA runs with ${mode === "racing" ? "racing" : "10 evaluations per input"} (E27)` };
}

const genotypeGrid = bits => [0, 1, 2, 3].map(r => [...bits.slice(4 * r, 4 * r + 4)].map(Number));

// Where a Maze elite's held-out quality ranks among all 65,536 inputs with the same WFC setting: exact within
// the stored top 1,000 and ties at the cutoff, otherwise from the 0.1% quantiles.
function landscapeNode(run, value, best) {
  const L = REF?.landscape[settingKeyOf(run)];
  if (!L) return null;
  const top = L.top, eps = 5e-7;
  let where;
  if (value >= top[top.length - 1] - eps) {
    const better = top.filter(v => v > value + eps).length, ties = top.filter(v => Math.abs(v - value) <= eps).length;
    where = `rank ${ties > 1 ? `${better + 1}–${better + ties}` : better + 1} (top ${(100 * (better + 1) / L.count).toFixed(2)}%)`;
  } else {
    const q = L.quantiles, n = q.length - 1;
    let i = 0;
    while (i < n - 1 && q[i + 1] <= value) i++;
    const below = (i + Math.max(0, Math.min(1, (value - q[i]) / ((q[i + 1] - q[i]) || 1)))) / n;
    where = `top ${Math.max(0.1, 100 * (1 - below)).toFixed(1)}%`;
  }
  const isBest = best.genotype.flat().join("") === L.best.genotype;
  const node = el("div", "landscape");
  node.append(el("p", "facts", `Among all ${L.count.toLocaleString()} Maze inputs with this setting: ${where}. ` +
    (isBest ? "This is the best input." : `The best input (right) scores ${fmt(L.best.mean)}.`)));
  if (!isBest) {
    const canvas = newCanvas(4);
    drawGrid(canvas, genotypeGrid(L.best.genotype), "maze", 7);
    canvas.title = "The best of all 65,536 inputs on held-out seeds 30-59";
    node.append(canvas);
  }
  return node;
}

// ---------- current generation's winner ----------
const COMPARISON_STATUS = {
  no_room: () => "No room for the required entities · 0 edits",
  over_budget: c => `Repair exceeds the 32-cell cap${c.required_edits == null ? "" : ` (${c.required_edits} needed)`} · 0 edits`,
  contradiction: () => "WFC contradiction",
};

function renderComparisons() {
  const maze = state.domain === "maze";
  let visible = false;
  for (const m of methods()) {
    const v = state.views.comparisons[m], run = state.runs[m], g = run.generations[state.gen], change = g.comparison;
    const n = change.changed.length, pipeline = run.params.pipeline;
    v.card.hidden = maze ? n === 0 : pipeline !== "repair" && pipeline !== "placement";
    if (v.card.hidden) continue;
    visible = true;
    v.title.textContent = `${m === "ea" ? "EA" : "Random"} · #${g.best_index + 1}`;
    const caption = maze ? "Carved" : pipeline === "repair" ? "Repaired" : "Placed";
    [["WFC", change.original, change.before_qualified], [caption, change.processed, change.after_qualified]].forEach(([name, level, qualified], k) => {
      const f = v.figures[k], result = qualified == null ? "No level" : maze ? (qualified ? "Connected" : "Split") :
        (qualified ? "Solvable" : "Unsolvable");
      f.caption.textContent = name;
      f.canvas.setAttribute("aria-label", `${name}: ${result}`);
      drawGrid(f.canvas, level, state.domain, thumbnailCell(state.domain), change.changed);
      f.status.textContent = result;
    });
    const describe = COMPARISON_STATUS[change.status];
    v.info.textContent = describe ? describe(change) : `${n} ${n === 1 ? "edit" : "edits"}`;
    v.info.title = n ? "Edited cells are outlined on both maps." : "";
    v.info.classList.toggle("edit-key", n > 0);
  }
  $("comparisonDetails").hidden = !visible;
}

// ---------- chart ----------
const LINE_SAMPLES = {
  run: '<svg width="26" height="8" aria-hidden="true"><line x1="0" y1="4" x2="26" y2="4" stroke="currentColor" stroke-width="3"/></svg>',
  median: '<svg width="26" height="10" aria-hidden="true"><rect x="0" y="1" width="26" height="8" fill="currentColor" opacity=".18"/><line x1="0" y1="5" x2="26" y2="5" stroke="currentColor" stroke-width="1.5"/></svg>',
  paper: '<svg width="26" height="8" aria-hidden="true"><line x1="0" y1="4" x2="26" y2="4" stroke="currentColor" stroke-width="2" stroke-dasharray="7 4"/></svg>',
  best: '<svg width="26" height="8" aria-hidden="true"><line x1="0" y1="4" x2="26" y2="4" stroke="currentColor" stroke-width="1" opacity=".5"/></svg>',
  mean: '<svg width="26" height="8" aria-hidden="true"><line x1="0" y1="4" x2="26" y2="4" stroke="currentColor" stroke-width="1" stroke-dasharray="2 3"/></svg>',
};

// The score axis fits everything plotted: every streamed generation of this run (not only those played so far,
// so playback never moves the axis) and the visible reference layers.
function chartValues(band, paper, gens) {
  const values = [];
  for (const m of methods()) {
    for (const g of state.runs[m].generations) {
      values.push(g.record.best_so_far);
      if (gens) values.push(g.record.best, g.record.mean);
    }
    if (band) values.push(...band[m].q25, ...band[m].q75);
    if (paper) values.push(...paper[m]);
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
  for (let g = 0; g < n; g += xstep) ctx.fillText(g, sx(g), h - B + 6);
  ctx.fillText("generation", L + (w - L - R) / 2, h - 18);
  for (const m of methods()) {
    const color = palette[m];
    if (band) {
      const { q25, q75, median } = band[m];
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
    if (paper) chartLine(ctx, paper[m], sx, sy, color, 2, [7, 4]);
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
  const bw = Math.round(w * dpr), bh = Math.round(h * dpr), n = lastGen() + 1, ref = state.reference;
  if (canvas.width !== bw || canvas.height !== bh) {
    canvas.width = bw;
    canvas.height = bh;
  }
  const band = $("showBand").checked && ref.setting, paper = $("showPaper").checked && ref.paper, gens = $("showGen").checked;
  const range = scoreRange(chartValues(band, paper, gens));
  const key = [w, h, dpr, n, range.lo, range.hi, methods().join("/")].join(":");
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
    const run = state.runs[m].generations.slice(0, state.gen + 1), color = palette[m];
    if (gens) {
      chartLine(ctx, run.map(g => g.record.mean), sx, sy, color, 1, [2, 3]);
      chartLine(ctx, run.map(g => g.record.best), sx, sy, color, 1, [], 0.5);
    }
    chartLine(ctx, run.map(g => g.record.best_so_far), sx, sy, color, 3, []);
  }
  ctx.strokeStyle = palette.muted;
  ctx.setLineDash([2, 4]);
  ctx.beginPath(); ctx.moveTo(sx(state.gen), T); ctx.lineTo(sx(state.gen), h - B); ctx.stroke();
  ctx.setLineDash([]);
  const item = (sample, text) => `<span>${sample}${text}</span>`;
  const legend = methods().map(m =>
    `<span title="${LABELS[m]}"><span class="swatch" style="background:var(--${m})"></span>${m === "ea" ? "EA" : "Random"}</span>`).join("") +
    item(LINE_SAMPLES.run, methods().some(m => modeOf(state.runs[m]) === "racing") ? "Incumbent estimate" : "Best so far") +
    (band ? item(LINE_SAMPLES.median, `${band.source} median and IQR`) : "") +
    (paper ? item(LINE_SAMPLES.paper, "Paper") : "") +
    (gens ? item(LINE_SAMPLES.best, "generation best") + item(LINE_SAMPLES.mean, "generation mean") : "");
  if (legend !== chartLegend) $("chartLegend").innerHTML = chartLegend = legend;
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
  $("popTitle").textContent = `Generation ${state.gen} population`;
  const hint = state.gen === 0 ? "Initial inputs → WFC → score" : state.runs.ea && state.runs.random ?
    "EA selects parents to copy or mutate. Random search samples new inputs." : state.runs.ea ?
      "Select parents → copy or mutate → WFC → score" : "New inputs → WFC → score";
  $("popNote").textContent = hint;
  for (const m of methods()) {
    const run = state.runs[m], g = run.generations[state.gen], view = state.views.population[m];
    view.group.dataset.generation = state.gen;
    const racing = modeOf(run) === "racing";
    view.stats.textContent = `${racing ? "Incumbent" : "Best"} ${fmt(racing ? g.best_so_far.fitness : g.record.best)} · Mean ${fmt(g.record.mean)}`;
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

// ---------- notes under the chart ----------
function referenceSentence(ref) {
  if (!ref.setting) return "";
  const s = ref.setting, med = m => fmt(median(s[m].terminal)), held = m => fmt(mean(s[m].heldout));
  return `<p>Our 30 runs with this setting (${s.source}) end at medians of ${med("ea")} (EA) and ${med("random")} (random search);
    the paper's published curves end at ${fmt(ref.paper.ea[99])} and ${fmt(ref.paper.random[99])}. Regenerated on the held-out
    seeds, the elites' mean quality is ${held("ea")} and ${held("random")}.</p>`;
}

// What a repeated or racing search does, with E27's numbers for the same setting when available.
function evaluationNote(run) {
  const mode = modeOf(run);
  if (mode === "single") return "";
  const s = REF?.strategies[settingKeyOf(run)];
  const gap = e => mean(e.search.map((v, i) => v - e.heldout[i]));
  const stats = s ? ` In E27 with this setting, the EA's elites reached a held-out mean of ${fmt(mean(s.single.heldout))} ` +
    `with one evaluation per input and ${fmt(mean(s[mode].heldout))} with ${mode === "racing" ? "racing" : "10"}; the search score ` +
    `overestimated held-out quality by ${fmt(gap(s.single))} and ${fmt(gap(s[mode]))} on average.` : "";
  return mode === "racing"
    ? `<p><b>Racing</b>: each generation evaluates the 10 inputs once and spends 10 more WFC calls re-evaluating the incumbent
      and up to two challengers, picked by an upper confidence bound; 50 generations keep 1,000 calls per search. The
      incumbent's estimate can drop when a re-evaluation exposes a lucky score.${stats}</p>`
    : `<p><b>10 evaluations per input</b>: each input is generated 10 times and scored by the mean; 10 generations keep
      1,000 WFC calls per search.${stats}</p>`;
}

function renderDomainNote() {
  const run = state.runs[methods()[0]], ref = state.reference, pipeline = run.params.pipeline;
  const notes = {
    repair: "Selection scores the repaired level and subtracts 0.01 per edited cell. A repair that fails or exceeds 32 cells scores the original level minus 0.33.",
    placement: "WFC uses wall, floor and enemy tiles. The search scores the map after placing one player, key and door when a layout has room.",
  };
  if (notes[pipeline]) {
    $("domainNote").innerHTML = `<p>${notes[pipeline]}</p>`;
  } else if (state.domain === "maze") {
    $("domainNote").innerHTML = `<h3>Reading the Maze scores</h3>
      <p>Fitness = (connectivity + min(path / 32, 1)) / 2: full marks need one connected region and a longest shortest
      path of at least 32 steps. With one WFC generation per score, a lucky map can make an unreliable input look good.</p>
      ${referenceSentence(ref)}${evaluationNote(run)}`;
  } else {
    $("domainNote").innerHTML = `<h3>Why standard Zelda often stays below 0.7</h3>
      <p>Fitness = 0.7 · Rentity + 0.3 · Rplay. <b>Rplay is 0 unless the level has exactly one player, one key and
      one door.</b> WFC only reuses local 2×2 patterns, so any entity in the 4×4 input repeats across the 16×16 level,
      and even the best levels contain several players, keys and doors. Their score comes mostly from Rentity
      (at most 0.7). This is the paper's own finding: global constraints such as "exactly one" are hard for WFC.</p>
      ${referenceSentence(ref)}${evaluationNote(run)}`;
  }
  if (run.symmetry === 1 && state.domain === "zelda" && !notes[pipeline]) {
    $("domainNote").innerHTML += run.input_periodic
      ? `<p><b>Symmetry 1 with periodic input</b> often repeats the same 4×4 tiles across the output.</p>`
      : `<p><b>Symmetry 1 with non-periodic input</b>: most Zelda inputs cannot be expanded (WFC contradiction, score 0),
        so the initial population usually scores 0.</p>`;
  }
  $("domainNote").hidden = false;
  $("refNote").textContent = ref.why || "";
  $("refNote").hidden = !ref.why;
  $("showBand").disabled = !ref.setting;
  $("showPaper").disabled = !ref.paper;
}

function renderTileLegend() {
  const items = state.domain === "maze" ? [["wall", 0], ["floor", 1]] : ZELDA_TILES.map(([name], t) => [name, t]);
  $("tileLegend").replaceChildren(...items.map(([name, t]) => {
    const span = el("span"), c = newCanvas(1);
    drawGrid(c, [[t]], state.domain, 16);
    span.append(c, name);
    return span;
  }));
}

// ---------- lab links and draft settings ----------
function runHash(p, gen = null) {
  const h = new URLSearchParams({ domain: p.domain, method: p.method, setting: p.setting, seed: p.seed, gens: p.generations });
  if (p.pipeline !== "standard") h.set("pipeline", p.pipeline);
  if (p.evaluation !== "single") h.set("evals", p.evaluation);
  if (p.locks.length) h.set("locks", p.locks.map(({ row, col, tile }) => `${row * 4 + col}:${tile}`).join(","));
  if (gen != null) h.set("gen", gen);
  return `#${h}`;
}

function writeHash(gen = null) {
  if (!state.params) return;
  addressOnRun = true;
  history.replaceState(null, "", `${location.pathname}${location.search}${runHash(state.params, gen)}`);
}

function parseLabLink(h) {
  const presetName = h.get("preset");
  if (presetName != null && !Object.hasOwn(PRESETS, presetName)) throw new Error("Unknown lab preset.");
  if (!h.has("domain") && presetName == null) return null;
  const defaults = presetName ? PRESETS[presetName] : DEFAULT_SETTINGS;
  const get = (name, key = name) => h.get(name) ?? defaults[key];
  const domain = get("domain"), method = get("method"), setting = get("setting");
  const pipeline = get("pipeline"), evaluation = get("evals", "evaluation");
  if (!DOMAINS.includes(domain) || !METHODS.includes(method) || !WFC_SETTINGS.includes(setting) ||
      !PIPELINES.includes(pipeline) || !Object.hasOwn(EVALUATIONS, evaluation)) {
    throw new Error("Unknown domain, method, WFC setting, pipeline, or evaluation mode.");
  }
  const seed = decimal(get("seed"), 0, maxSeed), fixed = EVALUATIONS[evaluation].gens;
  const generations = decimal(h.get("gens") ?? fixed ?? defaults.generations, 1, 500);
  if (seed == null) throw new Error(`Seed must be a whole number from 0 to ${maxSeed}.`);
  if (generations == null || (fixed != null && fixed !== generations)) {
    throw new Error(fixed == null ? "Generations must be a whole number from 1 to 500." : `This evaluation mode uses ${fixed} generations.`);
  }
  if ((domain !== "zelda" || evaluation !== "single") && pipeline !== "standard") {
    throw new Error("This pipeline requires Zelda and once-per-input evaluation.");
  }
  if (evaluation === "racing" && h.has("method") && method !== "ea") throw new Error("Racing runs only with EA.");
  const lockEntries = new Map(), allowed = tilesFor(domain, pipeline);
  const lockText = h.get("locks");
  for (const pair of lockText ? lockText.split(",") : []) {
    const parts = pair.split(":"), i = decimal(parts[0], 0, 15), tile = decimal(parts[1], 0, 7);
    if (parts.length !== 2 || i == null || !allowed.includes(tile) || lockEntries.has(i) || evaluation === "racing") {
      throw new Error("Invalid or duplicate input lock for this search.");
    }
    lockEntries.set(i, tile);
  }
  const gen = h.has("gen") ? decimal(h.get("gen"), 0, generations - 1) : null;
  if (h.has("gen") && gen == null) throw new Error("Invalid playback generation for this search.");
  return { params: { domain, method: evaluation === "racing" ? "ea" : method, setting, seed, generations,
    pipeline, evaluation, locks: orderedLocks(lockEntries) }, gen, presetName };
}

function draftParams() {
  const domain = $("domain").value, evaluation = $("evaluation").value;
  const seed = decimal($("seed").value, 0, maxSeed), generations = configuredGenerations(evaluation);
  if (seed == null) throw new Error(`Seed must be a whole number from 0 to ${maxSeed}.`);
  if (generations == null) throw new Error("Generations must be a whole number from 1 to 500.");
  const pipeline = domain === "zelda" && evaluation === "single" ? choices.pipeline : "standard";
  const allowed = tilesFor(domain, pipeline);
  return { domain, method: evaluation === "racing" ? "ea" : choices.method, setting: $("setting").value,
    seed, generations, pipeline, evaluation, locks: evaluation === "racing" ? [] :
      orderedLocks([...drafts[domain]].filter(([, tile]) => allowed.includes(tile))) };
}

const draftFields = ["domain", "setting", "seed", "evaluation"];
const snapshotDraft = () => ({ inputs: draftFields.map(id => $(id).value), choices: { ...choices },
  locks: Object.fromEntries(DOMAINS.map(domain => [domain, new Map(drafts[domain])])) });

function setDraftSource(source) {
  const select = $("labPresets");
  if (source === "shared" && ![...select.options].some(option => option.value === "shared")) {
    select.append(new Option("Shared settings", "shared"));
  }
  draftSource = select.value = source;
  if (source !== "shared") [...select.options].find(option => option.value === "shared")?.remove();
}

function applyLinkedDraft({ params, gen, presetName }) {
  if (draftSource === "custom") savedCustom = snapshotDraft();
  draftFields.forEach(id => { $(id).value = params[id]; });
  Object.assign(choices, { method: params.method, generations: String(params.generations), pipeline: params.pipeline });
  for (const domain of DOMAINS) drafts[domain].clear();
  for (const { row, col, tile } of params.locks) drafts[params.domain].set(row * 4 + col, tile);
  if (params.locks.length) $("advanced").open = true;
  draftTarget = gen;
  setDraftSource(presetName ?? "shared");
  syncControls();
}

function restoreCustom() {
  if (savedCustom) {
    draftFields.forEach((id, i) => { $(id).value = savedCustom.inputs[i]; });
    Object.assign(choices, savedCustom.choices);
    for (const domain of DOMAINS) drafts[domain] = new Map(savedCustom.locks[domain]);
  }
  editedDraft();
  syncControls();
}

let draftNotice = "";
function editedDraft() {
  draftTarget = null;
  draftNotice = "";
  setDraftSource("custom");
  requestProgress();
}

async function copyRunLink() {
  if (!state.params) return;
  const gen = state.views ? state.gen : null;
  const url = new URL(runHash(state.params, gen), location.href).href;
  const status = $("copyRunStatus");
  try {
    await navigator.clipboard.writeText(url);
    status.textContent = "Run link copied.";
  } catch {
    const field = document.createElement("input");
    field.readOnly = true;
    field.value = url;
    field.setAttribute("aria-label", "Run link");
    status.replaceChildren("Copy this run link: ", field);
    field.focus();
    field.select();
  }
}

// ---------- playback ----------
function show(gen) {
  state.gen = Math.max(0, Math.min(gen, available() - 1));
  $("scrub").value = state.gen;
  $("genLabel").textContent = `Generation ${state.gen} / ${lastGen()}`;
  renderPopulation();
  renderBests();
  renderComparisons();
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
  $("play").textContent = "Play";
  if (wasPlaying && updateAddress) writeHash(paint?.gen ?? state.gen);
}

function play() {
  if (!state.views || lastGen() < 1) return;
  if (state.pending) requestProgress();
  state.pending = null;
  if (state.gen >= lastGen()) requestShow(0);
  $("play").textContent = "Pause";
  writeHash(paint?.gen ?? state.gen);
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
  state.autoplay = false;
  const target = Math.max(0, Math.min(gen, available() - 1));
  requestShow(target);
  requestProgress();
  writeHash(target);
}

function seekEnd() {
  if (!state.total) return;
  if (!state.running) { stepTo(lastGen()); return; }
  pause(false);
  state.autoplay = false;
  state.pending = { gen: lastGen(), final: true };
  requestProgress();
  writeHash(lastGen());
}

function setRunning(running) {
  $("run").disabled = running;
  $("cancel").hidden = !running;
}

function clearRunViews() {
  for (const id of ["bests", "population", "comparisons", "chartLegend", "tileLegend"]) $(id).replaceChildren();
  for (const id of ["comparisonDetails", "domainNote", "refNote"]) $(id).hidden = true;
  $("popTitle").textContent = "Population";
  $("popNote").textContent = "Run to see the first generation.";
  const canvas = $("chart");
  canvas.getContext("2d").clearRect(0, 0, canvas.width, canvas.height);
  $("genLabel").textContent = "Generation –";
  $("scrub").value = 0;
  chartLegend = "";
  paint = null;
}

// One update per frame even when the two Workers deliver many messages in a row.
function renderProgress() {
  const ready = available(), first = !state.views && ready > 0;
  if (first) {
    buildViews();
    renderTileLegend();
    renderDomainNote();
    paint = { gen: state.gen };
  }
  const pending = state.pending;
  if (pending && ready > pending.gen && (!pending.final || complete())) {
    state.pending = null;
    paint = { gen: pending.gen };
    if (addressOnRun) writeHash(pending.gen);
  }
  $("scrub").max = Math.max(0, ready - 1);
  $("scrub").disabled = ready === 0;
  for (const id of ["play", "step"]) $(id).disabled = ready === 0 || lastGen() === 0;
  const end = $("end");
  end.disabled = !state.total || (ready === 0 && !state.running);
  end.textContent = state.cancelled ? "Last generation" : "Final check";
  end.title = state.cancelled ? "Jump to the last recorded generation" : "Jump to the last generation and its held-out evaluation";
  $("copyRunLink").disabled = !state.params;
  const active = $("activeRun"), p = state.params;
  active.hidden = !p;
  if (p) {
    const method = p.method === "both" ? "EA vs. random" : LABELS[p.method];
    const text = `${p.domain === "maze" ? "Maze" : "Zelda"} · ${method} · seed ${p.seed}` +
      (p.pipeline !== "standard" ? ` · ${p.pipeline}` : "") +
      (p.evaluation === "racing" ? " · racing" : p.evaluation === "repeat10" ? " · mean of 10" : "") +
      (p.locks.length ? ` · ${p.locks.length} locked cells` : "");
    active.title = `Symmetry ${p.setting[0]} · ${p.setting.endsWith("wrap") ? "periodic" : "non-periodic"} input`;
    if (active.textContent !== text) active.textContent = text;
  }
  const progress = !state.running ? state.status :
    (state.pending ? `Waiting for generation ${state.pending.gen}${state.pending.final ? " and the final check" : ""}… ` : "Computing… ") +
    methods().map(m => `${SHORT[m]} ${state.runs[m].generations.length}/${state.total}`).join(" · ");
  const status = [draftNotice, progress].filter(Boolean).join(" ") || "Choose settings, then select Run.";
  if ($("status").textContent !== status) $("status").textContent = status;
  if (first && !pending && state.autoplay && !reducedMotion.matches) play();
}

async function start(params, target = null) {
  if (state.running) cancelSearch();
  pause(false);
  const { domain, method, setting, seed, evaluation, generations, pipeline, locks } = params;
  const [symmetry, wrap] = setting.split("/");
  const info = EVALUATIONS[evaluation];
  const list = method === "both" ? ["ea", "random"] : [method];
  const runs = {};
  for (const method of list) {
    const p = { domain, method, seed, generations, symmetry: Number(symmetry), input_periodic: wrap === "wrap", ...info.params };
    if (pipeline !== "standard") p.pipeline = pipeline;
    if (locks.length) p.locked_tiles = locks;
    runs[method] = { params: p, generations: [], final: null, level_size: domain === "maze" ? 8 : 16,
      symmetry: p.symmetry, input_periodic: p.input_periodic };
  }
  const token = ++runToken, t0 = performance.now();
  const pending = target == null ? null : { gen: target, final: target === generations - 1 };
  const current = state = { ...emptyRun(), runs, domain, total: generations, pending, running: true,
    autoplay: !pending, reference: referenceFor(runs[list[0]]), params };
  draftNotice = "";
  $("copyRunStatus").replaceChildren();
  clearRunViews();
  setRunning(true);
  requestProgress();
  writeHash(target);
  loadReference().then(ref => {
    if (!ref || state !== current) return;
    current.reference = referenceFor(runs[list[0]], current.cancelled);
    if (current.views) {
      renderDomainNote();
      for (const v of Object.values(current.views.bests)) v.finalAt = null;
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
    const evals = Object.values(runs).reduce((s, r) => s + r.evaluations, 0);
    const attempts = Object.values(runs).reduce((s, r) => s + r.final.scores.length, 0);
    current.status = `${evals.toLocaleString()} search WFC calls · ${attempts} held-out attempts · ` +
      `${((performance.now() - t0) / 1000).toFixed(2)} s overall.`;
    if (current.views) requestShow(paint?.gen ?? current.gen);
  } catch (err) {
    if (state !== current) return;
    if (token === runToken) cancelSearch(); // an error in one search stops the other
    current.cancelled = true;
    current.total = available();
    current.pending = null;
    current.autoplay = false;
    current.reference = referenceFor(runs[list[0]], true);
    pause(false);
    current.gen = Math.max(0, Math.min(paint?.gen ?? current.gen, lastGen()));
    if (current.views) {
      renderDomainNote();
      requestShow(current.gen);
    }
    current.status = err.cancelled ? `Cancelled after ${current.total} generations.` : `Error: ${err.message}`;
    if (addressOnRun) writeHash(current.total ? current.gen : null);
  } finally {
    if (state === current) {
      current.running = false;
      setRunning(false);
      requestProgress();
    }
  }
}

function loadLabLink() {
  const h = new URLSearchParams(location.hash.slice(1));
  addressOnRun = false;
  try {
    const linked = parseLabLink(h);
    if (!linked) {
      if (state.params && draftTarget == null) writeHash(available() ? state.gen : null);
      requestProgress();
      return;
    }
    const { params, gen, presetName } = linked;
    pause(false);
    state.autoplay = false;
    const same = state.params && runHash(params) === runHash(state.params);
    if (same && (state.running || (available() && (gen == null || gen < available())))) {
      draftNotice = "";
      if (gen != null) {
        if (gen < available() && (gen !== lastGen() || !state.running || complete())) stepTo(gen);
        else {
          state.pending = { gen, final: gen === lastGen() };
          writeHash(gen);
        }
      } else writeHash(available() ? state.gen : null);
      requestProgress();
      return;
    }
    applyLinkedDraft(linked);
    draftNotice = presetName ? "Preset loaded. Select Run to launch it." : gen == null ?
      "Shared settings loaded. Select Run to reproduce the search." :
      `Shared settings loaded. Select Run to replay generation ${gen}.`;
  } catch (err) {
    draftNotice = `Could not open the lab link. ${err.message}`;
  }
  requestProgress();
}

function launchDraft() {
  try {
    const params = draftParams(), target = draftTarget;
    draftTarget = null;
    $("labSettings").open = false;
    start(params, target);
  } catch (err) {
    draftNotice = err.message;
    $("labSettings").open = true;
    requestProgress();
  }
}

const showSpeed = () => { $("speedLabel").textContent = `${SPEEDS[$("speed").value] / 1000} s / generation`; };
$("speed").addEventListener("input", showSpeed);
showSpeed();
$("run").addEventListener("click", e => { if (e.isTrusted) launchDraft(); });
$("cancel").addEventListener("click", cancelSearch);
$("copyRunLink").addEventListener("click", copyRunLink);
$("labPresets").addEventListener("change", e => {
  const name = e.target.value;
  if (name === "custom") restoreCustom();
  else if (Object.hasOwn(PRESETS, name)) {
    applyLinkedDraft({ params: { ...PRESETS[name], locks: [] }, gen: null, presetName: name });
    draftNotice = "Preset loaded. Select Run to launch it.";
    requestProgress();
  }
});
for (const id of ["domain", "method", "setting", "evaluation", "pipeline", "seed", "generations"]) {
  const control = $(id), field = ["seed", "generations"].includes(id) ? "input" : "change";
  control.addEventListener(field, () => {
    if (Object.hasOwn(choices, id) && !control.disabled) choices[id] = control.value;
    editedDraft();
    if (["domain", "evaluation", "pipeline"].includes(id)) syncControls();
    else renderBudget();
  });
}
$("clearLocks").addEventListener("click", () => {
  drafts[$("domain").value].clear();
  editedDraft();
  renderLockGrid();
});
$("seed").max = maxSeed;
syncControls();

$("play").addEventListener("click", () => (state.timer ? pause() : play()));
$("step").addEventListener("click", () => stepTo((paint?.gen ?? state.gen) + 1));
$("end").addEventListener("click", seekEnd);
$("scrub").addEventListener("input", e => stepTo(Number(e.target.value)));
for (const id of ["showBand", "showPaper", "showGen"]) $(id).addEventListener("change", requestChart);
window.addEventListener("resize", requestChart);
window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
  refreshPalette();
  renderLockGrid();
  if (state.views) {
    renderTileLegend();
    for (const v of Object.values(state.views.bests)) v.finalAt = null;
    requestShow(paint?.gen ?? state.gen);
  }
});
reducedMotion.addEventListener("change", e => { if (e.matches) pause(); });
document.addEventListener("keydown", e => {
  if (!state.views || e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey ||
    document.activeElement?.closest("input, select, button, summary, textarea, a")) return;
  const gen = paint?.gen ?? state.gen;
  switch (e.key) {
    case " ": state.timer ? pause() : play(); break;
    case "ArrowRight": stepTo(gen + 1); break;
    case "ArrowLeft": stepTo(gen - 1); break;
    case "Home": stepTo(0); break;
    case "End": seekEnd(); break;
    default: return;
  }
  e.preventDefault();
});
window.addEventListener("hashchange", loadLabLink);
clearRunViews();
setRunning(false);
loadLabLink();
