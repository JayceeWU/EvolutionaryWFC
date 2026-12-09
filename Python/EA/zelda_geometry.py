"""E37: exploratory geometry of unchanged E17 Zelda elites on the held-out panel."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from Python.evaluation.zelda import SIZE, WALL, score_zelda
from Python.globalfix import check as check_zelda
from Python.globalfix.grid import components, neighbour_lists
from .benchmark_domains import GoGenerator
from .final_quality import METHODS, load_source
from .heldout import paired_bootstrap
from .paper_analysis import ARCHIVES, GENERATION_SEEDS, SEARCH_SEEDS
from .paper_maps import WFC
from .common import ROOT, RUNS, stats, write_csv, write_json


METRICS = ("walkable_density", "open_patch_share", "straight_corridor_share", "largest_component_share")
EXPLANATIONS = {
    "walkable_density": "Non-wall tiles divided by all map tiles.",
    "open_patch_share": "Non-wall tiles in at least one entirely walkable 3×3 window, divided by non-wall tiles.",
    "straight_corridor_share": "Non-wall tiles with exactly two opposite 4-neighbors, divided by non-wall tiles.",
    "largest_component_share": "Tiles in the largest 4-connected non-wall component, divided by non-wall tiles.",
}


def geometry(level):
    """Measure non-periodic floor geometry, treating entities as non-wall tiles."""
    floor = np.asarray(level) != WALL
    walkable = np.count_nonzero(floor)
    if walkable == 0:
        return dict.fromkeys(METRICS, 0.0)

    room_tiles = np.zeros_like(floor)
    if min(floor.shape) >= 3:
        patches = sliding_window_view(floor, (3, 3)).all(axis=(-1, -2))
        for row, col in np.argwhere(patches):
            room_tiles[row:row + 3, col:col + 3] = True

    padded = np.pad(floor, 1)
    north, south = padded[:-2, 1:-1], padded[2:, 1:-1]
    west, east = padded[1:-1, :-2], padded[1:-1, 2:]
    straight = floor & ((north & south & ~west & ~east) | (west & east & ~north & ~south))
    _, sizes = components(floor.ravel(), neighbour_lists(*floor.shape))
    return {"walkable_density": walkable / floor.size, "open_patch_share": np.count_nonzero(room_tiles) / walkable,
            "straight_corridor_share": np.count_nonzero(straight) / walkable,
            "largest_component_share": max(sizes) / walkable}


def regenerate_batch(go_wfc, runs):
    rows = {}
    with GoGenerator(go_wfc.resolve()) as generate:
        for run in runs:
            method, search_seed = run["method"], run["seed"]
            sample = np.asarray(run["best"]["genotype"])
            panel = []
            for seed in GENERATION_SEEDS:
                result = generate(sample, output_shape=(SIZE, SIZE), seed=seed, config=WFC)
                row = {"method": method, "search_seed": search_seed, "generation_seed": seed, "status": result.status}
                if result.status == "success":
                    row.update(score=score_zelda(result.grid).fitness,
                               static_solvable=check_zelda(result.grid)["solvable"], **geometry(result.grid))
                else:
                    row.update(score=0.0, static_solvable=False, **dict.fromkeys(METRICS))
                panel.append(row)
            rows[method, search_seed] = panel
    return rows


def analyze(go_wfc, source, workers):
    _, methods = load_source(source)
    runs = [run for method in METHODS for run in methods[method]]
    panels = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for result in pool.map(regenerate_batch, [go_wfc] * workers, [runs[i::workers] for i in range(workers)]):
            panels.update(result)

    per_seed, per_level = {}, []
    for run in runs:
        key = run["method"], run["seed"]
        panel = panels[key]
        per_level.extend(panel)
        succeeded = [row for row in panel if row["status"] == "success"]
        per_seed[key] = {"method": key[0], "search_seed": key[1], "attempts": len(panel), "generated": len(succeeded),
                        **{metric: float(np.mean([row[metric] for row in succeeded])) for metric in METRICS}}

    groups = {}
    for method in METHODS:
        levels = [row for row in per_level if row["method"] == method]
        groups[method] = {"statuses": dict(Counter(row["status"] for row in levels)),
                          **{metric: stats([per_seed[method, seed][metric] for seed in SEARCH_SEEDS])
                             for metric in METRICS}}
    contrasts = {metric: paired_bootstrap([per_seed["ea", seed][metric] - per_seed["random", seed][metric]
                                          for seed in SEARCH_SEEDS]) for metric in METRICS}
    return {"name": "e37_zelda_geometry", "search": Path(source).resolve().relative_to(ROOT).as_posix(),
            "wfc": asdict(WFC), "search_seeds": SEARCH_SEEDS, "generation_seeds": GENERATION_SEEDS,
            "levels_checked": len(per_level), "metrics": EXPLANATIONS,
            "policy": "Exploratory geometry proxies. Average successful maps per frozen elite, then compare methods "
                      "by paired search seed using 10,000 bootstrap draws at seed 2026. Failures have no geometry.",
            "groups": groups, "ea_minus_random": contrasts}, list(per_seed.values()), per_level


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--go-wfc", required=True, type=Path)
    parser.add_argument("--source", type=Path, default=RUNS / ARCHIVES["zelda", True])
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    summary, per_seed, per_level = analyze(args.go_wfc, args.source, args.workers)
    args.output.mkdir(parents=True)
    write_json(args.output / "summary.json", summary)
    write_csv(args.output / "per_seed.csv", per_seed)
    write_csv(args.output / "per_level.csv", per_level)
    print(f"Measured {summary['levels_checked']} E17 Zelda attempts on the held-out panel.")


if __name__ == "__main__":
    main()
