"""E31: preregistered evaluation of native PCG Benchmark grid domains."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime
from functools import lru_cache
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from time import perf_counter

import numpy as np
from PIL import Image, ImageDraw, ImageFont
import pcg_benchmark

from Python.WFC import Config, Result, generate
from .compare_repeats import bootstrap_mean_difference
from .domains import Domain
from .search import SearchConfig, run as run_search
from .common import atomic_json, read_json, record, ROOT, stats, write_csv


NAME = "e31_benchmark_domains"
SEARCH_SEEDS = range(30)
FINAL_SEEDS = range(30, 60)
PILOT_SEEDS = range(60, 65)
PILOT_INPUTS = 32


@dataclass(frozen=True)
class Spec:
    shape: tuple
    tiles: int
    symmetries: tuple
    label: str


SPECS = {
    "binary-large-v0": Spec((28, 28), 2, (1, 8), "Binary"),
    "sokoban-v0": Spec((5, 5), 5, (1, 8), "Sokoban"),
    "loderunnertile-v0": Spec((21, 32), 7, (1,), "Lode Runner Tile"),
    "smbtile-small-v0": Spec((16, 50), 10, (1,), "SMB Tile"),
}


@dataclass(frozen=True)
class Job:
    problem: str
    method: str
    input_size: int
    symmetry: int
    seed: int

    @property
    def key(self):
        return f"{self.problem}/{self.input_size}/sym{self.symmetry}/{self.method}_{self.seed}"

    @property
    def direct(self):
        return self.input_size == 0


def diagnostic(problem, info):
    if problem == "binary-large-v0":
        regions, path = int(info["regions"]), int(info["path"])
        return {"diagnostic_pass": regions == 1 and path >= 56, "regions": regions, "path": path}
    if problem == "sokoban-v0":
        steps = len(info["solution"])
        return {"diagnostic_pass": steps > 0, "solution_steps": steps, "players": int(info["players"]),
                "crates": int(info["crates"]), "targets": int(info["targets"])}
    if problem == "loderunnertile-v0":
        player, gold, reachable = (int(info[key]) for key in ("player", "gold", "collected_gold"))
        return {"diagnostic_pass": player == 1 and gold >= 6 and reachable == gold,
                "players": player, "gold": gold, "reachable_gold": reachable}
    if problem == "smbtile-small-v0":
        entered = bool(info["empty"] > .5 and info["tube"] == 0 and np.sum(info["noise"]) == 0
                       and info["fenemies"] < .1)
        return {"diagnostic_pass": bool(info["complete"] >= 1), "simulator_entered": entered,
                "completion": float(info["complete"]), "jumps": int(info["jumps"])}
    raise ValueError(f"unknown E31 problem {problem!r}")


@lru_cache(maxsize=len(SPECS))
def environment(problem):
    return pcg_benchmark.make(problem)


@lru_cache(maxsize=2048)
def score_tiles(problem, encoded):
    """Reuse the native result when candidate evaluations yield identical maps."""
    level = np.frombuffer(encoded, dtype=np.uint8).reshape(SPECS[problem].shape).astype(int)
    passed, score, info = environment(problem).quality(level)
    return bool(passed), float(score), diagnostic(problem, info)


@dataclass
class Evaluation:
    status: str
    fitness: float
    grid: np.ndarray | None
    qualified: bool
    details: dict
    elapsed: float
    wfc: object = None

    def metadata(self):
        return {"status": self.status, "fitness": self.fitness, "native_pass": self.qualified,
                "diagnostic": self.details, "elapsed_seconds": self.elapsed,
                **({"wfc": self.wfc.metadata()} if self.wfc is not None else {})}


class GoGenerator:
    """Optional persistent transport to the existing Go WFC implementation."""
    def __init__(self, executable):
        env = os.environ | {"GOMAXPROCS": "1"}
        self.process = subprocess.Popen([str(executable), "-stream"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        encoding="utf-8", env=env)

    def __enter__(self):
        return self

    def __exit__(self, error_type, *_):
        if error_type is not None and self.process.poll() is None:
            self.process.terminate()
        try:
            self.process.stdin.close()
        except OSError:
            if error_type is None:
                raise
        finally:
            self.process.stdout.close()
        if self.process.wait() != 0 and error_type is None:
            raise RuntimeError("Go WFC generator exited unsuccessfully")

    def __call__(self, candidate, *, output_shape, seed, config):
        body = {"sample": candidate.tolist(), "output_shape": output_shape, "seed": int(seed), "config": asdict(config)}
        self.process.stdin.write(json.dumps(body, separators=(",", ":")) + "\n")
        self.process.stdin.flush()
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError("Go WFC generator stopped before answering")
        result = json.loads(line)
        grid = np.asarray(result["grid"], dtype=int) if result["grid"] is not None else None
        return Result(result["status"], grid, seed, config, result["pattern_count"], result["steps"],
                      result["elapsed_seconds"])


def evaluate(problem, candidate, seed, cfg, *, direct=False, generator=None):
    started = perf_counter()
    create = generate if generator is None else generator
    result = None if direct else create(candidate, output_shape=SPECS[problem].shape, seed=seed, config=cfg)
    if result is not None and result.status != "success":
        return Evaluation(result.status, 0.0, None, False, {"diagnostic_pass": False}, perf_counter() - started, result)
    grid = candidate if direct else result.grid
    qualified, score, details = score_tiles(problem, np.asarray(grid, dtype=np.uint8).tobytes())
    return Evaluation("success", score, grid, qualified, details, perf_counter() - started, result)


def make_domain(job, generator=None):
    spec = SPECS[job.problem]

    def assess(candidate, seed, cfg):
        return evaluate(job.problem, candidate, seed, cfg, direct=job.direct, generator=generator)

    name = f"direct-{job.problem}" if job.direct else job.problem
    return Domain(name, tuple(range(spec.tiles)), assess,
                  shape=spec.shape if job.direct else (job.input_size,) * 2,
                  representation="direct" if job.direct else "wfc")


def perform(job, generator=None):
    cfg = Config(symmetry=job.symmetry or 1)
    before = score_tiles.cache_info()
    out = run_search(job.method, make_domain(job, generator), seed=job.seed, config=SearchConfig(wfc=cfg))
    if job.direct:
        heldout = [{"generation_seed": None, **out.best.evaluation.metadata()}]
    else:
        heldout = [{"generation_seed": seed,
                   **evaluate(job.problem, out.best.genotype, seed, cfg, generator=generator).metadata()}
                   for seed in FINAL_SEEDS]
    after = score_tiles.cache_info()
    return {"job": asdict(job), "search": out.metadata(), "heldout": heldout,
            "cache_hits": after.hits - before.hits, "native_scoring_calls": after.misses - before.misses}


def pilot(problem, symmetry):
    rng = np.random.default_rng(2060)
    cfg = Config(symmetry=symmetry)
    candidates = rng.integers(SPECS[problem].tiles, size=(PILOT_INPUTS, 4, 4))
    evaluations = [evaluate(problem, g, seed, cfg) for g in candidates for seed in PILOT_SEEDS]
    return {
        "problem": problem, "symmetry": symmetry, "attempts": len(evaluations),
        "generation_success_rate": sum(e.status == "success" for e in evaluations) / len(evaluations),
        "simulator_entries": sum(e.details.get("simulator_entered", False) for e in evaluations),
        "mean_seconds": float(np.mean([e.elapsed for e in evaluations])),
        "max_seconds": max(e.elapsed for e in evaluations),
    }


def jobs_for(pilots):
    expanded = {p["problem"] for p in pilots if p["generation_success_rate"] <= .20 or
                (p["problem"] == "smbtile-small-v0" and p["simulator_entries"] == 0)}
    for problem, spec in SPECS.items():
        for seed in SEARCH_SEEDS:
            yield Job(problem, "ea", 0, 0, seed)
        for symmetry in spec.symmetries:
            for size in ((4, 6) if problem in expanded else (4,)):
                for method in ("ea", "random"):
                    for seed in SEARCH_SEEDS:
                        yield Job(problem, method, size, symmetry, seed)


def run_task(kind, task, generator=None):
    return pilot(*task) if kind == "pilot" else perform(Job(**task), generator)


def run_parallel(kind, tasks, consume, workers, executable=None):
    if not tasks:
        return
    if workers == 1 and executable is None:
        for task in tasks:
            consume(task, run_task(kind, task))
        return

    def run_batch(batch):
        args = [sys.executable, "-m", __spec__.name, "--worker", kind]
        if executable is not None:
            args.append(str(executable))
        env = os.environ | {"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
        with subprocess.Popen(args, cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              encoding="utf-8") as process:
            # Submit the finite batch before the first result becomes available.
            process.stdin.write(json.dumps(batch))
            process.stdin.close()
            for task in batch:
                line = process.stdout.readline()
                if not line:
                    raise RuntimeError(f"E31 {kind} worker exited before completing {task!r}")
                consume(task, json.loads(line))
            if process.wait() != 0:
                raise RuntimeError(f"E31 {kind} worker returned exit code {process.returncode}")

    workers = min(len(tasks), workers)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for _ in pool.map(run_batch, [tasks[i::workers] for i in range(workers)]):
            pass


def run_jobs(output, jobs, workers, executable):
    pending = [asdict(job) for job in jobs if not (output / "checkpoints" / f"{job.key}.json").is_file()]
    print(f"E31 starting {len(pending)} searches, {len(jobs) - len(pending)} complete", flush=True)

    def save(task, value):
        job = Job(**task)
        atomic_json(output / "checkpoints" / f"{job.key}.json", value)
        print(f"E31 finished {job.key} · {value['search']['elapsed_seconds']:.1f}s", flush=True)

    run_parallel("search", pending, save, workers, executable)


def summarize(output, jobs):
    seeds, levels, grouped = [], [], {}
    native_calls = cache_hits = 0
    for job in jobs:
        item = read_json(output / "checkpoints" / f"{job.key}.json")
        native_calls += item["native_scoring_calls"]
        cache_hits += item["cache_hits"]
        trials = item["heldout"]
        e = {"problem": job.problem, "input_size": job.input_size, "symmetry": job.symmetry,
             "method": job.method, "search_seed": job.seed}
        levels.extend(e | {"generation_seed": r["generation_seed"], "status": r["status"],
                           "quality": r["fitness"], "native_pass": r["native_pass"],
                           "elapsed_seconds": r["elapsed_seconds"], **r["diagnostic"]} for r in trials)
        row = e | {"search_best": item["search"]["best"]["fitness"],
                   "search_seconds": item["search"]["elapsed_seconds"],
                   "quality": float(np.mean([r["fitness"] for r in trials])),
                   "native_pass": float(np.mean([r["native_pass"] for r in trials])),
                   "diagnostic_pass": float(np.mean([r["diagnostic"]["diagnostic_pass"] for r in trials])),
                   "wfc_success": float(np.mean([r["status"] == "success" for r in trials]))}
        for key in ("simulator_entered", "completion"):
            row[key] = (float(np.mean([r["diagnostic"].get(key, 0) for r in trials]))
                        if job.problem == "smbtile-small-v0" else None)
        seeds.append(row)
        grouped.setdefault((job.problem, job.input_size, job.symmetry, job.method), []).append(row)
    metrics = ("quality", "native_pass", "diagnostic_pass", "wfc_success", "search_seconds")
    groups = {"/".join(map(str, key)): {m: stats([row[m] for row in group]) for m in metrics}
              for key, group in grouped.items()}
    for key, rows in grouped.items():
        if key[0] == "smbtile-small-v0":
            group = groups["/".join(map(str, key))]
            group.update({m: stats([row[m] for row in rows]) for m in ("simulator_entered", "completion")})
    contrasts = {}
    for (problem, size, sym, method), rows in grouped.items():
        if size and method == "ea":
            baselines = {"random": grouped[problem, size, sym, "random"], "direct": grouped[problem, 0, 0, "ea"]}
            for name, baseline in baselines.items():
                contrasts[f"{problem}/{size}/{sym}/ea_minus_{name}"] = {
                    m: bootstrap_mean_difference([r[m] for r in rows], [r[m] for r in baseline])
                    for m in metrics[:3]}
    return {"groups": groups, "contrasts": contrasts, "searches": len(jobs), "candidate_evaluations": 1000 * len(jobs),
            "generation_trials": sum(not job.direct for job in jobs) * len(FINAL_SEEDS),
            "direct_elites": sum(job.direct for job in jobs),
            "native_scoring_calls": native_calls, "cache_hits": cache_hits}, seeds, levels


def plot(path, groups):
    image = Image.new("RGB", (1080, 480), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(14)
    colors = {"ea": (29, 89, 155), "random": (205, 115, 45), "direct": (65, 119, 84)}
    for col, metric in enumerate(("quality", "native_pass")):
        left = col * 540 + 140
        top = 84
        draw.text((left + 150, 30), "Held-out " + metric.replace("_", " "), fill="black", font=ImageFont.load_default(22),
                  anchor="mm")
        for n in range(6):
            x = left + 60 * n
            draw.line((x, 66, x, 391), fill=(230, 230, 230))
            draw.text((x, 405), f"{n/5:.1f}", fill="black", font=font, anchor="mt")
        for problem, spec in SPECS.items():
            for sym in spec.symmetries:
                draw.text((left - 8, top + 13), f"{spec.label} s{sym}", anchor="rm", fill="black", font=font)
                for i, (method, key) in enumerate((("ea", f"{problem}/4/{sym}/ea"),
                                                   ("random", f"{problem}/4/{sym}/random"),
                                                   ("direct", f"{problem}/0/0/ea"))):
                    y = top + i * 10
                    value = groups[key][metric]["mean"]
                    draw.rectangle((left, y, left + 300 * value, y + 7), fill=colors[method])
                top += 50
    for i, (key, label) in enumerate((("ea", "WFC EA"), ("random", "WFC Random"), ("direct", "Direct EA"))):
        x = 294 + i * 170
        draw.rectangle((x, 450, x + 19, 460), fill=colors[key])
        draw.text((x + 26, 455), label, font=font, fill="black", anchor="lm")
    image.save(path)


def main():
    if len(sys.argv) in (3, 4) and sys.argv[1] == "--worker":
        tasks = json.load(sys.stdin)

        def execute(generator=None):
            for task in tasks:
                print(json.dumps(run_task(sys.argv[2], task, generator), separators=(",", ":")), flush=True)

        if len(sys.argv) == 4:
            with GoGenerator(sys.argv[3]) as generator:
                execute(generator)
        else:
            execute()
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--record-dir", type=Path)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--pilot-only", action="store_true")
    parser.add_argument("--go-generator", type=Path, help="generate the WFC levels with the Go WFC executable")
    args = parser.parse_args()
    output = args.output.resolve()
    dest = output / "result"
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    pilot_path = output / "pilot.json"
    tasks = [(problem, sym) for problem, spec in SPECS.items() for sym in spec.symmetries]
    if pilot_path.is_file():
        pilots = read_json(pilot_path)
    else:
        outcomes = {}
        run_parallel("pilot", tasks, lambda task, value: outcomes.__setitem__(task, value), args.workers)
        pilots = [outcomes[task] for task in tasks]
        atomic_json(pilot_path, pilots)
    print(json.dumps(pilots, indent=2), flush=True)
    if args.pilot_only:
        return
    executable = args.go_generator.resolve() if args.go_generator else None
    jobs = list(jobs_for(pilots))
    run_jobs(output, jobs, args.workers, executable)
    summary, seeds, levels = summarize(output, jobs)
    dest.mkdir(exist_ok=True)
    write_csv(dest / "per_seed.csv", seeds)
    visit = sorted({key for row in levels for key in row})
    write_csv(dest / "per_level.csv", [{key: row.get(key) for key in visit} for row in levels])
    plot(dest / "native_comparison.png", summary["groups"])
    record(dest, args.record_dir, NAME, summary | {
        "specs": {k: asdict(v) for k, v in SPECS.items()},
        "search_seeds": list(SEARCH_SEEDS), "final_seeds": list(FINAL_SEEDS),
        "started": started, "finished": datetime.now().astimezone().isoformat(timespec="seconds"),
        "note": "Preregistered native Benchmark search on four grid domains", "pilot": pilots,
        "output": dest.relative_to(ROOT).as_posix(),
    }, ("per_seed.csv", "native_comparison.png"),
        shlex.join(["python", "-m", "Python.EA.benchmark_domains", *sys.argv[1:]]))


if __name__ == "__main__":
    main()
