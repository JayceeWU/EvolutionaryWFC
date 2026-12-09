"""E35: the E34 paper-curve fit on the unused search seeds 60-89, and whether the paper plots single runs.

Preregistered in doc/E35-preregistration.md before any of these searches ran. Each of the eight settings
repeats its E34 source configuration with only the search seeds changed. A step is a generation-to-generation
change of more than STEP in the best-so-far curve.
"""
import argparse
from datetime import datetime
from pathlib import Path
import shlex
import sys

import numpy as np

from .final_quality import METHODS, load_source
from .input_periodic import FIT, SOURCES
from .paper_comparison import percentile
from .paper_figures import FIGURES, read_curves, read_steps
from .common import first_hit, record, RECORDS, ROOT, RUNS, write_csv

SEEDS = list(range(60, 90))
SETTINGS = ((1, "periodic"), (1, "open"), (8, "periodic"), (8, "open"))
MAIN = (8, "periodic")
STEP = 0.001
DRAWS, RNG = 10_000, 2035
S1_MAX, S2_MAX = 15.0, 4
DISCRIMINATING = (("maze", "ea"), ("maze", "random"), ("zelda", "ea"))
NAME = "e35_fit_confirmation"


def stem(domain, symmetry, setting):
    return f"e35_{domain}_sym{symmetry}_{setting}"


def step_counts(curves):
    """Steps of each row of an (n, generations) array of best-so-far curves."""
    return (np.abs(np.diff(np.asarray(curves), axis=-1)) > STEP).sum(axis=-1)


def mean_curve_steps(curves, n):
    """Steps of DRAWS mean curves, each over n runs drawn without replacement."""
    curves = np.asarray(curves)
    picks = np.random.default_rng(RNG).random((DRAWS, len(curves))).argsort(axis=1)[:, :n]
    return step_counts(curves[picks].mean(axis=1))


def curves_of(runs):
    return np.array([[entry["best_so_far"] for entry in result["history"]] for result in runs])


def plateau_grid(paper_steps):
    """Distance of each Maze plateau to the nearest single-run score (1 + k/32) / 2."""
    return {series: [{"value": v, "path": int(round((2 * v - 1) * 32)),
                      "distance": v - (1 + round((2 * v - 1) * 32) / 32) / 2} for _, v in steps]
            for series, steps in paper_steps.items()}


def run(output, record_dir, command):
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    papers = {domain: read_curves(RECORDS / FIGURES[figure][0], FIGURES[figure][1])
              for domain, figure in (("maze", "Fig. 2 Maze"), ("zelda", "Fig. 3 Zelda"))}
    rows, groups, fit, main_curves = [], {}, {}, {}
    for symmetry, setting in SETTINGS:
        key = f"sym{symmetry}/{setting}"
        fit[key] = {}
        for domain in ("maze", "zelda"):
            _, old_runs = load_source(RUNS / SOURCES[(domain, symmetry)][setting == "open"])
            _, new_runs = load_source(RUNS / f"{stem(domain, symmetry, setting)}_go")
            readings, pooled = {}, {}
            for method in METHODS:
                paper = papers[domain][method]
                new = curves_of(new_runs[method])
                old = curves_of(old_runs[method])
                both = np.vstack([old, new])
                hits = [first_hit(c, 0.69) for c in new]
                steps = step_counts(new)
                for result, curve, hit, count in zip(new_runs[method], new, hits, steps):
                    rows.append({"domain": domain, "symmetry": symmetry, "input_periodic": setting == "periodic",
                                 "method": method, "search_seed": result["seed"], "initial": curve[0],
                                 "terminal": curve[-1], "first_at_069": hit, "steps": int(count)})
                for point, index in (("initial", 0), ("terminal", -1)):
                    readings[f"{method}_{point}"] = percentile(new[:, index], paper[index])
                    pooled[f"{method}_{point}"] = percentile(both[:, index], paper[index])
                groups[f"{domain}/{key}/{method}"] = {
                    "paper_initial": paper[0], "paper_terminal": paper[-1],
                    "median_initial": float(np.median(new[:, 0])), "median_terminal": float(np.median(new[:, -1])),
                    "by_generation_27": sum(h is not None and h <= 27 for h in hits),
                    "steps_median": float(np.median(steps))}
                if (symmetry, setting) == MAIN:
                    main_curves[(domain, method)] = new
            fit[key][domain] = {
                "paper_percentiles": readings, "consistent": all(FIT[0] <= p <= FIT[1] for p in readings.values()),
                "outside": sorted(k for k, p in readings.items() if not FIT[0] <= p <= FIT[1]),
                "pooled_percentiles_60": pooled,
                "pooled_consistent_60": all(FIT[0] <= p <= FIT[1] for p in pooled.values())}
        fit[key]["both_domains_consistent"] = all(fit[key][d]["consistent"] for d in ("maze", "zelda"))

    single_run = {}
    for (domain, method), curves in main_curves.items():
        paper_count = int(step_counts(papers[domain][method]))
        singles = step_counts(curves)
        entry = {"paper_steps": paper_count, "single_percentile": percentile(singles, paper_count),
                 "single_q05_q50_q95": [float(q) for q in np.percentile(singles, (5, 50, 95))], "means": {}}
        for n in (2, 3):
            means = mean_curve_steps(curves, n)
            entry["means"][n] = {"q10": float(np.percentile(means, 10)), "median": float(np.median(means)),
                                 "q90": float(np.percentile(means, 90)), "paper_percentile": percentile(means, paper_count)}
        entry["passes"] = (FIT[0] <= entry["single_percentile"] <= FIT[1] and paper_count < entry["means"][3]["q10"])
        entry["preregistered"] = (domain, method) in DISCRIMINATING
        single_run[f"{domain}/{method}"] = entry

    predictions = {
        "P1": fit["sym8/periodic"]["both_domains_consistent"], "P2": fit["sym8/open"]["both_domains_consistent"],
        "P3": not fit["sym1/periodic"]["both_domains_consistent"], "P4": not fit["sym1/open"]["both_domains_consistent"],
        "S1": all(fit[f"sym8/{s}"]["maze"]["paper_percentiles"]["ea_terminal"] <= S1_MAX for s in ("periodic", "open")),
        "S2": all(groups[f"zelda/sym8/{s}/ea"]["by_generation_27"] <= S2_MAX for s in ("periodic", "open")),
        "S3": all(single_run[f"{d}/{m}"]["passes"] for d, m in DISCRIMINATING)}
    predictions["confirmed"] = all(predictions[p] for p in ("P1", "P2", "P3", "P4"))
    headline = ("P1-P4 " + ("all hold" if predictions["confirmed"] else "not all hold: " + ", ".join(
        p for p in ("P1", "P2", "P3", "P4") if not predictions[p])) + "; " +
        ", ".join(f"{p} {'holds' if predictions[p] else 'fails'}" for p in ("S1", "S2", "S3")))

    output.mkdir(parents=True)
    write_csv(output / "per_seed.csv", rows)
    return record(output, record_dir, NAME, {
        "started": started, "note": "Preregistered E34 paper-curve fit on unused search seeds 60-89",
        "output": output.resolve().relative_to(ROOT).as_posix(), "preregistration": "doc/E35-preregistration.md",
        "search_seeds": SEEDS, "fit_interval": list(FIT), "step_threshold": STEP, "mean_draws": DRAWS, "rng": RNG,
        "headline": headline, "predictions": predictions, "fit": fit, "groups": groups, "single_run": single_run,
        "maze_plateaus": plateau_grid(read_steps(RECORDS / FIGURES["Fig. 2 Maze"][0], FIGURES["Fig. 2 Maze"][1])),
        "new_searches": 2 * 2 * len(SETTINGS) * len(SEEDS),
    }, ("per_seed.csv",), command)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--record-dir", type=Path)
    args = parser.parse_args()
    summary = run(args.output, args.record_dir, shlex.join(["python", "-m", "Python.EA.fit_confirmation", *sys.argv[1:]]))
    print(summary["headline"])


if __name__ == "__main__":
    main()
