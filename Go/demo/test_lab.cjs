const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const { createContext, runInContext } = require("node:vm");

const source = readFileSync(join(__dirname, "web", "live-lab.js"), "utf8");
const reference = readFileSync(join(__dirname, "web", "reference.js"), "utf8");
const html = readFileSync(join(__dirname, "web", "index.html"), "utf8");
const presetOptions = Array.from(html.match(/<select\b[^>]*\bid="labPresets"[^>]*>([\s\S]*?)<\/select>/)[1]
  .matchAll(/<option\b([^>]*)>([^<]*)<\/option>/g), ([, attributes, text]) => ({
    value: attributes.match(/\bvalue="([^"]*)"/)[1],
    disabled: /\bdisabled\b/.test(attributes), hidden: /\bhidden\b/.test(attributes),
    selected: /\bselected\b/.test(attributes), text: text.trim(),
  }));

function lab(hash = "", { render = false } = {}) {
  const nodes = new Map(), frames = [], workers = [], scripts = [];
  const timers = new Map();
  const location = new URL("https://example.test/ewfc/" + hash);
  class Events {
    listeners = new Map();
    addEventListener(name, fn) { this.listeners.set(name, fn); }
    emit(name, data = {}) { this.listeners.get(name)?.({ target: this, ...data }); }
  }
  class Node extends Events {
    value = "";
    options = [];
    style = {};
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
    };
    get children() { return this.options.filter(child => child instanceof Node); }
    replaceChildren(...items) { this.options = items; }
    append(...items) { this.options.push(...items); }
    setAttribute() {}
    focus() {}
    remove() { this.removed = true; }
    getContext() { return new Proxy({}, { get: () => () => {} }); }
  }
  const get = id => {
    if (!nodes.has(id)) nodes.set(id, new Node());
    return nodes.get(id);
  };
  for (const [id, value] of Object.entries({
    domain: "maze", setting: "8/wrap", seed: "0", evaluation: "single",
    method: "both", generations: "100", pipeline: "standard", speed: "4",
  })) get(id).value = value;
  get("labPresets").value = presetOptions.find(option => option.selected)?.value ?? presetOptions[0].value;
  get("labPresets").options = presetOptions.map(option => ({ ...option }));
  get("runError").hidden = true;
  const document = new Events(), window = new Events();
  Object.assign(document, { getElementById: get, createElement: () => new Node(),
    head: { append: script => scripts.push(script) } });
  Object.assign(window, { matchMedia: () => ({ matches: true, addEventListener() {} }) });
  class Worker {
    constructor() { workers.push(this); }
    postMessage(params) { this.request = params; }
    terminate() { this.terminated = true; }
    send(data) { this.onmessage({ data }); }
  }
  class Option {
    constructor(text, value) { this.text = text; this.value = String(value); }
  }
  const replace = (_data, _unused, url) => { location.href = new URL(url, location); };
  const context = createContext({
    document, window, location, Worker, Option, URL, URLSearchParams, performance,
    getComputedStyle: () => ({ getPropertyValue: () => "" }),
    history: { replaceState: replace },
    requestAnimationFrame: fn => frames.push(fn),
    setTimeout: render ? (fn, delay) => {
      const id = Symbol();
      timers.set(id, { fn, delay });
      return id;
    } : setTimeout,
    clearTimeout: render ? id => timers.delete(id) : clearTimeout,
  });
  const run = code => runInContext(code, context);
  run(source);
  // Use actual DOM/card updates when given complete generation records.
  // The other tests use minimal records to exercise only routing, workers and playback state.
  if (render) run("renderChart = () => {};");
  else run(`buildViews = () => { state.views = { bests: {} }; };
    renderTileLegend = renderDomainNote = renderChart = () => {};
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
  const parse = hash => JSON.parse(run(`JSON.stringify(parseLabLink(new URLSearchParams(${JSON.stringify(hash)})))`));
  return { get, run, flush, tick, settle, navigate, change, location, parse, workers, scripts };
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
    comparison: { original: winner.level, processed: winner.level, status: "standard", changed: [],
      before_qualified: tile === 1, after_qualified: tile === 1 },
  };
}

async function launchPopulationRun(method) {
  const a = lab(`#domain=maze&method=${method}&gens=3`, { render: true });
  a.flush();
  assert.equal(a.get("population").children.filter(node => node.classList.contains("population-group")).length, 0);
  a.get("run").emit("click", { isTrusted: true });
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
  const a = await launchPopulationRun("both");
  const ea = a.workers.find(worker => worker.request.method === "ea");
  const random = a.workers.find(worker => worker.request.method === "random");
  ea.send({ type: "generation", generation: populationFrame(0, { base: 0.2, bestIndex: 2, tile: 0 }) });
  a.flush();
  assert.equal(populationGroups(a).length, 0, "wait for both methods to have a generation");
  random.send({ type: "generation", generation: populationFrame(0, { base: 0.4, bestIndex: 5, tile: 1 }) });
  a.flush();

  const groups = populationGroups(a);
  assert.equal(groups.length, 2);
  assert.equal(groups[0].classList.contains("ea"), true);
  assert.equal(groups[1].classList.contains("random"), true);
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
  a.get("play").emit("click");
  assert.equal(a.tick(), 20);
  assert.equal(a.get("genLabel").textContent, "Generation 1 / 2");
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

for (const method of ["ea", "random"]) {
  test(`${method === "ea" ? "an EA" : "a random-search"}-only run renders just its own population`, async () => {
    const a = await launchPopulationRun(method);
    assert.equal(a.workers.length, 1);
    a.workers[0].send({ type: "generation", generation: populationFrame(0, { base: 0.2, bestIndex: 2, tile: 0 }) });
    a.flush();
    const groups = populationGroups(a);
    assert.equal(groups.length, 1);
    assert.equal(groups[0].classList.contains(method), true);
    assert.equal(individualCards(groups[0]).length, 10);
  });
}

test("the preset menu offers only the four experiment presets", () => {
  assert.deepEqual(presetOptions.filter(option => !option.disabled && !option.hidden).map(option => option.text),
    ["Maze comparison", "Zelda comparison", "Maze racing", "Zelda placement"]);
  assert.deepEqual(presetOptions.map(option => option.value), ["", "maze", "zelda", "racing", "zelda-placement"]);
  assert.ok(presetOptions[0].disabled && presetOptions[0].hidden);
  assert.deepEqual(presetOptions.filter(option => option.selected).map(option => option.value), ["maze"]);
});

test("run settings have no summary block and the error alert starts hidden", () => {
  assert.doesNotMatch(html, /\bid="(?:runBudget|activeRun|status)"|\brun-notes\b/);
  assert.match(html, /<p\b(?=[^>]*\bid="runError")(?=[^>]*\brole="alert")(?=[^>]*\bhidden\b)[^>]*>/);
  const a = lab();
  a.flush();
  assert.equal(a.get("runError").hidden, true);

  a.change("seed", "-1", "input");
  a.get("run").emit("click", { isTrusted: true });
  a.flush();
  assert.equal(a.workers.length, 0);
  assert.equal(a.get("runError").hidden, false);
  assert.match(a.get("runError").textContent, /Seed must be a whole number/);

  a.change("seed", "25", "input");
  assert.equal(a.get("runError").hidden, true);
});

test("the lab starts with Maze comparison and stays idle until Run", () => {
  const a = lab();
  a.flush();
  assert.equal(a.get("run").disabled, false);
  assert.equal(a.get("labPresets").value, "maze");
  assert.equal(a.get("domain").value, "maze");
  assert.equal(a.get("method").value, "both");
  assert.equal(Number(a.get("seed").value), 25);
  assert.equal(Number(a.get("generations").value), 100);
  assert.equal(a.workers.length, 0);
  a.change("seed", "77", "input");
  for (const hash of ["#view=lab", "#view=overview", "#results", "#view=evidence&experiment=e39", "#tour=1", "#tour=10", ""]) {
    a.navigate(hash);
    assert.equal(a.get("run").disabled, false);
    assert.equal(a.get("seed").value, "77");
  }
  a.navigate("#preset=zelda");
  assert.equal(a.get("domain").value, "zelda");
  assert.equal(a.get("labPresets").value, "zelda");
  const oldQuickLaunch = "#view=lab&preset=racing&run=1";
  a.navigate(oldQuickLaunch);
  assert.equal(a.location.hash, oldQuickLaunch);
  assert.equal(a.get("evaluation").value, "racing");
  assert.equal(a.get("generations").value, 50);
  assert.equal(a.get("labPresets").value, "racing");
  assert.equal(a.workers.length, 0);
  a.navigate("#domain=zelda&method=both&setting=1/wrap&seed=2&gens=100&gen=99");
  assert.equal(a.run("draftTarget"), 99);
  assert.equal(a.get("domain").value, "zelda");
  assert.equal(Number(a.get("seed").value), 2);
  assert.equal(a.get("labPresets").value, "");
  assert.deepEqual(a.get("labPresets").options, presetOptions, "opening a link does not add a menu option");
  a.change("labPresets", "maze");
  assert.equal(a.workers.length, 0);
  assert.equal(a.get("run").disabled, false);
});

test("legacy link parameters round-trip, and a malformed seed, lock or generation is never run", () => {
  const a = lab();
  const legacy = "domain=zelda&method=ea&setting=8/open&seed=9007199254740991&gens=12&pipeline=placement&locks=15:7,0:1&gen=4";
  const parsed = a.parse(legacy);
  assert.deepEqual(parsed.params.locks, [{ row: 0, col: 0, tile: 1 }, { row: 3, col: 3, tile: 7 }]);
  const canonical = a.run(`runHash(${JSON.stringify(parsed.params)}, ${parsed.gen})`);
  assert.deepEqual(a.parse(canonical.slice(1)), parsed);
  for (const invalid of ["seed=9007199254740992", "seed=1.1", "seed=-1", "locks=1.5:1", "locks=1:8", "locks=1:1,1:0",
    "locks=16:1", "gen=100", "gen=1.1", "evals=racing&gens=100", "pipeline=placement"]) {
    a.navigate(`#domain=maze&${invalid}&run=1`);
    assert.equal(a.get("runError").hidden, false);
    assert.match(a.get("runError").textContent, /Could not open the lab link/);
  }
  a.navigate("#domain=maze&seed=7");
  assert.equal(a.get("runError").hidden, true);
  assert.equal(a.workers.length, 0);
});

test("manual settings and locks survive evaluation mode changes", () => {
  const a = lab("#view=lab");
  a.change("domain", "zelda");
  a.change("method", "random");
  a.change("generations", "23", "input");
  a.change("seed", "55", "input");
  a.change("pipeline", "repair");
  a.run("drafts.zelda.set(3, 2)");
  a.change("evaluation", "racing");
  assert.equal(a.get("method").value, "ea");
  assert.equal(a.get("pipeline").value, "standard");
  assert.equal(a.run("draftParams().locks.length"), 0);
  a.change("evaluation", "single");
  assert.equal(a.get("method").value, "random");
  assert.equal(a.get("pipeline").value, "repair");
  assert.equal(a.get("generations").value, "23");
  assert.equal(a.get("labPresets").value, "");
  assert.equal(a.get("domain").value, "zelda");
  assert.equal(a.get("seed").value, "55");
  assert.equal(a.run("draftParams().locks[0].tile"), 2);
  assert.equal(a.workers.length, 0);
});

test("editing a preset keeps the draft but clears the preset selection", () => {
  const a = lab();
  a.change("labPresets", "zelda-placement");
  assert.equal(a.get("labPresets").value, "zelda-placement");
  assert.equal(a.get("domain").value, "zelda");
  assert.equal(a.get("pipeline").value, "placement");
  a.change("seed", "55", "input");
  assert.equal(a.get("labPresets").value, "");
  assert.equal(a.get("domain").value, "zelda");
  assert.equal(a.get("pipeline").value, "placement");
  assert.equal(a.run("draftParams().seed"), 55);
  assert.equal(a.workers.length, 0);
});

test("only a deliberate Run click launches; the address and canceled playback use the active snapshot", async () => {
  const a = lab("#view=lab&preset=maze&run=1");
  assert.equal(a.workers.length, 0);
  a.get("run").emit("click", { isTrusted: false });
  assert.equal(a.workers.length, 0);
  a.get("run").emit("click", { isTrusted: true });
  assert.equal(a.workers.length, 2);
  assert.equal(new URLSearchParams(a.location.hash.slice(1)).has("run"), false);
  for (const worker of a.workers) worker.send({ type: "ready" });
  await a.settle();
  for (const [i, worker] of a.workers.entries()) {
    assert.equal(worker.request.seed, 25);
    for (let gen = 0; gen <= 1 + i; gen++) worker.send({ type: "generation", generation: {} });
  }
  a.flush();
  a.change("seed", "55", "input");
  a.get("end").emit("click");
  a.get("cancel").emit("click");
  await a.settle();
  assert.equal(a.run("state.total"), 2);
  assert.equal(a.run("state.pending"), null);
  assert.equal(a.get("end").textContent, "Last generation");
  a.get("end").emit("click");
  a.flush();
  assert.equal(a.run("state.gen"), 1);
  assert.equal(a.run("state.cancelled"), true);
  assert.equal(a.get("runError").hidden, true);
  const shared = new URL(a.location);
  assert.equal(new URLSearchParams(shared.hash.slice(1)).get("seed"), "25");
  assert.equal(new URLSearchParams(shared.hash.slice(1)).get("gen"), "1");
  a.navigate("#results");
  assert.equal(a.run("state.gen"), 1);
  a.run("requestShow(0)");
  a.flush();
  assert.equal(a.run("state.gen"), 0);
  a.navigate(shared.hash);
  assert.equal(a.workers.length, 2);
  assert.equal(a.run("state.gen"), 1);
  assert.equal(a.get("seed").value, "55");
});

test("a shared final generation waits for Run and the held-out result", async () => {
  const a = lab("#domain=maze&method=ea&seed=7&gens=2&gen=1");
  a.flush();
  assert.equal(a.get("labPresets").value, "");
  assert.equal(Number(a.get("seed").value), 7);
  assert.equal(a.workers.length, 0);
  assert.equal(a.run("draftTarget"), 1);
  assert.equal(a.get("runError").hidden, true);
  a.get("run").emit("click", { isTrusted: true });
  const worker = a.workers[0];
  worker.send({ type: "ready" });
  await a.settle();
  assert.equal(worker.request.generations, 2);
  assert.equal(worker.request.seed, 7);
  for (let gen = 0; gen < 2; gen++) worker.send({ type: "generation", generation: {} });
  a.flush();
  assert.equal(a.run("state.gen"), 0);
  assert.equal(a.run("state.pending?.gen"), 1);
  assert.equal(a.run("state.pending?.final"), true);
  assert.equal(a.run("complete()"), false);
  worker.send({ type: "result", run: { evaluations: 20, final: { scores: Array(30).fill(1) } } });
  await a.settle();
  assert.equal(a.run("state.gen"), 1);
  assert.equal(a.run("state.pending"), null);
  assert.equal(a.run("complete()"), true);
  assert.equal(a.run("state.runs.ea.final.scores.length"), 30);
  assert.equal(a.get("end").textContent, "Final check");
  assert.equal(a.get("runError").hidden, true);
  const shared = a.location.hash;
  assert.equal(new URLSearchParams(shared.slice(1)).get("gen"), "1");
  a.navigate("#view=evidence&experiment=e17");
  a.navigate(shared);
  assert.equal(a.workers.length, 1);
  assert.equal(a.run("state.gen"), 1);
});

test("consecutive searches reuse a ready worker and report a search error", async () => {
  const a = lab("#domain=maze&method=ea&gens=1");
  a.get("run").emit("click", { isTrusted: true });
  const worker = a.workers[0];
  assert.equal(worker.request, undefined);
  worker.send({ type: "ready" });
  await a.settle();
  worker.send({ type: "generation", generation: { generation: 0 } });
  worker.send({ type: "result", run: { evaluations: 10, final: { scores: Array(30).fill(1) } } });
  await a.settle();

  a.change("seed", "31", "input");
  a.get("run").emit("click", { isTrusted: true });
  await a.settle();
  assert.equal(a.workers.length, 1);
  assert.equal(worker.request.seed, 31);
  assert.equal(a.run("available()"), 0);
  worker.send({ type: "error", message: "invalid parameters" });
  await a.settle();
  assert.equal(a.get("runError").hidden, false);
  assert.match(a.get("runError").textContent, /invalid parameters/);
  assert.equal(worker.terminated, undefined);
});

test("cancel before readiness ignores the terminated worker's late messages", async () => {
  const a = lab("#domain=maze&method=ea&gens=1");
  const launch = () => a.get("run").emit("click", { isTrusted: true });
  launch();
  const old = a.workers[0];
  a.get("cancel").emit("click");
  await a.settle();
  assert.equal(old.terminated, true);
  assert.equal(old.request, undefined);
  assert.equal(a.get("runError").hidden, true);

  launch();
  const worker = a.workers[1];
  worker.send({ type: "ready" });
  await a.settle();
  old.send({ type: "ready" });
  old.send({ type: "generation", generation: { generation: 99 } });
  old.send({ type: "result", run: {} });
  old.send({ type: "worker-error", message: "old runtime stopped" });
  assert.equal(a.run("available()"), 0);
  worker.send({ type: "worker-error", message: "new runtime stopped" });
  await a.settle();
  assert.equal(a.get("runError").hidden, false);
  assert.match(a.get("runError").textContent, /new runtime stopped/);
  assert.equal(worker.terminated, true);
});

test("the lab loads reference data lazily and retries a failed request", async () => {
  const a = lab();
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
  const note = periodic => a.run(`evaluationNote({
    params: { domain: "maze", evaluation: "racing" }, symmetry: 8, input_periodic: ${periodic}
  })`);
  assert.match(note(true), /In E27/);
  assert.doesNotMatch(note(false), /In E27/);
});

test("the lab draws a landscape reference map only for a different input", () => {
  const a = lab();
  const result = a.run(`(() => {
    const entry = { top: [0.75, 0.7], count: 65536, best: { genotype: "0000000000000000", mean: 0.75 } };
    REF = { landscape: { "maze/8/wrap": entry } };
    const context = { params: { domain: "maze" }, symmetry: 8, input_periodic: true };
    let drawn = 0;
    drawGrid = () => drawn++;
    const best = landscapeNode(context, 0.75, { genotype: genotypeGrid(entry.best.genotype) });
    const afterBest = drawn;
    const other = landscapeNode(context, 0.7, { genotype: genotypeGrid("1111111111111111") });
    return { afterBest, drawn, bestChildren: best.children.length, otherChildren: other.children.length };
  })()`);
  assert.equal(result.afterBest, 0);
  assert.equal(result.drawn, 1);
  assert.equal(result.bestChildren, 1);
  assert.equal(result.otherChildren, 2);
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
