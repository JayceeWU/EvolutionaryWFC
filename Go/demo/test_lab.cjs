const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const { createContext, runInContext } = require("node:vm");

const source = readFileSync(join(__dirname, "web", "live-lab.js"), "utf8");
const workerSource = readFileSync(join(__dirname, "web", "worker.js"), "utf8");
const reference = readFileSync(join(__dirname, "web", "reference.js"), "utf8");
const html = readFileSync(join(__dirname, "web", "index.html"), "utf8");
const liveLabScript = html.match(/<script\b[^>]*\bsrc="(live-lab\.js[^"]*)"/)[1];
const caseIds = Array.from(html.matchAll(/<button\b[^>]*\bdata-case="([^"]+)"/g), ([, id]) => id);
const e24ControlSpecs = Array.from(html.matchAll(/<button\b[^>]*\bdata-e24-(domain|rep)="([^"]+)"[^>]*>/g),
  ([, kind, value]) => [kind, value]);
const removedChartIds = ["showBand", "showPaper", "showGen", "refNote", "domainNote", "tileLegend"];
const removedSettingsIds = ["domain", "method", "setting", "generations", "pipeline", "evaluation", "labPresets"];
const removedControlIds = ["run", "cancel"];

function serveLabJSON(url) {
  const match = url.pathname.match(/^\/ewfc\/(replays\/(?:e39|e38|e24)\.json)$/);
  if (!match) return { ok: false, status: 404 };
  return { ok: true, json: async () => JSON.parse(readFileSync(join(__dirname, "web", match[1]), "utf8")) };
}

function lab(hash = "", { render = false, serve = serveLabJSON } = {}) {
  const nodes = new Map(), frames = [], workers = [], scripts = [], requests = [];
  const timers = new Map();
  const location = new URL("https://example.test/ewfc/" + hash);
  class Events {
    listeners = new Map();
    addEventListener(name, fn) { this.listeners.set(name, fn); }
    emit(name, data = {}) { this.listeners.get(name)?.({ target: this, currentTarget: this, ...data }); }
  }
  class Node extends Events {
    disabled = false;
    hidden = false;
    open = false;
    value = "";
    items = [];
    attributes = new Map();
    style = { setProperty(name, value) { this[name] = value; } };
    dataset = {};
    className = "";
    classList = {
      contains: name => this.className.split(/\s+/).includes(name),
      toggle: (name, on) => {
        const classes = new Set(this.className.split(/\s+/).filter(Boolean));
        const enabled = on ?? !classes.has(name);
        if (enabled) classes.add(name);
        else classes.delete(name);
        this.className = [...classes].join(" ");
        return enabled;
      },
      add: name => { this.classList.toggle(name, true); },
    };
    get children() { return this.items.filter(child => child instanceof Node); }
    get textContent() { return this.items.map(item => item instanceof Node ? item.textContent : item).join(""); }
    set textContent(value) { this.items = [String(value)]; this._innerHTML = ""; }
    get innerHTML() { return this._innerHTML ?? ""; }
    set innerHTML(value) { this.items = []; this._innerHTML = String(value); }
    replaceChildren(...items) {
      for (const child of this.children) delete child.parentElement;
      this.items = [];
      this._innerHTML = "";
      this.append(...items);
    }
    append(...items) {
      for (const item of items) if (item instanceof Node) item.parentElement = this;
      this.items.push(...items);
    }
    matches(selector) {
      if (selector.startsWith(".")) return this.classList.contains(selector.slice(1));
      const match = selector.match(/^\[data-([\w-]+)(?:=["']?([^"'\]]+)["']?)?\]$/);
      if (!match) return false;
      const key = match[1].replace(/-([a-z])/g, (_, c) => c.toUpperCase());
      return this.dataset[key] != null && (match[2] == null || this.dataset[key] === match[2]);
    }
    closest(selector) { return this.matches(selector) ? this : this.parentElement?.closest(selector) ?? null; }
    querySelectorAll(selector) {
      const parts = selector.split(",").map(part => part.trim());
      const search = node => node.children.flatMap(child => [
        ...(parts.some(part => child.matches(part)) ? [child] : []), ...search(child),
      ]);
      return search(this);
    }
    querySelector(selector) { return this.querySelectorAll(selector)[0] ?? null; }
    emit(name, data = {}) {
      super.emit(name, data);
      if (name === "click") this.parentElement?.emit(name, { target: this, ...data });
    }
    setAttribute(name, value) { this.attributes.set(name, String(value)); }
    getAttribute(name) { return this.attributes.get(name) ?? null; }
    removeAttribute(name) { this.attributes.delete(name); }
    focus() {}
    remove() { this.removed = true; }
    showModal() { this.open = true; }
    close() { this.open = false; }
    getContext() { return new Proxy({}, { get: () => () => {} }); }
  }
  const get = id => {
    if (!nodes.has(id)) nodes.set(id, new Node());
    return nodes.get(id);
  };
  get("speed").value = "4";
  get("runError").hidden = true;
  const buttons = Object.fromEntries(caseIds.map(id => {
    const button = new Node();
    button.dataset.case = id;
    return [id, button];
  }));
  get("caseNav").append(...Object.values(buttons));
  const e24Buttons = Object.fromEntries(e24ControlSpecs.map(([kind, value]) => {
    const node = new Node();
    node.tagName = "BUTTON";
    node.dataset[kind === "domain" ? "e24Domain" : "e24Rep"] = value;
    return [kind + "/" + value, node];
  }));
  get("e24Filters").append(...Object.values(e24Buttons));
  const document = new Events(), window = new Events();
  Object.assign(document, { getElementById: id => [...removedChartIds, ...removedSettingsIds, ...removedControlIds].includes(id) ? null : get(id),
    querySelectorAll: selector => [...get("caseNav").querySelectorAll(selector), ...get("e24Filters").querySelectorAll(selector)],
    createElement: tag => Object.assign(new Node(), { tagName: tag.toUpperCase() }),
    currentScript: { src: new URL(liveLabScript, location).href },
    head: { append: script => scripts.push(script) } });
  Object.assign(window, { matchMedia: () => ({ matches: true, addEventListener() {} }) });
  class Worker extends Events {
    constructor(url) { super(); this.url = new URL(url, location); this.posted = []; workers.push(this); }
    postMessage(params) { this.request = params; this.posted.push(params); }
    terminate() { this.terminated = true; }
    send(data) { this.onmessage?.({ data }); this.emit("message", { data }); }
  }
  const replace = (_data, _unused, url) => { location.href = new URL(url, location); };
  const context = createContext({
    document, window, location, Worker, URL, URLSearchParams, performance,
    navigator: { hardwareConcurrency: 8 }, fetch: async url => {
      requests.push(String(url));
      return serve(new URL(url, location));
    },
    getComputedStyle: () => ({ getPropertyValue: () => "" }),
    history: { replaceState: replace, pushState: replace },
    requestAnimationFrame: fn => frames.push(fn),
    setTimeout: (fn, delay) => {
      const id = Symbol();
      timers.set(id, { fn, delay });
      return id;
    },
    clearTimeout: id => timers.delete(id),
  });
  const run = code => runInContext(code, context);
  run(source);
  // Use actual DOM/card updates when given complete generation records.
  // The other tests use minimal records to exercise only routing, workers and playback state.
  if (!render) run(`buildViews = () => { state.views = { bests: {} }; };
    show = gen => { state.gen = gen; };`);
  const flush = () => { while (frames.length) frames.shift()(); };
  const tick = () => {
    const timer = timers.entries().next().value;
    assert.ok(timer, "playback schedules a timer");
    const [id, { fn, delay }] = timer;
    timers.delete(id);
    fn();
    flush();
    return delay;
  };
  const settle = async () => { await new Promise(setImmediate); flush(); };
  const navigate = hash => { location.hash = hash; window.emit("hashchange"); flush(); };
  const change = (id, value, kind = "change") => { get(id).value = value; get(id).emit(kind); flush(); };
  const pick = id => { buttons[id].emit("click", { isTrusted: true }); flush(); };
  const parse = hash => JSON.parse(run(`JSON.stringify(parseLabLink(new URLSearchParams(${JSON.stringify(hash)})))`));
  const chooseE24 = (kind, value) => { e24Buttons[kind + "/" + value].emit("click", { isTrusted: true }); flush(); };
  return { get, run, flush, tick, settle, navigate, change, pick, chooseE24, location, parse, workers, scripts, requests,
    buttons, e24Buttons, timers };
}

function populationFrame(generation, { base, bestIndex, tile, origins = [] }) {
  const grid = (size, value) => Array.from({ length: size }, () => Array(size).fill(value));
  const individuals = Array.from({ length: 10 }, (_, i) => ({
    genotype: grid(4, tile), origin: origins[i] ?? { kind: "random" }, level: grid(8, tile),
    fitness: base + (i === bestIndex ? 0.09 : i * 0.005), status: "success", samples: 1,
  }));
  const winner = individuals[bestIndex];
  return {
    generation, individuals, best_index: bestIndex, record: { best: winner.fitness, mean: base + 0.03 },
    best_so_far: { genotype: winner.genotype, level: winner.level, fitness: winner.fitness, generation },
  };
}

// Held-out levels of a final check, one per WFC seed from start.
const heldOut = (count, level = () => ({}), start = 30) =>
  Array.from({ length: count }, (_, k) => ({ seed: start + k, score: 1, level: null, ...level(k) }));

function pressPlay(a, isTrusted = true) {
  a.get("play").emit("click", { isTrusted });
  a.flush();
}

function pressEnabled(a, id) {
  const button = a.get(id);
  assert.equal(button.disabled, false, `${id} is available without pressing Play`);
  button.emit("click", { isTrusted: true });
  a.flush();
}

async function launchPopulationRun({ paused = true } = {}) {
  const a = lab("#case=maze", { render: true });
  a.flush();
  assert.equal(a.get("population").children.filter(node => node.classList.contains("population-group")).length, 0);
  pressPlay(a);
  if (paused) pressPlay(a);
  for (const worker of a.workers) worker.send({ type: "ready" });
  await a.settle();
  return a;
}

function populationGroups(a) {
  return a.get("population").children.filter(node => node.classList.contains("population-group"));
}

function individualCards(group) {
  const grid = group.children.find(node => node.classList.contains("population-grid"));
  return grid.children.filter(node => node.classList.contains("indiv"));
}

test("both populations show the current generation, including during fast playback", async () => {
  const a = await launchPopulationRun();
  const ea = a.workers.find(worker => worker.request.method === "ea");
  const random = a.workers.find(worker => worker.request.method === "random");
  ea.send({ type: "generation", generation: populationFrame(0, { base: 0.2, bestIndex: 2, tile: 0 }) });
  a.flush();
  assert.equal(populationGroups(a).length, 0, "wait for both methods to have a generation");
  random.send({ type: "generation", generation: populationFrame(0, { base: 0.4, bestIndex: 5, tile: 1 }) });
  a.flush();

  const groups = populationGroups(a);
  assert.equal(groups.length, 2);
  assert.deepEqual(groups.map(group => group.style["--swatch"]), ["var(--run-ea)", "var(--run-random)"]);
  assert.deepEqual(groups.map(group => group.children[0].children[0].textContent), ["Evolutionary search", "Random search"]);
  const [eaCards, randomCards] = groups.map(individualCards);
  assert.deepEqual([eaCards.length, randomCards.length], [10, 10]);
  const winnerIndex = cards => cards.findIndex(card => card.classList.contains("best"));
  assert.deepEqual([winnerIndex(eaCards), winnerIndex(randomCards)], [2, 5]);
  const badge = card => card.children[0].children.find(node => node.classList.contains("badge"));
  assert.equal(badge(eaCards[0]).textContent, "New");

  ea.send({ type: "generation", generation: populationFrame(1, { base: 0.3, bestIndex: 1, tile: 0,
    origins: [{ kind: "mutant", parent: 0 }, { kind: "copy", parent: 4 }, { kind: "elite", parent: 2 }] }) });
  random.send({ type: "generation", generation: populationFrame(1, { base: 0.6, bestIndex: 0, tile: 1 }) });
  a.change("speed", "6", "input");
  pressPlay(a);
  assert.equal(a.tick(), 20);
  assert.equal(a.get("genLabel").textContent, "Generation 2 / 100");
  for (const [i, group] of populationGroups(a).entries()) assert.equal(group, groups[i]);
  assert.deepEqual(groups.map(group => Number(group.dataset.generation)), [1, 1]);
  assert.deepEqual([winnerIndex(eaCards), winnerIndex(randomCards)], [1, 0]);
  assert.deepEqual(eaCards.slice(0, 3).map(card => badge(card).textContent), ["Mutate #1 =", "Copy #5", "Keep #3"]);
  assert.match(badge(eaCards[0]).title, /unchanged/);
  assert.deepEqual(randomCards.map(card => badge(card).textContent), Array(10).fill("New"));
  const fitness = card => card.children[1].children.find(node => node.classList.contains("fit")).textContent;
  assert.equal(fitness(eaCards[0]), "0.300");
  assert.equal(fitness(randomCards[0]), "0.690");

  // A mutant matching the random method's previous parent, but not the EA's, must use its own run.
  const mutantBadge = genotypeFrom => a.run(`originText(state.runs.random, {
    origin: { kind: "mutant", parent: 0 }, genotype: state.runs.${genotypeFrom}.generations[0].individuals[0].genotype
  }, 1)[2]`);
  assert.match(mutantBadge("random"), /unchanged/);
  assert.equal(mutantBadge("ea"), "");
});

test("playback displays generations 1 through 100 without changing slider or link indices", async () => {
  const a = await launchPopulationRun();
  const generation = g => populationFrame(g, { base: 0.2, bestIndex: 2, tile: 0 });
  assert.ok(a.workers.every(worker => worker.request.generations === 100));
  assert.equal(a.get("scrub").getAttribute("aria-valuetext"), null);
  for (const worker of a.workers) worker.send({ type: "generation", generation: generation(0) });
  a.flush();

  const expectGeneration = (g, text) => {
    a.change("scrub", String(g), "input");
    const label = `Generation ${text} / 100`;
    assert.equal(a.get("genLabel").textContent, label);
    assert.equal(a.get("scrub").getAttribute("aria-valuetext"), label);
    assert.equal(a.get("popTitle").textContent, `Generation ${text} population`);
    assert.equal(Number(a.get("scrub").value), g);
    assert.equal(a.run("state.gen"), g);
    assert.equal(new URLSearchParams(a.location.hash.slice(1)).get("gen"), String(g));
  };
  expectGeneration(0, 1);
  assert.equal(Number(a.get("scrub").max), 99, "the slider spans every planned generation from the start");

  for (let g = 1; g < 100; g++) {
    for (const worker of a.workers) worker.send({ type: "generation", generation: generation(g) });
  }
  a.flush();
  expectGeneration(99, 100);
  assert.equal(Number(a.get("scrub").max), 99);
  assert.equal(a.run("state.runs.ea.generations.at(-1).generation"), 99);
});

test("only five cases are navigable and experimental settings are not form controls", () => {
  assert.deepEqual(caseIds, ["maze", "zelda", "e39", "e38", "e24"]);
  const dropdowns = Array.from(html.matchAll(/<select\b[^>]*\bid="([^"]+)"/gi), ([, id]) => id);
  assert.deepEqual(dropdowns.sort(), ["e24Seed", "reportSeed"]);
  for (const id of removedSettingsIds) assert.ok(!html.includes('id="' + id + '"'), id + " was removed");
  const inputs = Array.from(html.matchAll(/<input\b[^>]*\bid="([^"]+)"/g), ([, id]) => id);
  assert.deepEqual(inputs.sort(), ["replayScrub", "scrub", "seed", "speed"]);
});

test("the live controls use Play without separate Run or Cancel buttons", () => {
  assert.match(html, /<button\b[^>]*\bid="play"[^>]*>Play<\/button>/);
  assert.match(html, /<button\b[^>]*\bid="e24Final"[^>]*>Final check<\/button>/);
  for (const id of removedControlIds) assert.ok(!html.includes('id="' + id + '"'), id + " was removed");
});

test("the cases show fixed values without redundant header text", () => {
  assert.match(html, /<p\b(?=[^>]*\bid="caseKicker")(?=[^>]*\bhidden\b)[^>]*>/);
  assert.doesNotMatch(html, /\bid="(?:caseIntro|caseSettingsTitle)"|Fixed experiment settings/);

  const a = lab();
  const expectSettings = labels => {
    const settings = a.get("caseSettings").children;
    assert.deepEqual(settings.map(pair => pair.children[0].textContent), labels);
    assert.ok(settings.every(pair => pair.children[1].textContent.trim()));
  };
  const expectLiveHeader = domain => {
    assert.equal(a.get("caseKicker").hidden, true);
    assert.match(a.get("caseTitle").textContent, new RegExp(`${domain}.*EA vs\\. Random`, "i"));
    assert.equal(a.get("caseMode").textContent, "Live run · computed in your browser");
    expectSettings(["Level", "WFC", "Boundaries", "Search", "Validation"]);
    assert.match(a.get("caseSettings").textContent, domain === "Maze" ? /8×8/ : /16×16/);
  };

  expectLiveHeader("Maze");
  a.pick("zelda");
  expectLiveHeader("Zelda");
  for (const [id, kicker, labels, mode] of [
    ["e39", "Table 1 · E39", ["Level", "Search", "Budget", "Search seeds", "Final check"],
      "Live run · computed in your browser, then compared with the recorded Table 1"],
    ["e38", "Table 2 · E38", ["Level", "After WFC", "Search", "Search seeds", "Final check"],
      "Live run · computed in your browser, then compared with the recorded Table 2"],
    ["e24", "Table 3 · E24", ["Domains", "Representations", "Algorithms", "Search", "Validation"],
      "Recorded replay · loaded from the report's recording"],
  ]) {
    a.pick(id);
    assert.equal(a.get("caseKicker").hidden, false);
    assert.equal(a.get("caseKicker").textContent, kicker);
    assert.equal(a.get("caseMode").textContent, mode);
    assert.equal(a.get("caseMode").dataset.mode, id === "e24" ? "recorded" : "live");
    expectSettings(labels);
  }
  a.pick("maze");
  expectLiveHeader("Maze");
});

test("run settings have no summary block and the error alert starts hidden", () => {
  assert.doesNotMatch(html, /\bid="(?:runBudget|activeRun|status)"|\brun-notes\b/);
  assert.match(html, /<p\b(?=[^>]*\bid="runError")(?=[^>]*\brole="alert")(?=[^>]*\bhidden\b)[^>]*>/);
  const a = lab();
  a.flush();
  assert.equal(a.get("runError").hidden, true);

  a.change("seed", "-1");
  assert.equal(a.workers.length, 2, "an invalid seed starts no new search");
  assert.equal(a.run("state.params.seed"), 25);
  assert.equal(a.get("runError").hidden, false);
  assert.match(a.get("runError").textContent, /Seed must be a whole number from 0 to/);

  a.change("seed", "25", "input");
  assert.equal(a.get("runError").hidden, true);
});

test("the chart has a canvas and legend but no options or notes panel", () => {
  assert.match(html, /<canvas\b[^>]*\bid="chart"/);
  assert.match(html, /\bid="chartLegend"/);
  assert.doesNotMatch(html, /\bchart-details\b|Chart options and notes/);
  for (const id of removedChartIds) assert.ok(!html.includes(`id="${id}"`), `${id} was removed`);
});

test("Best so far sits between the population and the chart", () => {
  const order = ["populationDetails", "bestSoFar", "chartCard"].map(id => html.indexOf(`id="${id}"`));
  assert.ok(order.every((at, i) => at > 0 && (i === 0 || at > order[i - 1])));
});

test("the lab opens Maze on its final check; switching cases keeps their seed choices separate", () => {
  const a = lab();
  a.flush();
  assert.equal(a.get("liveCase").hidden, false);
  assert.equal(a.get("replayCase").hidden, true);
  assert.equal(a.buttons.maze.getAttribute("aria-current"), "true");
  assert.equal(Number(a.get("seed").value), 25);
  assert.equal(a.workers.length, 2);
  assert.equal(a.run("state.pending?.final"), true);
  assert.equal(a.get("popNote").textContent, "Computing the final check…");
  assert.equal(a.get("seed").disabled, false, "the seed can change while the search runs");
  for (const id of ["play", "step", "end"]) assert.equal(a.get(id).disabled, false, id);

  a.change("seed", "77", "input");
  a.pick("zelda");
  assert.equal(a.buttons.zelda.getAttribute("aria-current"), "true");
  assert.match(a.get("caseTitle").textContent, /Zelda/);
  assert.equal(Number(a.get("seed").value), 7);
  a.change("seed", "55", "input");
  a.pick("maze");
  assert.equal(Number(a.get("seed").value), 77);
  a.pick("zelda");
  assert.equal(Number(a.get("seed").value), 55);
  assert.equal(a.run("JSON.stringify(state.params)"), JSON.stringify({ domain: "zelda", seed: 55 }));
  assert.equal(a.run("state.pending?.final"), true);
});

test("committing a Case 1 or 2 seed runs it to the final check without Play", async () => {
  const a = lab("#case=maze");
  a.flush();
  const workers = [...a.workers];
  for (const worker of workers) worker.send({ type: "ready" });
  await a.settle();
  for (const worker of workers) {
    worker.send({ type: "generation", generation: { generation: 0 } });
    worker.send({ type: "result", run: { evaluations: 1000, final: { scores: Array(30).fill(1) } } });
  }
  await a.settle();
  a.change("seed", "31");
  await a.settle();
  assert.equal(new URLSearchParams(a.location.hash.slice(1)).get("seed"), "31");
  assert.deepEqual(a.workers, workers, "the idle workers are reused");
  assert.ok(workers.every(worker => worker.request.seed === 31 && worker.posted.length === 2));
  assert.equal(a.run("state.pending?.final"), true);
  assert.equal(a.timers.size, 0);
});

test("only compatible links may restore a case, an allowed seed and a zero-based position", async () => {
  const a = lab();
  assert.deepEqual(a.parse("case=zelda&seed=9007199254740991&gen=99"), { id: "zelda", seed: 9007199254740991, gen: 99 });
  assert.deepEqual(a.parse("domain=maze&method=both&setting=8/wrap&seed=31&gens=100&gen=3"),
    { id: "maze", seed: 31, gen: 3 });
  for (const invalid of ["case=unknown", "case=maze&seed=9007199254740992", "case=maze&seed=1.1",
    "case=maze&seed=-1", "case=maze&gen=100", "case=maze&gen=1.1",
    "domain=maze&method=ea", "domain=zelda&setting=8/open", "domain=maze&gens=20", "domain=zelda&pipeline=placement"]) {
    a.navigate("#" + invalid);
    assert.equal(a.get("runError").hidden, false, invalid);
    assert.match(a.get("runError").textContent, /Could not open the lab link/i);
  }
  a.navigate("#case=zelda&seed=42");
  assert.equal(a.get("runError").hidden, true);
  assert.equal(Number(a.get("seed").value), 42);
  const workers = a.workers.filter(worker => !worker.terminated);
  for (const worker of workers) worker.send({ type: "ready" });
  await a.settle();
  assert.deepEqual(workers.map(worker => worker.request.method), ["ea", "random"]);
  for (const { request } of workers) {
    assert.equal(request.domain, "zelda");
    assert.equal(request.seed, 42);
    assert.equal(request.symmetry, 8);
    assert.equal(request.input_periodic, true);
    assert.equal(request.generations, 100);
    assert.equal(request.pipeline ?? "standard", "standard");
    assert.equal(request.evaluation ?? "single", "single");
  }
});

test("Case 1 opens on the final check, and Play can still show it from the start and pause before both first generations arrive", async () => {
  const a = lab("#case=maze&seed=25");
  a.flush();
  assert.equal(a.workers.length, 2);
  assert.equal(a.run("state.pending?.final"), true);
  assert.equal(a.timers.size, 0);
  pressPlay(a);
  assert.equal(a.workers.length, 2);
  assert.equal(a.run("state.pending"), null);
  assert.equal(a.get("play").textContent, "Pause");
  assert.equal(a.get("play").disabled, false);
  assert.equal(a.timers.size, 1, "Play starts listening even before WASM is ready");
  a.tick();
  assert.equal(a.run("available()"), 0);
  assert.equal(a.get("play").textContent, "Pause");
  const workers = [...a.workers];
  for (const worker of workers) worker.send({ type: "ready" });
  await a.settle();
  assert.ok(workers.every(worker => worker.request.seed === 25));
  const firstRequests = workers.map(worker => worker.request);
  workers[0].send({ type: "generation", generation: { generation: 0 } });
  a.flush();
  assert.equal(a.run("available()"), 0);
  pressPlay(a);
  assert.equal(a.get("play").textContent, "Play");
  assert.equal(a.timers.size, 0);
  assert.ok(workers.every(worker => !worker.terminated));
  workers[1].send({ type: "generation", generation: { generation: 0 } });
  for (const worker of workers) {
    for (let generation = 1; generation < 3; generation++) worker.send({ type: "generation", generation: { generation } });
  }
  a.flush();
  assert.equal(a.run("available()"), 3);
  assert.equal(a.run("state.gen"), 0);
  assert.equal(a.timers.size, 0);
  pressPlay(a);
  assert.equal(a.get("play").textContent, "Pause");
  a.tick();
  assert.equal(a.run("state.gen"), 1);
  assert.deepEqual(a.workers, workers);
  assert.deepEqual(workers.map(worker => worker.request), firstRequests);
  assert.ok(workers.every(worker => worker.posted.length === 1));
  assert.equal(a.get("runError").hidden, true);
  pressPlay(a);
  const shared = new URLSearchParams(a.location.hash.slice(1));
  assert.equal(shared.get("case"), "maze");
  assert.equal(shared.get("seed"), "25");
  assert.equal(shared.get("gen"), "1");
});

test("pausing pins the displayed generation while both searches finish, and Play reuses their result", async () => {
  const a = await launchPopulationRun({ paused: false });
  const workers = [...a.workers];
  const generation = g => populationFrame(g, { base: 0.5, bestIndex: 0, tile: 1 });
  const sendGenerations = (first, stop) => {
    for (let g = first; g < stop; g++) {
      for (const worker of workers) worker.send({ type: "generation", generation: generation(g) });
    }
    a.flush();
  };
  const done = { type: "result", run: { evaluations: 1000, final: {
    mean: 1, scores: Array(30).fill(1), qualifications: { connected: 30, path_32: 0 },
    levels: heldOut(30, () => ({ connected: true, path: 10 })),
  } } };
  sendGenerations(0, 3);
  a.tick();
  assert.equal(a.get("genLabel").textContent, "Generation 2 / 100");
  pressPlay(a);
  assert.equal(a.get("play").textContent, "Play");
  assert.equal(a.timers.size, 0);

  sendGenerations(3, 100);
  workers[0].send(done);
  await a.settle();
  assert.equal(a.run("complete()"), false, "both search methods must finish");
  workers[1].send(done);
  await a.settle();
  assert.equal(a.run("complete()"), true);
  assert.equal(a.get("genLabel").textContent, "Generation 2 / 100");
  assert.equal(a.timers.size, 0);
  assert.ok(workers.every(worker => worker.posted.length === 1 && !worker.terminated));

  pressPlay(a);
  a.tick();
  assert.equal(a.get("genLabel").textContent, "Generation 3 / 100");
  for (let i = 0; a.timers.size && i < 100; i++) a.tick();
  assert.equal(a.timers.size, 0);
  assert.equal(a.get("genLabel").textContent, "Generation 100 / 100");
  pressPlay(a);
  assert.equal(a.get("genLabel").textContent, "Generation 1 / 100");
  assert.equal(a.get("play").textContent, "Pause");
  assert.deepEqual(a.workers, workers);
  assert.ok(workers.every(worker => worker.posted.length === 1));
  pressPlay(a);
});

test("a shared final generation waits for both held-out results", async () => {
  const a = lab("#case=maze&seed=7&gen=99");
  a.flush();
  assert.equal(Number(a.get("seed").value), 7);
  assert.equal(a.workers.length, 2);
  assert.equal(a.get("runError").hidden, true);
  const [ea, random] = a.workers;
  for (const worker of a.workers) worker.send({ type: "ready" });
  await a.settle();
  for (const worker of a.workers) {
    assert.equal(worker.request.generations, 100);
    assert.equal(worker.request.seed, 7);
    for (let gen = 0; gen < 100; gen++) worker.send({ type: "generation", generation: {} });
  }
  a.flush();
  assert.equal(a.run("state.gen"), 0);
  assert.equal(a.run("state.pending?.gen"), 99);
  assert.equal(a.run("state.pending?.final"), true);
  assert.equal(a.run("complete()"), false);
  const result = { type: "result", run: { evaluations: 1000, final: { scores: Array(30).fill(1) } } };
  ea.send(result);
  await a.settle();
  assert.equal(a.run("state.gen"), 0);
  random.send(result);
  await a.settle();
  assert.equal(a.run("state.gen"), 99);
  assert.equal(a.run("state.pending"), null);
  assert.equal(a.run("complete()"), true);
  assert.equal(a.run("state.runs.ea.final.scores.length"), 30);
  assert.equal(a.get("end").textContent, "Final check");
  assert.equal(a.get("runError").hidden, true);
  assert.equal(new URLSearchParams(a.location.hash.slice(1)).get("gen"), "99");
});

test("consecutive searches reuse both ready workers and expose a search error", async () => {
  const a = lab("#case=maze");
  pressPlay(a);
  pressPlay(a);
  const workers = [...a.workers];
  assert.equal(workers.length, 2);
  assert.ok(workers.every(worker => worker.request === undefined));
  for (const worker of workers) worker.send({ type: "ready" });
  await a.settle();
  for (const worker of workers) {
    worker.send({ type: "generation", generation: { generation: 0 } });
    worker.send({ type: "result", run: { evaluations: 1000, final: { scores: Array(30).fill(1) } } });
  }
  await a.settle();
  assert.equal(a.get("seed").disabled, false);

  a.change("seed", "31", "input");
  pressPlay(a);
  await a.settle();
  assert.deepEqual(a.workers, workers);
  assert.ok(workers.every(worker => worker.request.seed === 31));
  assert.equal(a.run("available()"), 0);
  workers[0].send({ type: "error", message: "invalid parameters" });
  await a.settle();
  assert.equal(a.get("runError").hidden, false);
  assert.match(a.get("runError").textContent, /invalid parameters/);
  assert.equal(a.get("seed").disabled, false);
  pressPlay(a);
  for (const worker of a.workers.slice(workers.length)) worker.send({ type: "ready" });
  await a.settle();
  const retryWorkers = a.workers.filter(worker => !worker.terminated);
  assert.equal(retryWorkers.length, 2);
  assert.ok(retryWorkers.every(worker => worker.request.seed === 31));
  assert.deepEqual(retryWorkers.map(worker => worker.request.method).sort(), ["ea", "random"]);
  assert.equal(a.get("runError").hidden, true);
  a.pick("zelda");
  await a.settle();
});

test("switching cases before readiness ignores both terminated workers' late messages", async () => {
  const a = lab("#case=maze");
  pressPlay(a);
  const old = [...a.workers];
  assert.equal(old.length, 2);
  a.pick("zelda");
  await a.settle();
  assert.ok(old.every(worker => worker.terminated && worker.request === undefined));
  assert.equal(a.get("runError").hidden, true);

  pressPlay(a);
  const next = a.workers.slice(2);
  assert.equal(next.length, 2);
  for (const worker of next) worker.send({ type: "ready" });
  await a.settle();
  assert.ok(next.every(worker => worker.request.domain === "zelda"));
  for (const worker of old) {
    worker.send({ type: "ready" });
    worker.send({ type: "generation", generation: { generation: 99 } });
    worker.send({ type: "result", run: {} });
    worker.send({ type: "worker-error", message: "old runtime stopped" });
  }
  assert.equal(a.run("available()"), 0);
  assert.equal(a.get("runError").hidden, true);
  next[0].send({ type: "worker-error", message: "new runtime stopped" });
  await a.settle();
  assert.equal(a.get("runError").hidden, false);
  assert.match(a.get("runError").textContent, /new runtime stopped/);
  assert.ok(next.every(worker => worker.terminated));
});

test("live workers use the same asset version as the page script", async () => {
  const a = lab("#case=maze");
  const version = new URL(liveLabScript, a.location).searchParams.get("v");
  assert.ok(version, "the page script declares an asset version");
  const expected = new URL("worker.js", a.location);
  expected.searchParams.set("v", version);

  pressPlay(a);
  assert.equal(a.workers.length, 2);
  assert.ok(a.workers.every(worker => worker.url.href === expected.href));
  a.pick("zelda");
  await a.settle();
});

test("the worker loads versioned runtime assets, streams a live search and returns a Case 5 replay", async () => {
  const requests = [], messages = [];
  let started;
  const self = {
    location: { href: "https://example.test/ewfc/worker.js?v=test-release" },
    addEventListener(event, callback) {
      assert.equal(event, "ewfc-ready");
      started = callback;
    },
    ewfcRun(request, onGeneration) {
      assert.deepEqual(JSON.parse(request), { domain: "maze", method: "ea" });
      onGeneration('{"generation":0}');
      return '{"run":{"evaluations":1000}}';
    },
    ewfcReplayE24(condition, seed) {
      assert.equal(condition, "maze/wfc_symmetry8/ga");
      assert.equal(seed, 29);
      return JSON.stringify({ run: { condition, seed } });
    },
  };
  class Go {
    run() { started(); return new Promise(() => {}); }
  }
  runInContext(workerSource, createContext({ self, URL, Go,
    importScripts: url => { requests.push(url); },
    fetch: async url => {
      requests.push(url);
      return { ok: true, headers: { get: () => "application/wasm" } };
    },
    WebAssembly: { instantiateStreaming: async () => ({ instance: {} }) },
    postMessage: message => messages.push(message),
  }));
  await new Promise(setImmediate);
  assert.deepEqual(requests, ["wasm_exec.js?v=test-release", "ewfc.wasm?v=test-release"]);
  assert.equal(messages.at(-1).type, "ready");

  self.onmessage({ data: { domain: "maze", method: "ea" } });
  assert.equal(messages.at(-2).type, "generation");
  assert.equal(messages.at(-2).generation.generation, 0);
  assert.equal(messages.at(-1).type, "result");
  assert.equal(messages.at(-1).run.evaluations, 1000);

  const count = messages.length;
  self.onmessage({ data: { case: "e24", condition: "maze/wfc_symmetry8/ga", seed: 29 } });
  assert.deepEqual(messages.slice(count).map(message => message.type), ["result"]);
  assert.equal(messages.at(-1).run.condition, "maze/wfc_symmetry8/ga");
  assert.equal(messages.at(-1).run.seed, 29);
});

const recording = id => JSON.parse(readFileSync(join(__dirname, "web", "replays", id + ".json"), "utf8"));
const descend = node => node.children.flatMap(child => [child, ...descend(child)]);
const replayPosition = a => Number(a.get("replayScrub").value);
const moveReplay = (a, position) => a.change("replayScrub", String(position), "input");
const replayEnd = a => Number(a.get("replayScrub").max);
function recordedE24Average(runs, condition) {
  const rows = runs.filter(run => run.condition === condition.id);
  return rows.reduce((sum, run) => sum + (run.scoreSum ?? 0) / (run.attempts || 1), 0) / rows.length;
}

function captureMaps(a) {
  a.run("const realDrawGridForTest = drawGrid; drawGrid = (canvas, grid, domain, ...args) => {" +
    "canvas.recordedTiles = JSON.stringify(grid ?? null); canvas.recordedDomain = domain;" +
    "return realDrawGridForTest(canvas, grid, domain, ...args); };");
}

const e24Cards = a => a.get("replayScene").querySelectorAll(".e24-map-card");
const e24Card = (a, algorithm) => e24Cards(a).find(card => card.dataset.algorithm === algorithm);
const e24MapButton = card => card.querySelector(".e24-map-button");
const e24Mean = card => card.querySelector(".e24-table-mean").textContent.match(/\b\d\.\d{3}\b/)?.[0];
const e24HeldOut = card => card.querySelector(".e24-held-out");
const e24HeldOutTiles = card => e24HeldOut(card).querySelector(".level-wall").children;

function assertCardMaps(card, input, level, domain) {
  const button = e24MapButton(card);
  const visible = node => !node.hidden && (node === button || visible(node.parentElement));
  const bitmaps = descend(button).filter(node => node.tagName === "CANVAS" && visible(node) &&
    node.recordedTiles && node.recordedTiles !== "null");
  assert.deepEqual(bitmaps.map(node => node.recordedTiles).sort(),
    [input, level].filter(Boolean).map(grid => JSON.stringify(grid)).sort());
  assert.ok(bitmaps.every(node => node.recordedDomain === domain));
}

function assertHeldOutWall(card, row, domain) {
  assert.equal(e24HeldOut(card).hidden, false);
  const tiles = e24HeldOutTiles(card);
  assert.deepEqual(tiles.map(tile => tile.recordedTiles), row.samples.map(sample => JSON.stringify(sample.level ?? null)));
  assert.ok(tiles.every(tile => tile.recordedDomain === domain));
  assert.match(e24HeldOut(card).textContent, /WFC seeds 30–59/);
  assert.match(e24HeldOut(card).textContent, new RegExp(`Held-out mean ${(row.scoreSum / row.attempts).toFixed(3)}`));
}

const e24Example = (data, domain, rep, algorithm) =>
  data.runs.find(row => row.seed === 0 && row.condition === [domain, rep, algorithm].join("/"));

test("recordings contain the exact report budgets and one detailed seed per condition", () => {
  for (const [id, firstSeed, tableGroups, tableCalls, tableAttempts] of [
    ["e39", 4000, 3, 90000, 9000], ["e38", 4100, 2, 30000, 6000], ["e24", 0, 24, 720000, 14400],
  ]) {
    const data = recording(id);
    if (id === "e24") assert.equal(data.version, 2);
    else assert.ok([1, 2].includes(data.version));
    assert.equal(data.case, id);
    const extraE38Arm = id === "e38" && data.conditions.length === 3;
    const groups = tableGroups + (extraE38Arm ? 1 : 0);
    const calls = tableCalls + (extraE38Arm ? 30000 : 0);
    const attempts = tableAttempts + (extraE38Arm ? 3000 : 0);
    if (id === "e38") assert.deepEqual(data.conditions.map(condition => condition.id),
      extraE38Arm ? ["uniform", "random", "ea"] : ["uniform", "ea"]);
    assert.equal(data.conditions.length, groups);
    assert.equal(data.runs.length, 30 * groups);
    assert.equal(data.runs.reduce((sum, row) => sum + row.searchCalls, 0), calls);
    assert.equal(data.runs.reduce((sum, row) => sum + row.attempts, 0), attempts);
    for (const [i, row] of data.runs.entries()) {
      const config = data.conditions[i % groups];
      assert.equal(row.condition, config.id);
      assert.equal(row.seed, firstSeed + Math.floor(i / groups));
      assert.equal(row.searchCalls, config.searchCalls);
      assert.equal(row.attempts, config.attempts);
      if (row.seed !== firstSeed) {
        assert.ok(!row.search?.length && !row.samples?.length);
        continue;
      }
      if (row.searchCalls > 0) {
        assert.deepEqual(row.search.map(point => point.calls), [100, 200, 300, 400, 500, 600, 700, 800, 900, 1000]);
        assert.ok(row.search.every(point => Number.isFinite(point.score)));
        if (id === "e24") {
          const size = config.domain === "maze" ? 8 : 16;
          assert.ok(row.search.every(point => point.level.length === size));
          assert.ok(row.search.every(point => config.representation === "direct" ? !point.input : point.input.length === 4));
        }
      }
      if (row.attempts > 0) {
        assert.ok(row.samples.length >= 3);
        assert.equal(row.samples.at(-1).at, row.attempts);
        assert.ok(row.samples.some(sample => sample.level || sample.raw), id + " records an actual generated map");
        if (id === "e24") {
          assert.deepEqual(row.samples.map(sample => sample.at), Array.from({ length: 30 }, (_, i) => i + 1));
          assert.deepEqual(row.samples.map(sample => sample.seed), Array.from({ length: 30 }, (_, i) => i + 30));
        }
      }
    }
  }
});

test("all 24 recorded representation means match the saved Table 3 conditions", () => {
  const path = join(__dirname, "..", "..", "Python", "EA", "experiments", "e24_algorithm_comparison", "table.csv");
  const [columns, ...rows] = readFileSync(path, "utf8").trim().split(/\r?\n/).map(line => line.split(","));
  const archived = new Map();
  for (const values of rows) {
    const row = Object.fromEntries(columns.map((column, i) => [column, values[i]]));
    if (row.population === "10" && row.budget === "1000") {
      archived.set([row.domain, row.representation, row.algorithm].join("/"), Number(row.final_mean));
    }
  }
  const data = recording("e24");
  assert.equal(archived.size, data.conditions.length);
  for (const condition of data.conditions) {
    const mean = recordedE24Average(data.runs, condition);
    assert.ok(Math.abs(mean - archived.get(condition.id)) < 1e-12, condition.id);
  }
});

test("Case 5 opens on final maps and preserves all 24 Table 3 means", async () => {
  const a = lab("#case=e24");
  captureMaps(a);
  await a.settle();
  const data = recording("e24");
  assert.equal(a.get("e24Filters").hidden, false);
  assert.equal(a.get("replayScene").querySelector(".replay-curve"), null);
  assert.equal(replayPosition(a), 9);
  assert.equal(replayEnd(a), 9);
  assert.match(a.get("replayStatus").textContent + a.get("replayScene").textContent, /1,000\s*\/\s*1,000/);
  assert.equal(a.e24Buttons["domain/maze"].getAttribute("aria-pressed"), "true");
  assert.equal(a.e24Buttons["rep/wfc_symmetry8"].getAttribute("aria-pressed"), "true");

  for (const domain of ["maze", "zelda"]) {
    a.chooseE24("domain", domain);
    for (const rep of ["direct", "wfc_symmetry1", "wfc_symmetry8"]) {
      a.chooseE24("rep", rep);
      assert.equal(replayPosition(a), 9);
      assert.equal(replayEnd(a), 9, "the slider spans the ten search checkpoints in every group");
      assert.deepEqual(e24Cards(a).map(card => card.dataset.algorithm), ["ea", "random", "ga", "es"]);
      for (const card of e24Cards(a)) {
        const row = e24Example(data, domain, rep, card.dataset.algorithm);
        const condition = data.conditions.find(c => c.id === row.condition);
        assertCardMaps(card, row.search.at(-1).input, row.search.at(-1).level, domain);
        if (rep === "direct") assert.equal(e24HeldOut(card), null);
        else assertHeldOutWall(card, row, domain);
        assert.equal(e24Mean(card), recordedE24Average(data.runs, condition).toFixed(3), row.condition);
      }
    }
  }
  assert.equal(a.workers.length, 0);
  assert.equal(a.scripts.length, 0);
});

test("Case 5 seeks real checkpoints and opens on final maps when changing groups or returning", async () => {
  const a = lab("#case=e24");
  captureMaps(a);
  await a.settle();
  const data = recording("e24");
  const row = e24Example(data, "maze", "wfc_symmetry8", "ea");
  const card = () => e24Card(a, "ea");
  const fixedMean = e24Mean(card());
  a.get("replayPlay").emit("click");
  assert.equal(a.tick(), 500, "each recorded frame is visible for half a second");
  assert.equal(replayPosition(a), 1);
  assertCardMaps(card(), row.search[1].input, row.search[1].level, "maze");
  assert.equal(e24HeldOut(card()).hidden, true, "held-out maps wait for the final input");
  assert.equal(e24Mean(card()), fixedMean);
  moveReplay(a, 5);
  assert.equal(a.timers.size, 0);
  assertCardMaps(card(), row.search[5].input, row.search[5].level, "maze");

  pressEnabled(a, "e24Final");
  assert.equal(replayPosition(a), replayEnd(a), "Final maps moves the slider to its end");
  assertCardMaps(card(), row.search[9].input, row.search[9].level, "maze");
  assert.deepEqual(row.input, row.search[9].input, "the held-out maps come from the final input shown above them");
  assertHeldOutWall(card(), row, "maze");
  assert.match(a.get("replayStatus").textContent, /1,000\s*\/\s*1,000/);
  assert.equal(a.get("e24Final").disabled, false);
  assert.equal(a.get("replayStep").disabled, false);
  assert.equal(a.get("replayPlay").textContent, "Play");
  assert.equal(e24Mean(card()), fixedMean);
  a.get("replayPlay").emit("click");
  a.chooseE24("domain", "zelda");
  assert.equal(a.timers.size, 0);
  assert.equal(replayPosition(a), 9);
  assert.equal(a.e24Buttons["domain/zelda"].getAttribute("aria-pressed"), "true");
  assert.equal(a.e24Buttons["rep/wfc_symmetry8"].getAttribute("aria-pressed"), "true");
  a.chooseE24("rep", "direct");
  assert.equal(replayEnd(a), 9);
  assert.equal(replayPosition(a), 9);
  assert.equal(a.get("replayPlay").textContent, "Play");
  pressEnabled(a, "replayStep");
  assert.equal(replayPosition(a), 0);
  a.pick("zelda");
  await a.settle();
  assert.equal(a.get("replayCase").hidden, true);
  a.pick("e24");
  await a.settle();
  assert.equal(replayPosition(a), 9);
  assert.equal(a.e24Buttons["domain/zelda"].getAttribute("aria-pressed"), "true");
  assert.equal(a.e24Buttons["rep/direct"].getAttribute("aria-pressed"), "true");
  assert.equal(a.requests.filter(url => new URL(url, a.location).pathname.endsWith("/e24.json")).length, 1);
  a.get("replayPlay").emit("click");
  a.flush();
  assert.equal(replayPosition(a), 0);
  assert.equal(a.get("replayPlay").textContent, "Pause");
  assert.ok(a.workers.every(worker => worker.terminated), "only the Case 2 visit started a search");
});

test("Case 5 can step or jump to the final maps without pressing Play", async () => {
  const row = e24Example(recording("e24"), "maze", "wfc_symmetry8", "ea");
  const a = lab("#case=e24");
  captureMaps(a);
  await a.settle();
  assert.equal(replayPosition(a), 9);
  for (const [button, checkpoint] of [["e24Final", 9], ["replayStep", 0], ["replayStep", 1], ["e24Final", 9]]) {
    pressEnabled(a, button);
    assert.equal(replayPosition(a), checkpoint);
    assertCardMaps(e24Card(a, "ea"), row.search[checkpoint].input, row.search[checkpoint].level, "maze");
    assert.equal(e24HeldOut(e24Card(a, "ea")).hidden, checkpoint !== 9);
    assert.equal(a.workers.length, 0);
    assert.equal(a.timers.size, 0);
  }
});

async function e24Workers(a, seed, group) {
  const active = a.workers.filter(worker => !worker.terminated);
  for (const worker of active) worker.send({ type: "ready" });
  await a.settle();
  assert.deepEqual(active.map(({ request }) => JSON.parse(JSON.stringify(request))),
    ["ea", "random", "ga", "es"].map(algorithm => ({ case: "e24", seed, condition: `${group}/${algorithm}` })));
  return active;
}

function e24Result(data, { condition, seed }) {
  const witness = structuredClone(data.runs.find(row => row.seed === 0 && row.condition === condition));
  const last = witness.search.at(-1);
  last.level[0][0] = last.level[0][0] ? 0 : 1; // Distinguish returned maps from the bundled seed-0 example.
  return { ...witness, seed, level: last.level };
}

test("Case 5 selects all 30 report seeds and opens worker-built maps at Final check without playing", async () => {
  const a = lab("#case=e24");
  captureMaps(a);
  await a.settle();
  const select = a.get("e24Seed"), data = recording("e24");
  assert.equal(select.disabled, false);
  assert.equal(select.value, "0");
  assert.deepEqual(select.children.map(option => option.value), Array.from({ length: 30 }, (_, seed) => String(seed)));
  assert.equal(a.workers.length, 0);

  a.change("e24Seed", "1");
  assert.equal(select.value, "1");
  assert.deepEqual(e24Cards(a), [], "hide seed 0 cards while computing seed 1");
  const first = await e24Workers(a, 1, "maze/wfc_symmetry8");
  const rows = first.map(({ request }) => e24Result(data, request));
  for (let i = 0; i < first.length - 1; i++) first[i].send({ type: "result", run: rows[i] });
  await a.settle();
  assert.deepEqual(e24Cards(a), [], "keep the four algorithms synchronized");
  first.at(-1).send({ type: "result", run: rows.at(-1) });
  await a.settle();
  assert.equal(replayPosition(a), 9);
  assert.equal(a.timers.size, 0);
  assert.match(a.get("replayStatus").textContent, /seed 1\b.*1,000\s*\/\s*1,000/i);
  assert.equal(a.get("caseMode").textContent, "Live run · computed in your browser");
  assert.equal(e24Cards(a).length, 4);
  for (const [i, card] of e24Cards(a).entries()) {
    const row = rows[i], point = row.search.at(-1);
    assertCardMaps(card, point.input, point.level, "maze");
    assertHeldOutWall(card, row, "maze");
    const condition = data.conditions.find(c => c.id === row.condition);
    assert.equal(e24Mean(card), recordedE24Average(data.runs, condition).toFixed(3));
  }
  pressEnabled(a, "replayStep");
  assert.equal(replayPosition(a), 0);
  pressEnabled(a, "e24Final");
  assert.equal(replayPosition(a), 9);

  a.chooseE24("domain", "zelda");
  assert.equal(select.value, "1");
  const next = await e24Workers(a, 1, "zelda/wfc_symmetry8");
  for (const worker of next) worker.send({ type: "result", run: e24Result(data, worker.request) });
  await a.settle();
  assert.equal(replayPosition(a), 9);
  const postedBefore = a.workers.reduce((sum, worker) => sum + worker.posted.length, 0);
  a.change("e24Seed", "0");
  await a.settle();
  assert.equal(a.workers.reduce((sum, worker) => sum + worker.posted.length, 0), postedBefore, "seed 0 reuses the local recording");
  assert.match(a.get("caseMode").textContent, /^Recorded replay/);
  assert.equal(replayPosition(a), 9);
  const offline = e24Example(data, "zelda", "wfc_symmetry8", "ea").search.at(-1);
  assertCardMaps(e24Card(a, "ea"), offline.input, offline.level, "zelda");
  a.change("e24Seed", "1");
  await a.settle();
  assert.equal(a.workers.reduce((sum, worker) => sum + worker.posted.length, 0), postedBefore, "cached seed 1 does not run again");
  assert.match(a.get("replayStatus").textContent, /seed 1\b/i);
});

test("Case 5 cannot show a late result for an obsolete seed", async () => {
  const a = lab("#case=e24");
  await a.settle();
  const data = recording("e24");
  a.change("e24Seed", "1");
  const old = await e24Workers(a, 1, "maze/wfc_symmetry8");
  a.change("e24Seed", "29");
  const next = await e24Workers(a, 29, "maze/wfc_symmetry8");
  pressEnabled(a, "replayStep");
  for (const worker of old) worker.send({ type: "result", run: e24Result(data, worker.request) });
  await a.settle();
  assert.deepEqual(e24Cards(a), []);
  for (const worker of next) worker.send({ type: "result", run: e24Result(data, worker.request) });
  await a.settle();
  assert.equal(replayPosition(a), 0, "a queued Step opens the first checkpoint when the run completes");
  pressEnabled(a, "e24Final");
  assert.equal(replayPosition(a), 9);
  assert.equal(e24Cards(a).length, 4);
  assert.match(a.get("replayStatus").textContent, /seed 29\b/i);
  assert.equal(a.get("replayError").hidden, true);
});

test("Case 5 zoom pauses playback and shows the current WFC pair or only a direct map", async () => {
  const a = lab("#case=e24");
  captureMaps(a);
  await a.settle();
  const data = recording("e24");
  const card = () => e24Card(a, "ea");
  const zoom = a.get("zoom");
  const showMap = () => {
    const button = e24MapButton(card());
    assert.equal(button.tagName, "BUTTON");
    button.emit("click", { isTrusted: true });
    a.flush();
  };
  a.get("replayPlay").emit("click");
  a.tick();
  assert.equal(replayPosition(a), 1);
  showMap();
  assert.equal(a.timers.size, 0);
  assert.equal(a.get("replayPlay").textContent, "Play");
  assert.equal(zoom.open, true);
  assert.equal(a.get("zoomInputFigure").hidden, false);
  assert.equal(a.get("zoomArrow").hidden, false);
  const point = e24Example(data, "maze", "wfc_symmetry8", "ea").search[1];
  assert.equal(a.get("zoomInput").recordedTiles, JSON.stringify(point.input));
  assert.equal(a.get("zoomLevel").recordedTiles, JSON.stringify(point.level));
  zoom.close();
  a.chooseE24("rep", "direct");
  showMap();
  assert.equal(zoom.open, true);
  assert.equal(a.get("zoomInputFigure").hidden, true);
  assert.equal(a.get("zoomArrow").hidden, true);
  const direct = e24Example(data, "maze", "direct", "ea");
  assert.equal(a.get("zoomLevel").recordedTiles, JSON.stringify(direct.search.at(-1).level));
});

test("Case 5 final maps mark a held-out WFC contradiction and enlarge any held-out map", async () => {
  const a = lab("#case=e24");
  captureMaps(a);
  await a.settle();
  const data = recording("e24");
  a.chooseE24("domain", "zelda");
  a.chooseE24("rep", "wfc_symmetry1");
  const row = e24Example(data, "zelda", "wfc_symmetry1", "es");
  const failed = row.samples.findIndex(sample => sample.status === "contradiction");
  assert.ok(failed >= 0, "the real recording includes a held-out contradiction");
  pressEnabled(a, "e24Final");
  const card = e24Card(a, "es");
  assertHeldOutWall(card, row, "zelda");
  assert.equal(e24MapButton(card).disabled, false, "the search output stays available beside a failed held-out seed");
  const tiles = e24HeldOutTiles(card);
  assert.match(tiles[failed].title, new RegExp(`Seed ${row.samples[failed].seed} · WFC contradiction`));
  const generated = row.samples.findIndex(sample => sample.level);
  tiles[generated].emit("click", { isTrusted: true });
  a.flush();
  assert.equal(a.get("zoom").open, true);
  assert.match(a.get("zoomTitle").textContent, new RegExp(`held-out seed ${row.samples[generated].seed}`));
  assert.equal(a.get("zoomInput").recordedTiles, JSON.stringify(row.input));
  assert.equal(a.get("zoomLevel").recordedTiles, JSON.stringify(row.samples[generated].level));
  a.get("zoom").close();
  tiles[failed].emit("click", { isTrusted: true });
  a.flush();
  assert.equal(a.get("zoomLevel").recordedTiles, "null", "failed zoom clears the previous sample");
  assert.match(a.get("zoomScore").textContent, /contradiction/i);
});

test("an outdated Case 5 recording reports the load error instead of showing unrelated maps", async () => {
  const payload = recording("e24");
  payload.version = 1;
  const a = lab("#case=e24", { serve: () => ({ ok: true, json: async () => payload }) });
  await a.settle();
  assert.equal(a.get("replayError").hidden, false);
  assert.match(a.get("replayError").textContent, /format|version/i);
  assert.equal(e24Cards(a).length, 0);
  assert.equal(a.get("replayPlay").textContent, "Retry");
});

test("a failed static replay request can be retried without starting a worker", async () => {
  let first = true;
  const a = lab("#case=e24", { serve: url => {
    if (first) {
      first = false;
      return { ok: false, status: 503 };
    }
    return serveLabJSON(url);
  } });
  await a.settle();
  assert.equal(a.get("replayError").hidden, false);
  assert.match(a.get("replayError").textContent, /503/);
  assert.equal(a.get("replayPlay").disabled, false);
  a.get("replayPlay").emit("click");
  await a.settle();
  assert.equal(a.requests.length, 2);
  assert.equal(a.get("replayError").hidden, true);
  assert.match(a.get("caseMode").textContent, /^Recorded replay/);
  assert.match(a.get("replayStatus").textContent, /^Search seed 0 · /);
  assert.equal(a.workers.length, 0);
});

test("the lab loads reference data lazily and retries a failed request", async () => {
  const a = lab("#case=e24");
  assert.equal(a.scripts.length, 0);
  const first = a.run("loadReference()");
  assert.equal(a.run("loadReference()"), first);
  a.scripts[0].onerror();
  assert.equal(await first, null);
  assert.equal(a.scripts[0].removed, true);

  const second = a.run("loadReference()");
  assert.equal(a.scripts.length, 2);
  a.run(`const self = window; ${reference}`);
  a.scripts[1].onload();
  assert.equal(await second, a.run("REF"));
  assert.equal(a.run("loadReference()"), second);
});

test("Best so far keeps scores and held-out summaries without a Details disclosure", async () => {
  const a = await launchPopulationRun();
  const cards = a.get("bests");
  for (let g = 0; g < 100; g++) {
    for (const worker of a.workers) {
      const base = worker.request.method === "ea" ? 0.6 : 0.4;
      worker.send({ type: "generation", generation: populationFrame(g, { base, bestIndex: 0, tile: 1 }) });
    }
  }
  a.flush();
  a.get("end").emit("click");
  a.flush();
  for (const worker of a.workers) {
    const mean = worker.request.method === "ea" ? 0.65 : 0.45;
    worker.send({ type: "result", run: { final: {
      mean, scores: Array(30).fill(mean), qualifications: { connected: 19, path_32: 2 },
      levels: heldOut(30, k => ({ connected: k < 19, path: k < 2 ? 32 : 10 })),
    } } });
  }
  await a.settle();
  const score = card => card.children[1].children.find(child => child.className === "score").textContent;
  assert.deepEqual(cards.children.map(score), ["0.690", "0.490"]);
  assert.match(cards.children[0].textContent, /Held-out 0\.650/);
  assert.match(cards.children[1].textContent, /Held-out 0\.450/);
  for (const card of cards.children) assert.match(card.textContent, /19\/30 connected.*2\/30 path ≥32/);
  const descendants = node => node.children.flatMap(child => [child, ...descendants(child)]);
  assert.ok(!descendants(cards).some(node => node.tagName === "DETAILS" || node.tagName === "SUMMARY"));
});

test("clicking a best card enlarges its input and output and follows the shown generation", async () => {
  const a = await launchPopulationRun();
  const zoom = a.get("zoom");
  zoom.showModal = () => { zoom.open = true; };
  const send = (g, eaBase) => {
    for (const worker of a.workers) {
      const base = worker.request.method === "ea" ? eaBase : 0.4;
      worker.send({ type: "generation", generation: populationFrame(g, { base, bestIndex: 0, tile: 1 }) });
    }
    a.flush();
  };
  send(0, 0.6);
  const pipe = a.get("bests").children[0].children[1];
  assert.equal(pipe.tagName, "BUTTON");
  pipe.emit("click");
  assert.equal(zoom.open, true);
  assert.equal(a.get("zoomTitle").textContent, "Evolutionary · best after generation 1");
  assert.equal(a.get("zoomOutputLabel").textContent, "8×8 output");
  assert.equal(a.get("zoomScore").textContent, "Search score 0.690");
  send(1, 0.7);
  a.change("scrub", "1", "input");
  assert.equal(a.get("zoomTitle").textContent, "Evolutionary · best after generation 2");
  assert.equal(a.get("zoomScore").textContent, "Search score 0.790");
});

test("the lab chart scales scores without a presentation script", () => {
  const a = lab();
  const range = values => JSON.parse(a.run(`JSON.stringify(scoreRange(${JSON.stringify(values)}))`));
  const wide = range([-0.16, 0.98]);
  assert.deepEqual([wide.lo, wide.hi], [-0.2, 1]);
  assert.deepEqual(wide.ticks.map(tick => Math.round(10 * tick)), [-2, 0, 2, 4, 6, 8, 10]);
  const narrow = range([0.66, 0.69]);
  assert.deepEqual([narrow.lo, narrow.hi], [0.5, 0.8]);
  assert.deepEqual(narrow.ticks.map(tick => Math.round(10 * tick)), [5, 6, 7, 8]);
});

test("the live charts automatically draw matching reference curves without extra run series", () => {
  const a = lab();
  Object.assign(a.get("chart"), { clientWidth: 640, clientHeight: 150 });
  a.run(`const self = window; ${reference}`);
  const [maze, zelda, cancelled] = JSON.parse(a.run(`JSON.stringify((() => {
    REF = window.EWFC_REFERENCE;
    hiddenSeries.clear();
    const draw = (domain, total = 100) => {
      const run = { params: { domain, seed: 25, generations: 100 }, symmetry: 8, input_periodic: true,
        generations: [{ record: { best_so_far: 0.75, best: 0.95, mean: 0.5 } }] };
      state.runs = { ea: run };
      state.total = total;
      state.reference = referenceFor(run);
      const series = [];
      chartLine = (_ctx, values, _sx, _sy, color) => series.push([values.length, color]);
      renderChart();
      return { series, legend: $("chartLegend").innerHTML };
    };
    return [draw("maze"), draw("zelda"), draw("maze", 27)];
  })())`));
  const palette = JSON.parse(a.run("JSON.stringify(palette)"));
  for (const chart of [maze, zelda]) {
    assert.deepEqual(chart.series, [[100, palette.ea], [100, palette.ea], [1, palette["run-ea"]]]);
    assert.match(chart.legend, /seed 25 · best so far<\/span><button[^>]*data-series="run:ea"[^>]*>.*<\/span>EA<\/button>/);
    assert.match(chart.legend, /30 runs median · 25–75%<\/span><button[^>]*data-series="band:ea"[^>]*>.*<\/span>EA<\/button>/);
  }
  assert.match(maze.legend, /Paper · Fig\. 2/);
  assert.match(zelda.legend, /Paper · Fig\. 3/);
  // A cancelled run keeps the reference layers, cut to the generations it reached.
  assert.deepEqual(cancelled.series, [[27, palette.ea], [27, palette.ea], [1, palette["run-ea"]]]);
  assert.match(cancelled.legend, /30 runs median · 25–75%.*Paper · Fig\. 2/);
});

test("reference layers start hidden and legend buttons toggle single chart series", () => {
  const a = lab();
  Object.assign(a.get("chart"), { clientWidth: 640, clientHeight: 150 });
  a.run(`const self = window; ${reference}`);
  const steps = JSON.parse(a.run(`JSON.stringify((() => {
    REF = window.EWFC_REFERENCE;
    const run = method => ({ params: { domain: "maze", seed: 25, generations: 100 }, symmetry: 8, input_periodic: true,
      generations: [{ record: { best_so_far: 0.75, best: 0.95, mean: 0.5 } }] });
    state.runs = { ea: run("ea"), random: run("random") };
    state.total = 100;
    state.reference = referenceFor(state.runs.ea);
    let series;
    chartLine = (_ctx, values) => series.push(values.length);
    const draw = key => {
      series = [];
      if (key) toggleSeries(key);
      else renderChart();
      return { series, legend: $("chartLegend").innerHTML };
    };
    return [draw(), draw("band:ea"), draw("run:random"), draw("band:ea")];
  })())`));
  assert.deepEqual(steps.map(step => step.series), [[1, 1], [100, 1, 1], [100, 1], [1]]);
  for (const key of ["band:ea", "band:random", "paper:ea", "paper:random"])
    assert.match(steps[0].legend, new RegExp(`data-series="${key}" aria-pressed="false"`));
  assert.match(steps[0].legend, /data-series="run:random" aria-pressed="true"/);
  assert.match(steps[1].legend, /data-series="band:ea" aria-pressed="true"/);
  assert.match(steps[3].legend, /data-series="band:ea" aria-pressed="false"/);
  assert.match(steps[3].legend, /data-series="run:random" aria-pressed="false"/);
});

test("the chart labels the first and last generations at their zero-based data positions", () => {
  const a = lab();
  const result = JSON.parse(a.run(`JSON.stringify((() => {
    const axes = chartFrame(640, 170, 100, { lo: 0, hi: 1, ticks: [] });
    const labels = [], ctx = { fillText: (value, x) => labels.push([String(value), x]) };
    drawChartBackground(ctx, 640, 170, 100, axes, null, null);
    return { labels, firstX: axes.sx(0), lastX: axes.sx(99) };
  })())`));
  const ticks = result.labels.filter(([text]) => /^\d+$/.test(text));
  assert.deepEqual(ticks[0], ["1", result.firstX]);
  assert.deepEqual(ticks.at(-1), ["100", result.lastX]);
});

// ---------- Cases 3 and 4 ----------
const reportCases = [
  { id: "e39", seed: 4000, workers: 3 },
  { id: "e38", seed: 4100, workers: 2 },
];

test("Cases 1 to 4 can use Step while the automatic final check is running", async () => {
  for (const { id, seed, workers } of [{ id: "maze", seed: 25, workers: 2 }, { id: "zelda", seed: 7, workers: 2 }, ...reportCases]) {
    const a = lab(`#case=${id}`);
    a.flush();
    assert.equal(a.workers.length, workers);
    assert.equal(a.run("state.pending?.final"), true);
    pressEnabled(a, "step");
    assert.equal(a.workers.length, workers);
    assert.equal(a.timers.size, 0);
    for (const worker of a.workers) worker.send({ type: "ready" });
    await a.settle();
    for (const worker of a.workers) {
      assert.equal(worker.request.seed, seed);
      for (let generation = 0; generation < 3; generation++) {
        worker.send({ type: "generation", generation: { generation } });
      }
    }
    a.flush();
    assert.ok(a.run("available()") > 1);
    assert.equal(a.run("state.gen"), 0);
    assert.equal(a.run("state.pending"), null);
    assert.equal(a.get("play").textContent, "Play");
    assert.equal(a.timers.size, 0);
    pressEnabled(a, "step");
    assert.equal(a.run("state.gen"), 1);
    assert.ok(a.workers.every(worker => worker.posted.length === 1));
  }
});

test("Cases 3 and 4 default to the final check after every held-out result arrives", async () => {
  for (const { id, seed, workers } of reportCases) {
    const a = lab(`#case=${id}`);
    a.flush();
    assert.equal(a.workers.length, workers);
    assert.equal(a.run("state.pending?.final"), true);
    assert.equal(a.timers.size, 0);
    for (const worker of a.workers) worker.send({ type: "ready" });
    await a.settle();
    for (const worker of a.workers) {
      for (let generation = 0; generation < worker.request.generations; generation++) {
        worker.send({ type: "generation", generation: { generation } });
      }
    }
    a.flush();
    const result = { type: "result", run: { evaluations: 1000, final: { scores: Array(100).fill(1) } } };
    for (const worker of a.workers.slice(0, -1)) worker.send(result);
    await a.settle();
    assert.equal(a.run("state.gen"), 0);
    assert.equal(a.run("complete()"), false);
    a.workers.at(-1).send(result);
    await a.settle();
    assert.equal(a.run("complete()"), true);
    assert.equal(a.run("state.gen"), 99);
    assert.equal(a.timers.size, 0);
    assert.match(a.location.hash, /&gen=99$/);
    pressEnabled(a, "step");
    assert.equal(a.run("state.gen"), 0);
    pressEnabled(a, "end");
    assert.equal(a.run("state.gen"), 99);
    assert.ok(a.workers.every(worker => worker.posted.length === 1));

    // Selecting a report seed reruns the final check without another click.
    a.change("reportSeed", String(seed + 1));
    await a.settle();
    assert.ok(a.workers.filter(worker => !worker.terminated).every(worker => worker.request.seed === seed + 1));
    assert.equal(a.run("available()"), 0);
    assert.equal(a.run("state.pending?.final"), true);
    assert.equal(a.timers.size, 0);
  }
});

const matrixTotals = a => descend(a.get("seedMatrix")).filter(node => node.classList.contains("total"))
  .map(node => node.textContent);
const wallCards = a => a.get("checkWalls").children;
const chooseMeasure = (a, key) => {
  a.get("measures").children.find(node => node.dataset.measure === key).emit("click");
  a.flush();
};

async function launchCase(hash) {
  const a = lab(hash, { render: true });
  a.flush();
  for (const worker of a.workers) worker.send({ type: "ready" });
  await a.settle();
  return a;
}

test("Cases 3 and 4 offer only their 30 recorded search seeds and use the matching held-out seeds", async () => {
  const a = lab("#case=e39");
  a.flush();
  assert.equal(a.get("liveCase").hidden, false);
  assert.equal(a.get("replayCase").hidden, true);
  assert.equal(a.get("reportPanel").hidden, false);
  const select = a.get("reportSeed");
  const reportSeeds = first => Array.from({ length: 30 }, (_, k) => String(first + k));
  const expectSeeds = (first, selected) => {
    assert.equal(a.get("seed").hidden, true);
    assert.equal(select.hidden, false);
    assert.equal(select.disabled, false, "can change seeds while a search runs");
    assert.equal(select.value, String(selected));
    assert.deepEqual(select.children.map(option => option.value), reportSeeds(first));
  };
  expectSeeds(4000, 4000);
  assert.throws(() => a.parse("case=e39&seed=3999"), /seed/i);
  assert.throws(() => a.parse("domain=e39&seed=4000"), /not available/);
  for (const worker of a.workers) worker.send({ type: "ready" });
  await a.settle();
  const common = { domain: "maze", seed: 4000, symmetry: 8, input_periodic: true, holdout_start: 5000, holdout: 100 };
  const requests = workers => workers.map(worker => JSON.parse(JSON.stringify(worker.request)));
  assert.deepEqual(requests(a.workers), [
    { ...common, method: "ea", generations: 100 },
    { ...common, method: "ea", evaluation: "repeat", repeats: 5, generations: 20 },
    { ...common, method: "ea", evaluation: "racing", generations: 50 },
  ]);
  assert.equal(a.scripts.length, 0, "Case 3 has no reference curves");

  a.navigate("#case=e38&seed=4105");
  expectSeeds(4100, 4105);
  const fresh = a.workers.slice(3);
  for (const worker of fresh) worker.send({ type: "ready" });
  await a.settle();
  const zelda = { domain: "zelda", seed: 4105, symmetry: 8, input_periodic: true, holdout_start: 5600, holdout: 100 };
  assert.deepEqual(requests(fresh), [
    { ...zelda, method: "ea", pipeline: "placement", generations: 100 },
    { ...zelda, method: "random", pipeline: "placement", generations: 100 },
  ]);
});

test("Case 3 shows each completed search generation only at its WFC budget checkpoint", async () => {
  const a = await launchCase("#case=e39");
  Object.assign(a.get("chart"), { clientWidth: 640, clientHeight: 170 });
  pressEnabled(a, "step");
  const [single, fixed5, racing] = a.workers;
  const send = (worker, g, base = 0.5) => {
    const generation = populationFrame(g, { base: base + g / 1000, bestIndex: 0, tile: 1 });
    generation.record.best_so_far = generation.best_so_far.fitness;
    worker.send({ type: "generation", generation });
  };
  const notes = () => populationGroups(a).map(group => group.children[0].children[1].textContent.split(" · ")[0]);
  const pipes = () => a.get("bests").children.map(card => card.children[1]);
  const plottedCounts = () => JSON.parse(a.run(`JSON.stringify((() => {
    const counts = [], draw = chartLine;
    chartLine = (_ctx, scores) => counts.push(scores.length);
    try { renderChart(); } finally { chartLine = draw; }
    return counts;
  })())`));

  // Only Single has completed anything at 10 calls, independently of what the other workers have sent.
  send(single, 0);
  a.flush();
  assert.equal(a.run("available()"), 1);
  assert.equal(a.get("genLabel").textContent, "10 / 1,000 WFC calls");
  assert.equal(a.get("popTitle").textContent, "Populations after 10 WFC calls");
  const initialNotes = ["generation 1 / 100", "First generation at 50 WFC calls", "First generation at 20 WFC calls"];
  assert.deepEqual(notes(), initialNotes);
  assert.deepEqual(populationGroups(a).map(group => group.children[1].hidden), [false, true, true]);
  assert.deepEqual(pipes().map(pipe => [pipe.disabled, pipe.hidden]), [[false, false], [true, true], [true, true]]);
  assert.deepEqual(plottedCounts(), [1, 0, 0]);
  pipes()[2].emit("click");
  assert.equal(a.get("zoom").open, false);

  for (let g = 1; g < 10; g++) send(single, g);
  a.flush();
  assert.equal(a.run("available()"), 1, "the 20-call frame waits for Racing's first result");
  send(fixed5, 0);
  send(racing, 0);
  send(racing, 1);
  a.flush();
  assert.equal(a.run("available()"), 5, "the 50-call frame does not yet need Racing's third result");
  send(racing, 2);
  a.flush();
  assert.deepEqual(notes(), initialNotes);
  assert.deepEqual(plottedCounts(), [1, 0, 0]);

  a.change("scrub", "3", "input");
  assert.equal(a.get("genLabel").textContent, "40 / 1,000 WFC calls");
  assert.deepEqual(notes(), ["generation 4 / 100", "First generation at 50 WFC calls", "generation 2 / 50"]);
  assert.deepEqual(plottedCounts(), [4, 0, 2]);
  a.change("scrub", "4", "input");
  assert.equal(a.get("genLabel").textContent, "50 / 1,000 WFC calls");
  assert.deepEqual(notes(), ["generation 5 / 100", "generation 1 / 20", "generation 2 / 50"]);
  assert.deepEqual(plottedCounts(), [5, 1, 2]);
  const racingScore = () => pipes()[2].children.find(node => node.className === "score").textContent;
  assert.equal(racingScore(), "0.591");
  pipes()[2].emit("click");
  assert.equal(a.get("zoomTitle").textContent, "Racing · incumbent after 50 WFC calls");
  assert.equal(a.get("zoomScore").textContent, "Incumbent estimate 0.591");

  a.change("scrub", "5", "input");
  assert.equal(a.get("genLabel").textContent, "60 / 1,000 WFC calls");
  assert.deepEqual(notes(), ["generation 6 / 100", "generation 1 / 20", "generation 3 / 50"]);
  assert.deepEqual(plottedCounts(), [6, 1, 3]);
  assert.equal(racingScore(), "0.592");
  assert.equal(a.get("zoomScore").textContent, "Incumbent estimate 0.592");
  assert.match(a.get("chartLegend").innerHTML, /data-series="run:racing"[^>]+title="Incumbent estimate [^"]+".*Racing · Incumbent estimate/);
  a.change("scrub", "0", "input");
  assert.equal(a.get("zoom").open, false, "rewinding before the first result must not leave a future result enlarged");
  assert.deepEqual(notes(), initialNotes);

  for (let g = 10; g < 100; g++) send(single, g);
  for (let g = 1; g < 20; g++) send(fixed5, g);
  for (let g = 3; g < 50; g++) send(racing, g);
  for (const worker of a.workers) worker.send({ type: "result", run: { final: { mean: 0.5, levels: heldOut(100, () => ({}), 5000) } } });
  await a.settle();
  pressEnabled(a, "end");
  assert.equal(a.get("genLabel").textContent, "1,000 / 1,000 WFC calls");
  assert.deepEqual(notes(), ["generation 100 / 100", "generation 20 / 20", "generation 50 / 50"]);
  assert.deepEqual(plottedCounts(), [100, 20, 50]);
  assert.equal(wallCards(a).length, 3);
  assert.equal(a.get("speedLabel").textContent, "0.2 s / 10 WFC calls");
  assert.equal(a.get("chartTitle").textContent, "Search score over WFC calls");
});

test("the final check reveals each held-out level, and the table checks this seed against the 30 recorded ones", async () => {
  const data = recording("e39");
  const a = await launchCase("#case=e39");
  const names = ["single", "fixed5", "racing"];
  for (const worker of a.workers) {
    for (let g = 0; g < worker.request.generations; g++) {
      worker.send({ type: "generation", generation: populationFrame(g, { base: 0.5, bestIndex: 0, tile: 1 }) });
    }
  }
  a.flush();
  assert.equal(wallCards(a).length, 0);
  assert.match(a.get("checkNote").textContent, /WFC seeds 5000–5099/);
  const level = Array.from({ length: 8 }, () => Array(8).fill(1));
  a.workers.forEach((worker, k) => {
    const row = data.runs.find(run => run.condition === names[k] && run.seed === 4000);
    const connected = row.connected - (k === 2 ? 1 : 0); // racing differs from its record by one level
    const levels = heldOut(100, i => ({ level, connected: i < connected, path: i < row.path16 ? 16 : 8 }), 5000);
    worker.send({ type: "result", run: { final: { mean: 0.5, scores: levels.map(l => l.score), levels } } });
  });
  await a.settle();
  const rows = names.map(name => data.runs.find(run => run.condition === name && run.seed === 4000));
  assert.deepEqual(wallCards(a).map(card => card.children.at(-1).textContent),
    rows.map((row, k) => `${row.connected - (k === 2 ? 1 : 0)} / 100 connected`));
  const tiles = wallCards(a)[0].children[2].children;
  assert.equal(tiles.length, 100);
  assert.equal(tiles.filter(tile => tile.classList.contains("pass")).length, rows[0].connected);
  assert.equal(tiles.filter(tile => tile.classList.contains("dim")).length, 100 - rows[0].connected);

  const current = descend(a.get("seedMatrix")).filter(node => node.tagName === "TD" && node.classList.contains("current"));
  assert.deepEqual(current.map(node => ["match", "differs"].find(name => node.classList.contains(name))), ["match", "match", "differs"]);
  assert.deepEqual(matrixTotals(a), ["56.7% · 1,700 / 3,000", "76.8% · 2,304 / 3,000", "84.8% · 2,544 / 3,000"]);
  chooseMeasure(a, "path16");
  assert.deepEqual(matrixTotals(a).map(text => text.split(" · ")[0]), ["22.9%", "23.9%", "22.2%"]);
  assert.match(wallCards(a)[0].children.at(-1).textContent, /^\d+ \/ 100 path ≥16$/);

  a.get("zoom").showModal = () => { a.get("zoom").open = true; };
  tiles[3].emit("click");
  assert.equal(a.get("zoom").open, true);
  assert.equal(a.get("zoomTitle").textContent, "Single · held-out seed 5003");
  assert.match(a.get("zoomScore").textContent, /Seed 5003 · score 1\.000 · connected · longest path 16/);

  const header = descend(a.get("seedMatrix")).find(node => node.dataset.seed === 4005);
  header.emit("click");
  a.flush();
  assert.equal(new URLSearchParams(a.location.hash.slice(1)).get("seed"), "4005");
  assert.equal(a.get("reportSeed").value, "4005");
  assert.equal(wallCards(a).length, 0);
  assert.equal(a.run("measure"), "path16", "opening another seed keeps the chosen table row");
});

test("the Table 2 matrix adds up the loaded rows, including No search, and loads at the page's version", async () => {
  const payload = recording("e38");
  for (const row of payload.runs.filter(run => run.condition === "uniform")) row.solvable = 42;
  const a = lab("#case=e38", { serve: () => ({ ok: true, json: async () => payload }) });
  await a.settle();
  const names = descend(a.get("seedMatrix")).filter(node => node.tagName === "TH" && node.innerHTML)
    .map(node => node.innerHTML.replace(/<[^>]+>/g, ""));
  assert.deepEqual(names, ["No search", "Evolutionary search", "Random search not in Table 2"]);
  assert.deepEqual(matrixTotals(a), ["42% · 1,260 / 3,000", "100% · 3,000 / 3,000", "99.9% · 2,998 / 3,000"]);
  chooseMeasure(a, "score");
  assert.deepEqual(matrixTotals(a).slice(0, 2), ["0.768", "0.904"]);
  chooseMeasure(a, "variety");
  assert.deepEqual(matrixTotals(a).slice(0, 2), ["0.306", "0.450"]);
  assert.match(a.get("tableSum").textContent, /report's machine/);
  const version = new URL(liveLabScript, a.location).searchParams.get("v");
  assert.deepEqual(a.requests.map(url => new URL(url, a.location).searchParams.get("v")), [version]);
  a.pick("e39");
  a.pick("e38");
  await a.settle();
  assert.equal(a.requests.length, 2, "each table loads once");
});

test("wall variety ignores rotation and counts cells where exactly one of two levels has a wall", () => {
  const a = lab();
  const variety = levels => a.run(`wallVariety(${JSON.stringify(levels)})`);
  const walls = [[0, 0, 1], [1, 1, 1], [1, 1, 1]], turned = [[1, 1, 0], [1, 1, 0], [1, 1, 1]];
  assert.equal(variety([walls, turned]), 0);
  assert.equal(variety([[[0, 0], [0, 0]], [[1, 1], [1, 1]]]), 1);
  assert.equal(variety([walls]), null);
});
