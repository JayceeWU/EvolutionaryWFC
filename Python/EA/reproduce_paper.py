"""Reproduce the paper's experiment (E17) from a clean checkout with one command.

Builds the Go tools, runs 30 EA and 30 random searches per domain in the main setting (4x4 input, 2x2 patterns,
symmetry 8, wrapping input, non-wrapping output; search seeds 0-29), regenerates every frozen elite once per
generation seed 30-59, and writes per_seed.csv, summary.json, the paper-curve comparison and representative maps.
"""

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

import numpy as np

from Python.WFC import Config
from .compare_repeats import bootstrap_mean_difference
from .final_quality import METHODS, Panel, load_source
from .go_final_quality import prefetch_go
from .paper_comparison import paper_comparison
from .paper_maps import write_representatives
from .search import SearchConfig
from .common import first_hit, git_state, ROOT, stats, write_csv, write_json


SEARCH_SEEDS = range(30)
GENERATION_SEEDS = range(30, 60)
CONFIG = SearchConfig(population=10, generations=100, tournament=3, min_mutations=1, max_mutations=5,
                      std_reference=.25, initial_p=.5, p_decay=.9, p_min=.1, p_max=1., repeats=1,
                      mutation_count_rule="inverse-std", p_adaptation_rule="best-so-far",
                      wfc=Config(pattern_size=2, input_periodic=True, output_periodic=False, symmetry=8))
EVALUATIONS = CONFIG.population * CONFIG.generations
QUALIFICATION = {"maze": "connected", "zelda": "solvable"}


def search_command(executable, domain, output):
    settings = ("-size", "8", "-path-target", "32") if domain == "maze" else (
        "-tiles", "8", "-enemy-range", "1:25", "-path-target", "128")
    return [str(executable), "-domain", domain, *settings, "-method", "both", "-representation", "wfc",
            "-genotype-size", "4", "-pattern-size", "2", "-symmetry", "8", "-input-periodic=true",
            "-output-periodic=false", "-max-steps", "-1", "-population", "10", "-generations", "100",
            "-tournament", "3", "-min-mutations", "1", "-max-mutations", "5", "-std-reference", "0.25",
            "-p-decay", "0.9", "-p-min", "0.1", "-p-max", "1", "-repeats", "1",
            "-mutation-count-rule", "inverse-std", "-p-adaptation-rule", "best-so-far",
            "-cache-unchanged=false", "-tournament-replacement=false", "-random-keep-best", "none",
            "-seed-range", f"{SEARCH_SEEDS.start}:{SEARCH_SEEDS.stop}", "-output", str(output)]


def evaluate_heldout(searches, executable, workers):
    panel = Panel(GENERATION_SEEDS)
    items = [(run["domain"], run["best"]["genotype"], run["config"]["wfc"])
             for methods in searches.values() for runs in methods.values() for run in runs]
    prefetch_go(panel, items, executable, workers)

    rows, groups = [], {}
    for domain, methods in searches.items():
        group = {}
        qualification = QUALIFICATION[domain]
        for method, runs in methods.items():
            method_rows = []
            for run in runs:
                history = run["history"]
                curve = [step["best_so_far"] for step in history]
                result = panel.quality(run["domain"], run["best"]["genotype"], run["config"]["wfc"])
                method_rows.append({
                    "domain": domain, "symmetry": CONFIG.wfc.symmetry,
                    "input_periodic": CONFIG.wfc.input_periodic, "method": method, "search_seed": run["seed"],
                    "initial": curve[0], "terminal": curve[-1], "first_at_069": first_hit(curve, 0.69),
                    "search_success": float(np.mean([step["success_rate"] for step in history])),
                    "final_quality": result["mean"], "generation_success": result["success_rate"],
                    "qualification_rate": result["qualifications"][qualification] / len(GENERATION_SEEDS),
                })
            rows.extend(method_rows)
            group[method] = {field: stats([row[field] for row in method_rows])
                             for field in ("initial", "terminal", "search_success", "final_quality",
                                           "generation_success", "qualification_rate")}
            group[method]["runs"] = len(method_rows)
        group["qualification"] = qualification
        group["ea_minus_random"] = {
            field: bootstrap_mean_difference(
                *([row[field] for row in rows if (row["domain"], row["method"]) == (domain, method)]
                  for method in METHODS))
            for field in ("final_quality", "qualification_rate")
        }
        groups[domain] = group
    return rows, groups


def reproduce(output, *, workers=4, command="Python API"):
    output = Path(output).resolve()
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    output.mkdir(parents=True)
    sources = {domain: output / domain for domain in QUALIFICATION}
    build = output / "build"
    build.mkdir()
    suffix = ".exe" if os.name == "nt" else ""
    ea = build / f"ea{suffix}"
    finalquality = build / f"finalquality{suffix}"
    for executable, target in ((ea, "ea"), (finalquality, "finalquality")):
        subprocess.run(["go", "build", "-o", str(executable), f"./cmd/{target}"],
                       cwd=ROOT / "Go", check=True)
    for domain, folder in sources.items():
        subprocess.run(search_command(ea, domain, folder), cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
    searches = {domain: load_source(folder)[1] for domain, folder in sources.items()}
    rows, groups = evaluate_heldout(searches, finalquality, workers)
    ea.unlink()
    finalquality.unlink()
    build.rmdir()

    write_csv(output / "per_seed.csv", rows)
    paper_comparison(output, preset="symmetry8", filename="paper_comparison.png",
                     source_paths=[folder / "summary.json" for folder in sources.values()])
    representatives = write_representatives(output / "representative_levels.png", sources, rows)
    summary = {
        "name": "paper_e17", "command": command, "started": started,
        "finished": datetime.now().astimezone().isoformat(timespec="seconds"), "git": git_state(),
        "output": output.relative_to(ROOT).as_posix(), "config": CONFIG.metadata(), "genotype_shape": [4, 4],
        "search_seeds": list(SEARCH_SEEDS), "generation_seeds": list(GENERATION_SEEDS),
        "evaluations_per_search": EVALUATIONS, "search_runs": len(rows),
        "heldout_attempts": len(rows) * len(GENERATION_SEEDS),
        "sources": {domain: folder.relative_to(ROOT).as_posix() for domain, folder in sources.items()},
        "groups": groups, "representatives": representatives,
        "policy": {
            "settings": "E17 reconstruction: symmetry 8, periodic input, non-periodic output",
            "heldout": "Regenerate each frozen search elite once per generation seed, scoring failures as zero.",
            "qualification": "Maze has one traversable region; Zelda is statically solvable",
            "contrasts": "mean EA minus random, 95% unpaired percentile bootstrap (10,000 draws, seed 2026)",
        },
    }
    write_json(output / "summary.json", summary)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="new run directory inside the checkout")
    parser.add_argument("--workers", type=int, default=4, help="parallel Go workers for held-out generation")
    args = parser.parse_args(argv)
    cmd = shlex.join(["python", "-m", "Python.EA.reproduce_paper", *(sys.argv[1:] if argv is None else argv)])
    summary = reproduce(args.output, workers=args.workers, command=cmd)
    print(json.dumps({"output": summary["output"], "search_runs": summary["search_runs"],
                      "heldout_attempts": summary["heldout_attempts"]}, indent=2))


if __name__ == "__main__":
    main()
