"""E39: test whether equal-budget Maze resampling yields more qualifying maps."""

import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
from statistics import mean
import subprocess

from Python.WFC import Config
from .adaptive import search_config
from .final_quality import Panel, genotype_key, load_source
from .go_final_quality import prefetch_go
from .heldout import paired_bootstrap
from .search import SearchConfig
from .common import git_state, ROOT, stats, write_csv, write_json


BUDGET = 1000
DOMAIN = "maze-path32"
SEARCH_SEEDS = range(4000, 4030)
GENERATION_SEEDS = range(5000, 5100)
SINGLE = SearchConfig(wfc=Config(pattern_size=2, input_periodic=True, output_periodic=False, symmetry=8))
ARMS = {
    "single": ("ea", SINGLE),
    "fixed5": ("ea", replace(SINGLE, generations=20, repeats=5)),
    "racing": ("racing", search_config(BUDGET, SINGLE.wfc)),
}
COUNTS = ("connected", "path_16", "path_24", "path_32")
CONTRASTS = (("racing", "single"), ("fixed5", "single"), ("racing", "fixed5"))


def build_tools(output):
    build = output / "build"
    build.mkdir()
    suffix = ".exe" if os.name == "nt" else ""
    tools = {name: build / f"{name}{suffix}" for name in ("ea", "adaptive", "finalquality")}
    for name, executable in tools.items():
        subprocess.run(["go", "build", "-o", str(executable), f"./cmd/{name}"], cwd=ROOT / "Go", check=True)
    return tools


def search(tools, output, seeds):
    runs = {}
    span = f"{seeds.start}:{seeds.stop}"
    for arm, (method, config) in ARMS.items():
        folder = output / arm
        common = ["-domain", "maze", "-method", method, "-seed-range", span, "-symmetry", "8",
                  "-output", str(folder)]
        if method == "racing":
            command = [str(tools["adaptive"]), *common, "-budget", str(BUDGET), "-workers", "1"]
        else:
            command = [str(tools["ea"]), *common, "-representation", "wfc", "-size", "8", "-path-target", "32",
                       "-genotype-size", "4", "-pattern-size", "2", "-input-periodic=true", "-output-periodic=false",
                       "-max-steps=-1", "-generations", str(config.generations), "-repeats", str(config.repeats)]
        subprocess.run(command, cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
        runs[arm] = load_source(folder, (method,))[1][method]
    return runs


def heldout_rows(runs, generation_seeds, scorer, workers):
    panel = Panel(generation_seeds)
    items = [(DOMAIN, run["best"]["genotype"], run["config"]["wfc"]) for rs in runs.values() for run in rs]
    prefetch_go(panel, items, scorer, workers)
    rows = []
    attempts = len(panel.seeds)
    for arm, rs in runs.items():
        for run in rs:
            genotype = run["best"]["genotype"]
            quality = panel.quality(DOMAIN, genotype, run["config"]["wfc"])
            counts = quality["qualifications"]
            generated = round(quality["success_rate"] * attempts)
            rows.append({"strategy": arm, "search_seed": run["seed"], "genotype": genotype_key(genotype),
                         "search_evaluations": run["evaluations"], "search_elapsed_seconds": run["elapsed_seconds"],
                         "search_fitness": run["best"]["fitness"], "final_quality": quality["mean"],
                         "generation_attempts": attempts, "generated": generated,
                         **{key: counts[key] for key in COUNTS}})
    return rows


def summarize(rows):
    arms = {arm: {r["search_seed"]: r for r in rows if r["strategy"] == arm} for arm in ARMS}
    groups = {}
    for arm, rs in arms.items():
        attempts = sum(r["generation_attempts"] for r in rs.values())
        counts = {key: sum(r[key] for r in rs.values()) for key in ("generated", *COUNTS)}
        groups[arm] = {"search_runs": len(rs), "generation_attempts": attempts, "counts": counts,
                       "rates": {key: count / attempts for key, count in counts.items()},
                       "elites_with_qualifying_map": sum(r["path_32"] > 0 for r in rs.values()),
                       "final_quality": stats([r["final_quality"] for r in rs.values()]),
                       "search_fitness": stats([r["search_fitness"] for r in rs.values()]),
                       "search_elapsed_seconds": stats([r["search_elapsed_seconds"] for r in rs.values()])}
    contrasts = {}
    for arm, base in CONTRASTS:
        pairs = [(r, arms[base][seed]) for seed, r in arms[arm].items()]
        metrics = {}
        for key in ("path_32", "connected", "final_quality"):
            differences = [a[key] - b[key] for a, b in pairs]
            if key in COUNTS:
                differences = [diff / a["generation_attempts"] for diff, (a, _) in zip(differences, pairs, strict=True)]
            # With no variation in the paired differences the bootstrap interval is degenerate.
            effect = (paired_bootstrap(differences) if len(set(differences)) > 1 else
                      {"difference": mean(differences), "ci95": None})
            metrics[key] = {**effect, "pairs_above": sum(d > 0 for d in differences),
                            "pairs_below": sum(d < 0 for d in differences), "pairs_tied": sum(d == 0 for d in differences)}
        contrasts[f"{arm}_minus_{base}"] = metrics
    return groups, contrasts


def run_experiment(output, workers=4, *, search_seeds=SEARCH_SEEDS, generation_seeds=GENERATION_SEEDS):
    output = Path(output).resolve()
    output.mkdir(parents=True)
    tools = build_tools(output)
    runs = search(tools, output, search_seeds)
    rows = heldout_rows(runs, generation_seeds, tools["finalquality"], workers)
    groups, contrasts = summarize(rows)
    summary = {"name": "e39_maze_reevaluation", "git": git_state(), "domain": DOMAIN,
               "genotype_shape": [4, 4], "output_shape": [8, 8], "raw_search_budget": BUDGET,
               "search_seeds": list(search_seeds), "generation_seeds": list(generation_seeds),
               "configs": {arm: config.metadata() for arm, (_, config) in ARMS.items()},
               "primary": {"metric": "path_32", "contrast": "racing_minus_single"},
               "groups": groups, "contrasts": contrasts,
               "policy": {"path_thresholds": "Connected raw maps with at least the given Benchmark path length.",
                          "heldout": "Regenerate each frozen elite once per generation seed; failures count as zero.",
                          "intervals": "Paired search seed percentile bootstrap, 10000 draws at seed 2026, conditional "
                                       "on the fixed common generation seed panel. Constant differences omit intervals.",
                          "runtime": "Go search elapsed time per run with one search worker, excluding build and holdout."}}
    write_csv(output / "per_seed.csv", rows)
    write_json(output / "summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4, help="parallel Go held-out scoring workers")
    args = parser.parse_args()
    summary = run_experiment(args.output, args.workers)
    print(json.dumps({name: {"qualifying": g["counts"]["path_32"], "attempts": g["generation_attempts"]}
                      for name, g in summary["groups"].items()}, indent=2))


if __name__ == "__main__":
    main()
