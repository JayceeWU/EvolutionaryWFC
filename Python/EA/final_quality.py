"""Final quality of search elites on a fixed panel of WFC generation seeds, for any WFC search runs.

Each run's elite (the one its search selected) is regenerated once per panel seed and scored with the
run's own domain and WFC settings; failures score 0 and elites are never reselected, as in E12 and E15.
Run from EWFC, naming each source run directory with a label:

    python -m Python.EA.final_quality --runs sym1=runs/e02 sym8=runs/e17_maze_sym8 --seed-range 0 30
        --output runs/e17_final_quality --name e17_symmetry_final_quality
"""
import argparse
import json
import re
import shlex
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

import numpy as np

from Python.WFC import Config
from Python.evaluation import evaluate_maze, evaluate_zelda
from Python.evaluation.maze import MAZE_SIZE
from .compare_repeats import bootstrap_mean_difference
from .common import archive_files, git_state, read_json, ROOT, stats, write_csv, write_json

METHODS = ("ea", "random")


def scorer(domain):
    """Evaluation function for a WFC-representation domain name written by python -m Python.EA or Go."""
    if m := re.fullmatch(r"maze-(?:(\d+)x\1-)?path(\d+)", domain):
        size, target = int(m[1]) if m[1] else MAZE_SIZE, int(m[2])
        return lambda g, seed, config: evaluate_maze(g, seed=seed, config=config, path_target=target, size=size)
    if m := re.fullmatch(r"zelda-(6|8)tiles-enemies(\d+)to(\d+)-path(\d+)", domain):
        tiles, enemies, target = tuple(range(int(m[1]))), (int(m[2]), int(m[3])), int(m[4])
        return lambda g, seed, config: evaluate_zelda(g, seed=seed, config=config, tiles=tiles,
                                                      enemy_range=enemies, path_target=target)
    raise ValueError(f"unsupported domain {domain!r}: final quality needs a WFC Maze or Zelda search")


def _quality(domain, genotype, wfc, seeds):
    """Generate one elite once per seed and summarise its scores (top level so worker processes can run it)."""
    evaluate, config = scorer(domain), Config(**wfc)
    results = [evaluate(np.asarray(genotype), seed, config) for seed in seeds]
    scores = [float(r.fitness) for r in results]
    return {"scores": scores, "mean": float(np.mean(scores)), "std": float(np.std(scores)),
            "success_rate": sum(r.status == "success" for r in results) / len(results)}


class Panel:
    """Scores of elites on fixed generation seeds; repeated elites are generated only once."""

    def __init__(self, seeds):
        self.seeds = list(seeds)
        self.cache = {}

    @staticmethod
    def key(domain, genotype, wfc):
        genotype = np.asarray(genotype)
        return domain, json.dumps(wfc, sort_keys=True), genotype.dtype.str, genotype.shape, genotype.tobytes()

    def quality(self, domain, genotype, wfc):
        key = self.key(domain, genotype, wfc)
        if key not in self.cache:
            self.cache[key] = _quality(domain, genotype, wfc, self.seeds)
        return self.cache[key]

    def prefetch(self, items, workers):
        """Evaluate (domain, genotype, wfc) items in parallel; results are identical to quality()."""
        todo = {}
        for domain, genotype, wfc in items:
            key = self.key(domain, genotype, wfc)
            if key not in self.cache:
                todo.setdefault(key, (domain, np.asarray(genotype).tolist(), wfc))
        if not todo or workers <= 1:
            return
        with ProcessPoolExecutor(max_workers=workers) as pool:
            done = pool.map(_quality, *zip(*[(d, g, w, self.seeds) for d, g, w in todo.values()]), chunksize=2)
            for key, result in zip(todo, done):
                self.cache[key] = result


def genotype_key(genotype):
    return "".join(str(v) for v in np.asarray(genotype).flat)


def load_source(folder, methods=METHODS):
    """(summary, {method: [run.json, ...]}) of a complete WFC search directory, in seed order."""
    folder = Path(folder)
    summary = read_json(folder / "summary.json")
    runs = {method: [read_json(folder / method / f"seed_{seed}" / "run.json") for seed in summary["seeds"]]
            for method in methods}
    return summary, runs


def group_stats(rows):
    finals = [r["final_mean"] for r in rows]
    return {"runs": len(rows), "search_best": stats([r["search_best"] for r in rows]), "final_quality": stats(finals),
            "optimism": stats([r["optimism"] for r in rows]),
            "final_success_rate_mean": float(np.mean([r["final_success_rate"] for r in rows]))}


def final_quality(sources, seeds, output, *, record_dir=None, name=None, command="Python API", note="",
                  workers=1, baseline=None, go_executable=None):
    """sources: {label: run directory}. Writes per_seed.csv and summary.json; returns the summary."""
    output = Path(output)
    name = name or output.name
    output.mkdir(parents=True)
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    panel, rows, configs = Panel(seeds), [], {}
    loaded = {label: load_source(folder) for label, folder in sources.items()}
    items = [(summary["domain"], run["best"]["genotype"], run["config"]["wfc"])
             for summary, runs in loaded.values() for batch in runs.values() for run in batch]
    if go_executable is None:
        panel.prefetch(items, workers)
    else:
        from .go_final_quality import prefetch_go
        prefetch_go(panel, items, go_executable, workers)
    for label, (summary, runs) in loaded.items():
        domain = summary["domain"]
        configs[label] = {"domain": domain, "config": summary["config"], "seeds": summary["seeds"],
                          "folder": str(Path(sources[label]).resolve().relative_to(ROOT))}
        for method, batch in runs.items():
            for run in batch:
                genotype, fitness = run["best"]["genotype"], run["best"]["fitness"]
                q = panel.quality(domain, genotype, run["config"]["wfc"])
                rows.append({"label": label, "domain": domain, "method": method, "search_seed": run["seed"],
                             "genotype": genotype_key(genotype), "search_best": fitness,
                             "final_mean": q["mean"], "final_std": q["std"], "final_success_rate": q["success_rate"],
                             "optimism": fitness - q["mean"]})
    groups = {}
    for label in sources:
        groups[label] = {m: group_stats([r for r in rows if r["label"] == label and r["method"] == m]) for m in METHODS}
        ea, rs = ([r["final_mean"] for r in rows if r["label"] == label and r["method"] == m] for m in METHODS)
        groups[label]["ea_minus_random"] = bootstrap_mean_difference(ea, rs)
    if baseline is not None:
        for label in sources:
            for m in METHODS:
                finals = lambda lab: [r["final_mean"] for r in rows if r["label"] == lab and r["method"] == m]
                if label != baseline:
                    groups[label][f"{m}_minus_{baseline}"] = bootstrap_mean_difference(finals(label), finals(baseline))
    write_csv(output / "per_seed.csv", rows)
    summary = {"name": name, "note": note, "command": command, "started": started,
               "finished": datetime.now().astimezone().isoformat(timespec="seconds"), "git": git_state(),
               "generation_seeds": panel.seeds, "output": str(output.resolve().relative_to(ROOT)),
               "sources": configs, "groups": groups,
               "policy": {"selection": "original search elite; never reselected by final quality",
                          "final_quality": "mean over one generation per panel seed, failures score 0",
                          "optimism": "elite's search-time fitness minus its final quality",
                          "ea_minus_random": "difference of means, 95% percentile bootstrap (10,000 draws, "
                                             "unpaired, rng 2026)"}}
    write_json(output / "summary.json", summary)
    archive_files(output, record_dir, name, "summary.json", "per_seed.csv")
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runs", nargs="+", required=True, metavar="LABEL=DIR",
                        help="complete EA+random search directories from python -m Python.EA or go run ./cmd/ea")
    parser.add_argument("--seed-range", nargs=2, type=int, default=(0, 30), metavar=("START", "STOP"),
                        help="half-open panel of WFC generation seeds (default 0 30)")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--record-dir", type=Path)
    parser.add_argument("--name", help="experiment record name; defaults to the output directory name")
    parser.add_argument("--note", default="")
    parser.add_argument("--workers", type=int, default=1, help="parallel processes for generation")
    parser.add_argument("--go-scorer", type=Path, help="use a built Go finalquality executable")
    parser.add_argument("--baseline", help="label every other label is compared with (difference of means)")
    args = parser.parse_args(argv)
    sources = {label: Path(folder) for label, _, folder in (item.partition("=") for item in args.runs)}
    summary = final_quality(sources, range(*args.seed_range), args.output, record_dir=args.record_dir,
                            name=args.name, note=args.note, workers=args.workers, baseline=args.baseline,
                            go_executable=args.go_scorer,
                            command=shlex.join(["python", "-m", "Python.EA.final_quality",
                                                *(sys.argv[1:] if argv is None else argv)]))
    print(json.dumps({label: {m: round(g[m]["final_quality"]["median"], 4) for m in METHODS}
                      for label, g in summary["groups"].items()}, indent=2))


if __name__ == "__main__":
    main()
