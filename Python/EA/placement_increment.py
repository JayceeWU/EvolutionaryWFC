"""E38: compare Zelda generators with a shared placement and scoring step."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import subprocess
from time import perf_counter

import numpy as np

from Python.WFC import Config
from .search import SearchConfig
from .common import git_state, read_json, ROOT, write_csv, write_json


GROUP_SEEDS = tuple(range(4100, 4130))
FIRST_GENERATION_SEED = 5100
ATTEMPTS = 100
METHODS = ("uniform", "random", "ea", "direct")
SEARCH_METHODS = ("ea", "random")
DOMAIN = "zelda-placement-enemies1to25-path128"
WFC = Config(pattern_size=2, input_periodic=True, output_periodic=False, symmetry=8)
CONFIG = SearchConfig(wfc=WFC)


def run_go(command, **kwargs):
    return subprocess.run(command, cwd=ROOT, env={**os.environ, "GOMAXPROCS": "1"},
                          check=True, encoding="utf-8", **kwargs)


def search(output, executable, seeds):
    selections = {}
    for method in SEARCH_METHODS:
        destination = output / "search" / method
        print(f"Searching Zelda placement with {method} ({len(seeds)} seeds)", flush=True)
        run_go([str(executable), "-output", str(destination), "-domain", "zelda-placement",
                "-representation", "wfc", "-seed-range", f"{seeds[0]}:{seeds[-1] + 1}",
                "-method", method, "-population", str(CONFIG.population), "-generations", str(CONFIG.generations),
                "-tournament", str(CONFIG.tournament), "-min-mutations", str(CONFIG.min_mutations),
                "-max-mutations", str(CONFIG.max_mutations), "-repeats", str(CONFIG.repeats),
                "-symmetry", "8", "-genotype-size", "4", "-pattern-size", "2", "-input-periodic=true",
                "-output-periodic=false", "-max-steps=-1", "-enemy-range", "1:25", "-path-target", "128"])
        for seed in seeds:
            run = read_json(destination / method / f"seed_{seed}" / "run.json")
            genotype = run["best"]["genotype"]
            selections[method, seed] = {"genotype": genotype, "setup_seconds": run["elapsed_seconds"],
                                        "search_fitness": run["best"]["fitness"], "search_evaluations": run["evaluations"]}
    return selections


def panel_tasks(selections, seeds, first_generation_seed, attempts):
    for block, seed in enumerate(seeds):
        first = first_generation_seed + block * attempts
        generation_seeds = list(range(first, first + attempts))
        offset = block % len(METHODS)
        for method in METHODS[offset:] + METHODS[:offset]:
            task = {"seeds": generation_seeds}
            if method == "uniform":
                task["uniform_seed"] = seed
            elif method == "direct":
                task["direct"] = True
            else:
                task["genotype"] = selections[method, seed]["genotype"]
            yield (method, seed), task


def canonical(grid):
    """Exact tiles or walls modulo the eight symmetries of a square."""
    flips = (grid, np.fliplr(grid))
    return min(np.rot90(image, turn).tobytes() for image in flips for turn in range(4))


def map_identity(placed):
    grid = np.array(placed, dtype=np.uint8)
    return canonical(grid), canonical(grid == 0)


def mean_wall_distance(wall_masks):
    """Mean pairwise Hamming distance among maps in their canonical orientation."""
    n = len(wall_masks)
    if n < 2:
        return None
    occupied = np.frombuffer(b"".join(wall_masks), dtype=np.uint8).reshape(n, -1).sum(axis=0, dtype=float)
    return float(np.mean(2 * occupied * (n - occupied) / (n * (n - 1))))


def summarize_block(key, rows, selection):
    method, seed = key
    setup = selection.get("setup_seconds", 0)
    genotype = selection.get("genotype")
    if method == "uniform":
        setup = rows[0]["setup_ns"] / 1e9
        genotype = rows[0]["genotype"]
    distinct, walls, attempts = set(), [], []
    for row in rows:
        tiles, mask = map_identity(row["placed"]) if row["solvable"] else (None, None)
        if tiles is not None:
            distinct.add(tiles)
            walls.append(mask)
        attempts.append({"method": method, "group_seed": seed, "generation_seed": row["seed"],
                         "status": row["status"], "placement": row["process"], "solvable": row["solvable"],
                         "changed_cells": row["cost"], "score": row["score"], "elapsed_ns": row["elapsed_ns"],
                         "map_sha256": sha256(tiles).hexdigest() if tiles is not None else None,
                         "wall_sha256": sha256(mask).hexdigest() if mask is not None else None})
    generated = sum(row["status"] == "success" for row in rows)
    elapsed = sum(row["elapsed_ns"] for row in rows) / 1e9
    return {"method": method, "group_seed": seed, "attempts": len(rows), "generated": generated,
            "qualified": len(walls), "distinct_qualified": len(distinct), "distinct_walls": len(set(walls)),
            "mean_wall_distance": mean_wall_distance(walls), "changed_cells": sum(row["cost"] for row in rows),
            "mean_score": float(np.mean([row["score"] for row in rows])), "generation_seconds": elapsed,
            "setup_seconds": setup, "total_seconds": setup + elapsed,
            "unique_per_second": len(distinct) / (setup + elapsed), "hot_unique_per_second": len(distinct) / elapsed,
            "search_evaluations": selection.get("search_evaluations", 0),
            "search_fitness": selection.get("search_fitness"), "genotype": genotype}, attempts


def method_summary(rows):
    totals = {field: sum(row[field] for row in rows) for field in
              ("attempts", "generated", "qualified", "distinct_qualified", "distinct_walls", "changed_cells",
               "setup_seconds", "generation_seconds", "total_seconds", "search_evaluations")}
    distances = [row["mean_wall_distance"] for row in rows if row["mean_wall_distance"] is not None]
    return {**totals, "groups": len(rows), "qualification_rate": totals["qualified"] / totals["attempts"],
            "unique_per_second": totals["distinct_qualified"] / totals["total_seconds"],
            "hot_unique_per_second": totals["distinct_qualified"] / totals["generation_seconds"],
            "mean_wall_distance": float(np.mean(distances)) if distances else None,
            "mean_changed_cells_per_generation_success": (totals["changed_cells"] / totals["generated"]
                                                          if totals["generated"] else None),
            "mean_score": float(np.mean([row["mean_score"] for row in rows]))}


def throughput_comparisons(groups):
    draws = np.random.default_rng(2026).integers(0, len(groups["ea"]), size=(10000, len(groups["ea"])))
    bootstrap_rates = {}
    for method, rows in groups.items():
        counts = np.array([row["distinct_qualified"] for row in rows])
        times = np.array([row["total_seconds"] for row in rows])
        bootstrap_rates[method] = counts[draws].sum(axis=1) / times[draws].sum(axis=1)
    rates = {method: method_summary(rows)["unique_per_second"] for method, rows in groups.items()}
    return {method: {"difference": rates["ea"] - rates[method],
                     "ci95": np.quantile(bootstrap_rates["ea"] - bootstrap_rates[method], [.025, .975]).tolist()}
            for method in METHODS if method != "ea"}


def run(output, go_ea, go_panel, *, group_seeds=GROUP_SEEDS, generation_start=FIRST_GENERATION_SEED, attempts=ATTEMPTS):
    output, go_ea, go_panel = (Path(p).resolve() for p in (output, go_ea, go_panel))
    output.mkdir(parents=True)
    panel = {"group_seeds": list(group_seeds), "first_generation_seed": generation_start,
             "attempts_per_group": attempts, "config": CONFIG.metadata()}
    write_json(output / "manifest.json", {"panel": panel, "git": git_state(), "platform": platform.platform(),
                                          "machine": platform.machine(), "logical_cpus": os.cpu_count(), "GOMAXPROCS": 1})
    selections = search(output, go_ea, group_seeds)
    keys, request = zip(*panel_tasks(selections, group_seeds, generation_start, attempts), strict=True)
    print(f"Generating {len(request) * attempts:,} held-out Zelda maps across four methods", flush=True)
    start = perf_counter()
    response = run_go([str(go_panel)], input=json.dumps(request), stdout=subprocess.PIPE)
    results = json.loads(response.stdout)
    worker_wall_seconds = perf_counter() - start
    summaries, audit = [], []
    for key, rows in zip(keys, results, strict=True):
        row, details = summarize_block(key, rows, selections.get(key, {}))
        summaries.append(row)
        audit.extend(details)
    groups = {method: sorted((row for row in summaries if row["method"] == method), key=lambda row: row["group_seed"])
              for method in METHODS}
    comparisons = throughput_comparisons(groups)
    summary = {"name": "e38_zelda_placement_increment", "config": panel,
               "worker_wall_seconds": worker_wall_seconds,
               "methods": {method: method_summary(rows) for method, rows in groups.items()},
               "ea_minus_baselines": comparisons,
               "ea_improves_primary": all(comparisons[method]["ci95"][0] > 0 for method in ("uniform", "random")),
               "primary": "D4-distinct statically solvable maps / (summed preparation and generation seconds), at 100 attempts",
               "intervals": "paired group percentile bootstrap, 10,000 draws at seed 2026, conditional on this host"}
    write_csv(output / "per_group.csv", summaries)
    write_csv(output / "attempts.csv", audit)
    write_json(output / "summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--go-ea", type=Path, required=True)
    parser.add_argument("--go-panel", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    summary = run(args.output, args.go_ea, args.go_panel)
    for method, result in summary["methods"].items():
        print(f"{method}: {result['qualified']}/{result['attempts']} qualified; "
              f"{result['unique_per_second']:.2f} distinct qualified maps/s with preparation")


if __name__ == "__main__":
    main()
