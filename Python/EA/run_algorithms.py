"""Run the Go searches for E24, reusing the original p10 paper EA/random runs when available."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
import shutil
import subprocess
from typing import NamedTuple
from uuid import uuid4

import numpy as np
from .common import ROOT, RUNS, atomic_json, in_runs, read_json
from .input_periodic import SOURCES


DOMAINS = ("maze", "zelda")
REPRESENTATIONS = ("direct", "wfc_symmetry1", "wfc_symmetry8")
PAPER = {
    ("maze", "direct"): "runs/e10_direct_maze",
    ("zelda", "direct"): "runs/e11_direct_zelda",
    **{(domain, f"wfc_symmetry{s}"): f"runs/{pair[0]}" for (domain, s), pair in SOURCES.items()},
}
SEEDS = tuple(range(30))
CONDITIONS = ((10, 1000), (100, 1000), (100, 10000))
METHODS = {"ea": ("ea", "random"), "baselines": ("es", "ga")}


class Search(NamedTuple):
    domain: str
    representation: str
    command: str
    population: int
    budget: int

    @property
    def historical_folder(self):
        if self.command == "ea" and self.population == 10 and self.budget == 1000:
            path = in_runs(PAPER[self.domain, self.representation])
            if (path / "summary.json").is_file():
                return path
        return None

    @property
    def historical(self):
        return self.historical_folder is not None

    @property
    def folder(self):
        return self.historical_folder or self.generated_folder

    @property
    def generated_folder(self):
        return RUNS / f"go_e24_{self.domain}_{self.representation}_{self.command}_p{self.population}_b{self.budget}"

    @property
    def symmetry(self):
        return 8 if self.representation == "wfc_symmetry8" else 1

    @property
    def domain_name(self):
        prefix = "direct-" if self.representation == "direct" else ""
        suffix = "maze-path32" if self.domain == "maze" else "zelda-8tiles-enemies1to25-path128"
        return prefix + suffix

    def arguments(self, seeds, output):
        representation = "direct" if self.representation == "direct" else "wfc"
        args = ["-domain", self.domain, "-representation", representation, "-population", str(self.population),
                "-method", "both", "-seed-range", seeds, "-output", str(output)]
        if representation == "wfc":
            args += ["-symmetry", str(self.symmetry)]
        if self.command == "ea":
            return args + ["-generations", str(self.budget // self.population)]
        return args + ["-budget", str(self.budget)]


def searches():
    return [Search(domain, representation, command, population, budget)
            for domain in DOMAINS for representation in REPRESENTATIONS for command in METHODS
            for population, budget in CONDITIONS]


def read_runs(search, folder, seeds):
    """(summary, {method: [run.json, ...]}) of one search directory, in seed order."""
    summary = read_json(folder / "summary.json")
    return summary, {method: [read_json(folder / method / f"seed_{seed}" / "run.json") for seed in seeds]
                     for method in METHODS[search.command]}


def run_shard(search, start, stop, scratch, executable, environment):
    """Run one block of seeds; a block already on disk is reused, so an interrupted E24 run resumes."""
    path = scratch / f"{search.generated_folder.name}_seeds_{start}_{stop}"

    def run(output):
        cmd = [str(executable), *search.arguments(f"{start}:{stop}", output)]
        subprocess.run(cmd, env=environment, cwd=ROOT / "Go", check=True, stdout=subprocess.DEVNULL)

    return ensure_shard(path, METHODS[search.command], run)


def describe_runs(runs):
    scores = np.asarray([r["best"]["fitness"] for r in runs])
    history = np.asarray([[h["best_so_far"] for h in r["history"]] for r in runs])
    first = runs[0]
    steps = first["history"]
    evaluations = ([h["evaluations"] for h in steps] if "evaluations" in steps[0] else
                   [(i + 1) * first["config"]["population"] for i in range(len(steps))])
    return {"runs": len(runs), "final_best": {"mean": float(scores.mean()), "median": float(np.median(scores)),
            "std": float(scores.std()), "min": float(scores.min()), "max": float(scores.max())},
            "mean_elapsed_seconds": float(np.mean([r["elapsed_seconds"] for r in runs])),
            "per_seed_final_best": {str(r["seed"]): r["best"]["fitness"] for r in runs},
            "curves": {"evaluations": evaluations, "best_so_far_mean": history.mean(axis=0).tolist(),
                       "best_so_far_median": np.median(history, axis=0).tolist()}}


def copy_shards(path, shards, methods):
    """Copy seed records without marking a partly merged search as complete."""
    path.mkdir(parents=True, exist_ok=True)
    for shard in shards:
        for method in methods:
            for seed_folder in (shard / method).iterdir():
                shutil.copytree(seed_folder, path / method / seed_folder.name, dirs_exist_ok=True)


def ensure_shard(path, methods, run):
    summary = path / "summary.json"
    if not summary.is_file():
        output = path.with_name(f"{path.name}_{uuid4().hex[:8]}") if path.exists() else path
        run(output)
        if output != path:
            copy_shards(path, (output,), methods)
            atomic_json(summary, read_json(output / summary.name))
    return path


def publish(search, shards):
    """Merge the seed blocks and write the completion summary last."""
    path = search.generated_folder
    methods = METHODS[search.command]
    copy_shards(path, shards, methods)
    summaries = [read_json(s / "summary.json") for s in shards]
    summary = dict(summaries[0], seeds=list(SEEDS),
                   command="python -m Python.EA.run_algorithms",
                   shard_commands=[s["command"] for s in summaries])
    summary.pop("elapsed_seconds", None)
    summary["methods"] = {method: describe_runs([read_json(path / method / f"seed_{seed}" / "run.json")
                                                 for seed in SEEDS])
                          for method in methods}
    atomic_json(path / "summary.json", summary)


def run(workers):
    scratch = RUNS / "e24_search_shards"
    scratch.mkdir(parents=True, exist_ok=True)
    environment = os.environ | {"GOMAXPROCS": "1", "GOCACHE": str(ROOT / ".cache" / "go-build")}
    executable = {}
    suffix = ".exe" if os.name == "nt" else ""
    for command in METHODS:
        executable[command] = scratch / (command + suffix)
        subprocess.run(["go", "build", "-o", str(executable[command]), f"./cmd/{command}"],
                       cwd=ROOT / "Go", check=True, env=environment)
    ready = [search for search in searches() if not (search.folder / "summary.json").is_file()]
    ready.sort(key=lambda s: (s.domain == "zelda" and s.symmetry == 8, s.budget, s.domain == "zelda"),
               reverse=True)
    print(f"E24: {len(ready)} search conditions pending; {workers} concurrent Go workers", flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = {s: [pool.submit(run_shard, s, start, start + 5, scratch, executable[s.command], environment)
                    for start in range(0, len(SEEDS), 5)] for s in ready}
        for search, futures in jobs.items():
            publish(search, [future.result() for future in futures])
            print(search.folder.relative_to(ROOT), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args(argv)
    run(args.workers)


if __name__ == "__main__":
    main()
