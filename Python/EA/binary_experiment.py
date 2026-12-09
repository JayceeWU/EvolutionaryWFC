"""Audit E31 Binary saturation and run the preregistered E32 Binary experiments."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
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

from Python.WFC import Config, generate
from .adaptive import run_adaptive
from .benchmark_domains import FINAL_SEEDS, PILOT_INPUTS, PILOT_SEEDS, SEARCH_SEEDS, Evaluation, GoGenerator, Job, environment, evaluate, make_domain
from .compare_repeats import bootstrap_mean_difference
from .domains import Domain
from .search import SearchConfig, run as run_search
from .common import git_state, read_json, ROOT, stats, write_csv, write_json

BINARY_LARGE = "binary-large-v0"
SYMMETRIES = (1, 8)
METHODS = ("ea", "random")
BUDGET = 1000
BINARY_SIZES = {"binary-v0": ((14, 14), 28), "binary-wide-v0": ((14, 28), 42), BINARY_LARGE: ((28, 28), 56)}
PRIMARY_METRICS = ("quality", "native_pass")


def genotype_id(genotype):
    """The enumeration's row-major 16-bit ID."""
    return int.from_bytes(np.packbits(np.asarray(genotype)).tobytes(), "big")


def audit_jobs():
    return [Job(BINARY_LARGE, method, 4, symmetry, seed) for symmetry in SYMMETRIES
            for method in METHODS for seed in SEARCH_SEEDS]


def archive_job(archive, job):
    return read_json(archive / "checkpoints" / f"{job.key}.json")


@dataclass
class Observations:
    attempts: int = 0
    full_score_calls: int = 0
    first_hit: int | None = None
    ids: set[int] = field(default_factory=set)

    def observe(self, candidate, result):
        self.attempts += 1
        if result.qualified:
            self.full_score_calls += 1
            if self.first_hit is None:
                self.first_hit = self.attempts
            self.ids.add(genotype_id(candidate))


def audit_one(job, generator):
    """Replay one E31 search deterministically, recording every raw call that scores exactly 1."""
    domain = make_domain(job, generator)
    observed = Observations()

    def assess(candidate, seed, config):
        result = domain.evaluate(candidate, seed, config)
        observed.observe(candidate, result)
        return result

    run_search(job.method, replace(domain, evaluate=assess), seed=job.seed,
               config=SearchConfig(wfc=Config(symmetry=job.symmetry)))
    return {"job": asdict(job), "full_score_calls": observed.full_score_calls, "first_hit": observed.first_hit,
            "distinct_full_score_genotype_ids": sorted(observed.ids)}


def outcome(row, target):
    """An exhaustive partition of the Binary generation and qualification failures."""
    if row["status"] != "success":
        return "wfc_" + row["status"]
    details = row["diagnostic"]
    regions, path = details["regions"], details["path"]
    if regions == 1 and path >= target:
        return "pass"
    if regions == 0:
        return "no_floor"
    if regions == 1:
        return "connected_short"
    return "disconnected_short" if path < target else "disconnected_long"


def pilot_rows(symmetry):
    rng = np.random.default_rng(2060)
    inputs = rng.integers(2, size=(PILOT_INPUTS, 4, 4))
    config = Config(symmetry=symmetry)
    rows = []
    for index, genotype in enumerate(inputs):
        for seed in PILOT_SEEDS:
            result = evaluate(BINARY_LARGE, genotype, seed, config).metadata()
            rows.append(heldout_row(result, 56, {"symmetry": symmetry, "input_index": index,
                                                 "genotype_id": genotype_id(genotype), "generation_seed": seed}))
    return rows


def heldout_row(value, target, identifiers):
    return identifiers | {"status": value["status"], "quality": value["fitness"],
                          "native_pass": value["native_pass"], "regions": value["diagnostic"].get("regions"),
                          "path": value["diagnostic"].get("path"), "outcome": outcome(value, target)}


def parallel(stage, tasks, consume, workers, executable):
    """Keep one native Python scorer and one single-threaded Go generator alive per worker."""
    if not tasks:
        return

    def run_batch(batch):
        command = [sys.executable, "-m", "Python.EA.binary_experiment", "_worker", stage,
                   "--go-generator", str(executable)]
        env = os.environ | {"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
        with subprocess.Popen(command, cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              encoding="utf-8") as proc:
            proc.stdin.write(json.dumps(batch))
            proc.stdin.close()
            for task in batch:
                line = proc.stdout.readline()
                if not line:
                    raise RuntimeError(f"Binary {stage} worker exited before completing {task}")
                consume(task, json.loads(line))
            if proc.wait() != 0:
                raise RuntimeError(f"Binary {stage} worker exited with code {proc.returncode}")

    workers = min(len(tasks), workers)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for _ in pool.map(run_batch, [tasks[i::workers] for i in range(workers)]):
            pass


def rates(rows):
    counts = Counter(r["outcome"] for r in rows)
    return {"attempts": len(rows), "outcomes": dict(sorted(counts.items())),
            "quality_mean": float(np.mean([r["quality"] for r in rows])),
            "generation_success": sum(r["status"] == "success" for r in rows) / len(rows),
            "native_pass": counts["pass"] / len(rows)}


def audit(archive, output, executable, workers, command):
    jobs = audit_jobs()
    replays, pilot_panels = {}, {}

    def consume(task, result):
        job = Job(**task)
        replays[job] = result
        print(f"E31 Binary replayed {job.key}", flush=True)

    print(f"E31 Binary audit: {len(jobs)} replays, {workers} workers", flush=True)
    parallel("audit", [asdict(job) for job in jobs], consume, workers, executable)
    parallel("pilot", list(SYMMETRIES), pilot_panels.__setitem__, workers, executable)
    pilots = [row for s in SYMMETRIES for row in pilot_panels[s]]

    replay_rows, levels, curve, summaries = [], [], [], {}
    for symmetry in SYMMETRIES:
        for method in METHODS:
            block = [job for job in jobs if job.symmetry == symmetry and job.method == method]
            search_rows, holdout = [], []
            for job in block:
                trial = archive_job(archive, job)
                replay = replays[job]
                columns = {"symmetry": symmetry, "method": method, "search_seed": job.seed}
                ids = replay["distinct_full_score_genotype_ids"]
                selected_id = genotype_id(trial["search"]["best"]["genotype"])
                search_rows.append(columns | {"first_full_score_call": replay["first_hit"],
                                              "full_score_calls": replay["full_score_calls"],
                                              "distinct_full_score_genotypes": len(ids),
                                              "distinct_full_score_genotype_ids": " ".join(map(str, ids)),
                                              "elite_id": selected_id})
                holdout.extend(heldout_row(h, 56, columns | {"genotype_id": selected_id,
                                                            "generation_seed": h["generation_seed"]})
                               for h in trial["heldout"])
            replay_rows.extend(search_rows)
            levels.extend(holdout)
            first = [r["first_full_score_call"] for r in search_rows if r["first_full_score_call"] is not None]
            for index in range(1, BUDGET + 1):
                count = sum(t <= index for t in first)
                curve.append({"symmetry": symmetry, "method": method, "calls": index, "runs_with_first_hit": count,
                              "run_fraction": count / len(search_rows)})
            summaries[f"sym{symmetry}/{method}"] = {
                "runs": len(search_rows), "runs_with_hit": len(first), "censored_runs": len(search_rows) - len(first),
                "first_hit_call_conditional": stats(first) if first else None,
                "full_score_calls": sum(r["full_score_calls"] for r in search_rows),
                "distinct_full_score_genotypes_per_run": stats([r["distinct_full_score_genotypes"] for r in search_rows]),
                "heldout": rates(holdout)}
    folder = output / "audit"
    folder.mkdir(parents=True)
    for name, rows in (("replay.csv", replay_rows), ("heldout.csv", levels), ("pilot.csv", pilots), ("first_hit.csv", curve)):
        write_csv(folder / name, rows)
    summary = {"name": "e31_binary_saturation_audit", "git": git_state(), "command": command,
               "archive": str(archive.relative_to(ROOT)), "runs_replayed": len(replay_rows),
               "evaluation_calls": BUDGET * len(replay_rows), "groups": summaries,
               "pilot": {str(s): rates([r for r in pilots if r["symmetry"] == s]) for s in SYMMETRIES},
               "policy": {"first_hit": "1-based raw evaluation; no-hit searches censored at 1,000",
                          "distinct": "unique row-major Binary input IDs that scored exactly 1 in that run",
                          "heldout": "all archived E31 maps on seeds 30–59; failures stay in denominator",
                          "pilot": "original no-search RNG2060 32 common inputs and seeds60–64, scored natively"}}
    write_json(folder / "summary.json", summary)
    print(f"E31 Binary audit complete: {len(replay_rows)} replays, {len(levels)} held-out outcomes, {len(pilots)} pilot maps")


@dataclass(frozen=True)
class StudyJob:
    strategy: str
    problem: str
    representation: str
    symmetry: int
    method: str
    seed: int

    @property
    def group(self):
        return f"{self.strategy}/{self.problem}/{self.representation}/sym{self.symmetry}/{self.method}"

    @property
    def key(self):
        return f"{self.group}/seed_{self.seed}"

    @property
    def archived(self):
        return self.problem == BINARY_LARGE and self.strategy == "k1"

    @property
    def direct(self):
        return self.representation == "direct"

    def search_config(self):
        config = Config(symmetry=self.symmetry or 1)
        if self.strategy == "k5":
            return SearchConfig(generations=20, repeats=5, wfc=config)
        if self.strategy == "racing":
            return SearchConfig(generations=50, wfc=config)
        return SearchConfig(wfc=config)


def study_jobs():
    for symmetry in SYMMETRIES:
        for method in METHODS:
            for seed in SEARCH_SEEDS:
                yield StudyJob("k5", BINARY_LARGE, "wfc", symmetry, method, seed)
        for seed in SEARCH_SEEDS:
            yield StudyJob("racing", BINARY_LARGE, "wfc", symmetry, "ea", seed)
    for problem in BINARY_SIZES:
        for seed in SEARCH_SEEDS:
            yield StudyJob("k1", problem, "direct", 0, "ea", seed)
        for symmetry in SYMMETRIES:
            for method in METHODS:
                for seed in SEARCH_SEEDS:
                    yield StudyJob("k1", problem, "wfc", symmetry, method, seed)


@lru_cache(maxsize=2048)
def score_binary(problem, tiles):
    shape, target = BINARY_SIZES[problem]
    level = np.frombuffer(tiles, dtype=np.uint8).reshape(shape).astype(int)
    passed, quality, info = environment(problem).quality(level)
    regions, path = int(info["regions"]), int(info["path"])
    return bool(passed), float(quality), {"regions": regions, "path": path,
                                        "diagnostic_pass": regions == 1 and path >= target}


def study_domain(job, generator=None):
    if job.problem == BINARY_LARGE:
        return make_domain(Job(job.problem, job.method, 0 if job.direct else 4, job.symmetry, job.seed), generator)

    target_shape, _ = BINARY_SIZES[job.problem]
    create = generate if generator is None else generator

    def assess(candidate, seed, cfg):
        start = perf_counter()
        result = None if job.direct else create(candidate, output_shape=target_shape, seed=seed, config=cfg)
        if result is not None and result.status != "success":
            return Evaluation(result.status, 0.0, None, False, {"diagnostic_pass": False}, perf_counter() - start, result)
        grid = candidate if job.direct else result.grid
        passed, quality, details = score_binary(job.problem, np.asarray(grid, dtype=np.uint8).tobytes())
        return Evaluation("success", quality, grid, passed, details, perf_counter() - start, result)

    name = f"direct-{job.problem}" if job.direct else job.problem
    return Domain(name, (0, 1), assess, shape=target_shape if job.direct else (4, 4), representation=job.representation)


def study_one(job, generator):
    domain = study_domain(job, generator)
    config = job.search_config()
    visited = set()
    raw_calls = 0

    def assess(candidate, seed, cfg):
        nonlocal raw_calls
        raw_calls += 1
        if not job.direct:
            visited.add(genotype_id(candidate))
        return domain.evaluate(candidate, seed, cfg)

    observed = replace(domain, evaluate=assess)
    if job.strategy == "racing":
        search = run_adaptive("racing", observed, seed=job.seed, budget=BUDGET, wfc=config.wfc)
    else:
        search = run_search(job.method, observed, seed=job.seed, config=config).metadata()
    if job.direct:
        kept = [{"generation_seed": None, **search["best"]["evaluation"]}]
    else:
        elite = np.asarray(search["best"]["genotype"], dtype=int)
        kept = [{"generation_seed": seed, **domain.evaluate(elite, seed, config.wfc).metadata()} for seed in FINAL_SEEDS]
    return {"job": asdict(job), "search": search, "heldout": kept,
            "coverage": {"raw_calls": raw_calls, "distinct_input_ids": None if job.direct else sorted(visited)}}


def read_study(archive, results, job):
    if job.archived:
        return archive_job(archive, Job(job.problem, job.method, 0 if job.direct else 4, job.symmetry, job.seed))
    return results[job]


def paired_mean_difference(a, b):
    delta = np.asarray(a) - np.asarray(b)
    rng = np.random.default_rng(2026)
    draws = rng.choice(delta, size=(10000, len(delta))).mean(axis=1)
    return {"difference": float(delta.mean()), "ci95": [float(x) for x in np.quantile(draws, [.025, .975])]}


def inference(groups):
    def values(strategy, problem, symmetry, method, metric, representation="wfc"):
        rows = groups[f"{strategy}/{problem}/{representation}/sym{symmetry}/{method}"]
        return np.array([r[metric] for r in rows])

    contrasts = {"ea_minus_random": {}, "k5_gap_change_from_k1": {}, "size_gap_change_from_28x28": {},
                 "wfc_ea_minus_direct_ea": {}, "racing_ea_comparisons": {}}
    for symmetry in SYMMETRIES:
        for strategy, problem in [("k1", name) for name in BINARY_SIZES] + [("k5", BINARY_LARGE)]:
            key = f"{strategy}/{problem}/sym{symmetry}"
            contrasts["ea_minus_random"][key] = {
                metric: bootstrap_mean_difference(values(strategy, problem, symmetry, "ea", metric),
                                                  values(strategy, problem, symmetry, "random", metric))
                for metric in PRIMARY_METRICS}
        for problem in BINARY_SIZES:
            key = f"{problem}/sym{symmetry}"
            contrasts["wfc_ea_minus_direct_ea"][key] = {
                metric: bootstrap_mean_difference(values("k1", problem, symmetry, "ea", metric),
                                                  values("k1", problem, 0, "ea", metric, "direct"))
                for metric in PRIMARY_METRICS}
            if problem != BINARY_LARGE:
                contrasts["size_gap_change_from_28x28"][key] = {
                    metric: bootstrap_mean_difference(
                        values("k1", problem, symmetry, "ea", metric) - values("k1", BINARY_LARGE, symmetry, "ea", metric),
                        values("k1", problem, symmetry, "random", metric) - values("k1", BINARY_LARGE, symmetry, "random", metric))
                    for metric in PRIMARY_METRICS}
        contrasts["k5_gap_change_from_k1"][f"sym{symmetry}"] = {
            metric: bootstrap_mean_difference(
                values("k5", BINARY_LARGE, symmetry, "ea", metric) - values("k1", BINARY_LARGE, symmetry, "ea", metric),
                values("k5", BINARY_LARGE, symmetry, "random", metric) - values("k1", BINARY_LARGE, symmetry, "random", metric))
            for metric in PRIMARY_METRICS}
        for baseline in ("k1", "k5"):
            contrasts["racing_ea_comparisons"][f"sym{symmetry}/racing_minus_{baseline}"] = {
                metric: paired_mean_difference(values("racing", BINARY_LARGE, symmetry, "ea", metric),
                                               values(baseline, BINARY_LARGE, symmetry, "ea", metric))
                for metric in PRIMARY_METRICS}
    return contrasts


def level_diagnostics(rows, path_target):
    metrics = rates(rows)
    generated = [r for r in rows if r["status"] == "success"]
    metrics.update({"generated": len(generated), "generation_failures": len(rows) - len(generated),
                    "region_requirement_failures": sum(r["regions"] != 1 for r in generated),
                    "path_requirement_failures": sum(r["path"] < path_target for r in generated),
                    "both_requirements_fail": sum(r["regions"] != 1 and r["path"] < path_target for r in generated)})
    return metrics


def study_summary(output, archive, jobs, results, started, command):
    rows, levels, groups, level_groups = [], [], {}, {}
    for job in jobs:
        stored = read_study(archive, results, job)
        search = stored["search"]
        shape, target = BINARY_SIZES[job.problem]
        identity_fields = {"strategy": job.strategy, "problem": job.problem, "height": shape[0], "width": shape[1],
                           "path_target": target, "representation": job.representation, "symmetry": job.symmetry,
                           "method": job.method, "search_seed": job.seed,
                           "genotype_id": None if job.direct else genotype_id(search["best"]["genotype"])}
        individual = [heldout_row(t, target, identity_fields | {"generation_seed": t["generation_seed"]})
                      for t in stored["heldout"]]
        levels.extend(individual)
        level_groups.setdefault(job.group, []).extend(individual)
        summary = rates(individual)
        visited = stored.get("coverage", {}).get("distinct_input_ids")
        row = identity_fields | {"quality": summary["quality_mean"], "native_pass": summary["native_pass"],
                                 "generation_success": None if job.direct else summary["generation_success"],
                                 "distinct_visited_wfc_inputs": len(visited) if visited is not None else None,
                                 "search_best": search["best"]["fitness"], "source": "E31 archive" if job.archived else "E32"}
        rows.append(row)
        groups.setdefault(job.group, []).append(row)
    summary = {"name": "e32_binary_search", "git": git_state(),
               "command": command, "started": started, "finished": datetime.now().astimezone().isoformat(timespec="seconds"),
               "search_seeds": list(SEARCH_SEEDS), "generation_seeds": list(FINAL_SEEDS),
               "search_runs": len(rows), "new_search_runs": sum(not j.archived for j in jobs),
               "archived_search_runs": sum(j.archived for j in jobs), "evaluation_calls_all_runs": BUDGET * len(rows),
               "heldout_wfc_attempts": sum(not j.direct for j in jobs) * len(FINAL_SEEDS),
               "direct_elites": sum(j.direct for j in jobs), "source_checkpoints": {
                   "E31": str((archive / "checkpoints" / BINARY_LARGE).relative_to(ROOT))},
               "groups": {key: {
                   metric: stats([r[metric] for r in group]) if group[0][metric] is not None else None
                   for metric in (*PRIMARY_METRICS, "search_best", "generation_success", "distinct_visited_wfc_inputs")
               } | {"heldout_diagnostics": level_diagnostics(level_groups[key], group[0]["path_target"])}
                          for key, group in groups.items()},
               "contrasts": inference(groups), "policy": {
                   "evaluation_budget": "1,000 raw calls; k1 10x100, k5 10x20x5, racing 50x(10+10)",
                   "heldout": "fixed selected elite, seeds 30–59; WFC failures score 0 and do not qualify",
                   "coverage": "unique 4x4 input IDs observed in all raw search calls, including failed generations; "
                               "not observed for archived E31 or direct map runs",
                   "diagnostics": "region and path failure counts use generated maps; overlap is explicit and "
                                  "exclusive outcome counts cover all held-out attempts",
                   "ordinary_intervals": "unpaired percentile bootstrap over search runs, 10,000 draws, RNG 2026",
                   "gap_change_intervals": "same search seed within method across conditions, resample EA and random independently",
                   "racing": "E27 racing is an EA comparator; paired racing versus k1/k5 EA only",
                   "size_sweep": "native Binary targets 28, 42, 56; dimension and path target co-vary"}}
    folder = output / "study"
    folder.mkdir(parents=True)
    write_csv(folder / "per_run.csv", rows)
    write_csv(folder / "per_level.csv", levels)
    write_json(folder / "summary.json", summary)
    print(f"E32 Binary study complete: {len(rows)} runs and {len(levels)} held-out/native outcomes")


def study(archive, output, executable, workers, command):
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    jobs = list(study_jobs())
    pending = [asdict(job) for job in jobs if not job.archived]
    results = {}

    def consume(task, result):
        job = StudyJob(**task)
        results[job] = result
        print(f"E32 Binary finished {job.key}", flush=True)

    print(f"E32 Binary study: {len(pending)} searches, {workers} workers", flush=True)
    parallel("study", pending, consume, workers, executable)
    study_summary(output, archive, jobs, results, started, command)


def worker(args):
    tasks = json.load(sys.stdin)
    if args.stage == "pilot":
        for task in tasks:
            print(json.dumps(pilot_rows(task), allow_nan=False), flush=True)
        return
    with GoGenerator(args.go_generator) as generator:
        for task in tasks:
            result = (audit_one(Job(**task), generator) if args.stage == "audit"
                      else study_one(StudyJob(**task), generator))
            print(json.dumps(result, allow_nan=False), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="phase", required=True)
    inspect = subcommands.add_parser("audit")
    experiment = subcommands.add_parser("run")
    for mode in (inspect, experiment):
        mode.add_argument("--output", type=Path, default=Path("runs/e32_binary_search"))
        mode.add_argument("--workers", type=int, default=2)
        mode.add_argument("--archive", type=Path, default=Path("runs/e31_benchmark_domains"))
    child = subcommands.add_parser("_worker", help=argparse.SUPPRESS)
    child.add_argument("stage", choices=("audit", "pilot", "study"))
    for mode in (inspect, experiment, child):
        mode.add_argument("--go-generator", type=Path, default=Path(".cache/wfc.exe"))
    args = parser.parse_args(argv)
    args.go_generator = args.go_generator.resolve()
    if args.phase == "_worker":
        worker(args)
        return
    command = shlex.join(["python", "-m", "Python.EA.binary_experiment", *(sys.argv[1:] if argv is None else argv)])
    phase = audit if args.phase == "audit" else study
    phase(args.archive.resolve(), args.output.resolve(), args.go_generator, args.workers, command)


if __name__ == "__main__":
    main()
