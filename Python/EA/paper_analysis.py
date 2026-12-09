"""Quantify the comparison with the published EWFC trajectories using archived searches."""

import argparse
import csv
from pathlib import Path

import numpy as np

from .compare_repeats import bootstrap_mean_difference
from .final_quality import load_source
from .input_periodic import SOURCES
from .paper_comparison import METHODS, TIE, percentile
from .paper_figures import FIGURES, read_curves
from .common import first_hit, RECORDS, RUNS, write_csv, write_json


ARCHIVES = {(domain, wraps): SOURCES[domain, 8][not wraps] for domain in ("maze", "zelda") for wraps in (True, False)}
DOMAIN_NAMES = {"maze": "maze-path32", "zelda": "zelda-8tiles-enemies1to25-path128"}
PAPER_FIGURES = {"maze": "Fig. 2 Maze", "zelda": "Fig. 3 Zelda"}
TARGETS = {"maze": 0.875, "zelda": 0.690}
SEARCH_SEEDS = list(range(30))
GENERATION_SEEDS = list(range(30, 60))
GENERATIONS = 100
EARLY_END = 27
LANDMARKS = (22, 27, GENERATIONS)


def paper_hit(domain, values):
    """Return the nominal hitting time and its sensitivity to the raster readout."""
    values = np.asarray(values, dtype=float)
    target = TARGETS[domain]
    tolerance = np.full(len(values), TIE)
    tolerance[0] = 0.002  # the first digitized point is less precise
    if domain == "maze":
        # Fig. 2's plateaus are consistent with (1 + path/32) / 2 (decision D1).
        lattice = 0.5 + np.rint((values - 0.5) * 64) / 64
        on_lattice = np.abs(lattice - values) <= tolerance
        center = np.where(on_lattice, lattice, values)
        tolerance[on_lattice] = 0
    else:
        center = values
    return {
        "first_generation": first_hit(center, target),
        "digitization_range": [first_hit(center + tolerance, target), first_hit(center - tolerance, target)],
    }


def trajectory_metrics(values):
    return {
        "initial": float(values[0]),
        "early_auc": float(np.mean(values[:EARLY_END])),
        "generation_27": float(values[EARLY_END - 1]),
        "terminal": float(values[-1]),
    }


def compare_to_paper(values, paper):
    return {
        "median": float(np.median(values)),
        "quantiles_05_95": np.quantile(values, [0.05, 0.95]).tolist(),
        "paper": paper,
        "paper_midrank_percentile": percentile(values, paper),
    }


def target_counts(first_generations):
    hits = sorted(generation for generation in first_generations if generation is not None)
    population = len(first_generations)
    midpoint = (population + 1) // 2
    return {
        "searches": population,
        "hits_by_generation": {str(generation): sum(hit <= generation for hit in hits) for generation in LANDMARKS},
        "right_censored_at_100": population - len(hits),
        "median_first_generation": hits[midpoint - 1] if len(hits) >= midpoint else None,
    }


def setting(periodic):
    return "periodic" if periodic else "open"


def cross_domain(heldout_rows):
    """Pair the methods by search seed within each domain, then compare the domain gaps."""
    panels = {(domain, periodic, method): {} for domain, periodic in ARCHIVES for method in METHODS}
    for row in heldout_rows:
        if int(row.get("symmetry", 8)) != 8:
            continue
        key = (row["domain"], str(row["input_periodic"]).lower() == "true", row["method"])
        panels[key][int(row["search_seed"])] = float(row["final_quality"])

    results = {}
    for periodic in (True, False):
        differences = {
            domain: np.array([panels[domain, periodic, "ea"][seed] - panels[domain, periodic, "random"][seed]
                              for seed in SEARCH_SEEDS])
            for domain in DOMAIN_NAMES
        }
        results[setting(periodic)] = {
            "maze_ea_minus_random": float(differences["maze"].mean()),
            "zelda_ea_minus_random": float(differences["zelda"].mean()),
            "maze_minus_zelda": bootstrap_mean_difference(differences["maze"], differences["zelda"]),
        }
    return results


def load_trajectories(source):
    _, runs = load_source(source)
    return {method: [np.array([step["best_so_far"] for step in run["history"]]) for run in method_runs]
            for method, method_runs in runs.items()}


def paper_curves():
    curves = {}
    for domain, figure in PAPER_FIGURES.items():
        name, ticks = FIGURES[figure]
        curves[domain] = read_curves(RECORDS / name, ticks)
    return curves


def analyze(sources, heldout_rows):
    paper = paper_curves()
    panels, rows = {}, []
    for domain, periodic in ARCHIVES:
        curves = load_trajectories(sources[domain, periodic])
        # The Maze reward uses a floating-point denominator epsilon, so 0.875 can round just below the target.
        hit_threshold = TARGETS[domain] - (1e-8 if domain == "maze" else 0)
        for method, method_curves in curves.items():
            published = paper[domain][method]
            metrics = trajectory_metrics(published)
            panel = [{"domain": domain, "input_periodic": periodic, "method": method, "search_seed": seed,
                      **trajectory_metrics(values), "first_hit_generation": first_hit(values, hit_threshold)}
                     for seed, values in zip(SEARCH_SEEDS, method_curves, strict=True)]
            hits = target_counts([row["first_hit_generation"] for row in panel])
            panels[f"{domain}/{setting(periodic)}/{method}"] = {
                **{name: compare_to_paper([row[name] for row in panel], paper_value)
                   for name, paper_value in metrics.items()},
                "target": TARGETS[domain],
                "paper_target": paper_hit(domain, published),
                **hits,
            }
            rows.extend(panel)
    summary = {
        "search_seeds": SEARCH_SEEDS, "heldout_generation_seeds": GENERATION_SEEDS,
        "paper_figures": PAPER_FIGURES, "symmetry": 8, "output_periodic": False,
        "early_auc": "Arithmetic mean of best-so-far after each of the first 27 populations, with equal generation weights.",
        "numbering": "Paper generation 1 is archive generation 0; missing hits are right-censored at generation 100.",
        "trajectory_statistics": "Descriptive empirical intervals over search seeds; published scores are digitized from Fig. 2–3.",
        "cross_domain_statistics": "Exploratory 95% percentile bootstrap: pair EA and random by search seed within each domain, "
                                   "then resample domains independently (10,000 draws, RNG 2026).",
        "trajectories": panels, "heldout_cross_domain": cross_domain(heldout_rows),
    }
    return summary, rows


def write_analysis(output, sources, heldout_rows):
    output = Path(output)
    summary, rows = analyze(sources, heldout_rows)
    output.mkdir(parents=True)
    write_json(output / "paper_analysis.json", summary)
    write_csv(output / "paper_analysis_per_seed.csv", rows)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--runs-root", type=Path, default=RUNS,
                        help="directory containing the E17 and E34 search directories")
    parser.add_argument("--heldout", type=Path, default=RECORDS / "e34_input_periodic/per_seed.csv")
    args = parser.parse_args()
    sources = {key: args.runs_root / stem for key, stem in ARCHIVES.items()}
    with args.heldout.open(encoding="utf-8", newline="") as stream:
        write_analysis(args.output, sources, csv.DictReader(stream))


if __name__ == "__main__":
    main()
