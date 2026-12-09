"""Compare E27 resampling and the E13/E14/E23 fixed-k elites on unseen generation seeds."""

import argparse
import json
import shlex
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .adaptive import METHODS
from .compare_repeats import REPEATS, bootstrap_mean_difference
from .final_quality import Panel, genotype_key, load_source
from .go_final_quality import prefetch_go
from .common import git_state, ROOT, RUNS, stats, write_csv, write_json

BUDGET = 1000
SEARCH_SEEDS = list(range(30))
PANEL_SEEDS = range(30, 60)
DOMAINS = ("maze", "zelda")
SYMMETRIES = (1, 8)
FIXED = {f"k{k}": k for k in REPEATS}
LABELS = {"k1": "k=1", "k2": "k=2", "k5": "k=5", "k10": "k=10", "cumulative": "Cumulative", "racing": "Racing"}


def fixed_folder(domain, symmetry, k):
    if symmetry == 8:
        return RUNS / f"go_e23_{domain}_symmetry8_repeats{k}"
    experiment = {"maze": 13, "zelda": 14}[domain]
    return RUNS / f"go_e{experiment}_{domain}_repeats{k}"


def sources():
    for domain in DOMAINS:
        for symmetry in SYMMETRIES:
            for label, k in FIXED.items():
                folder = fixed_folder(domain, symmetry, k)
                yield domain, symmetry, label, folder, load_source(folder, ("ea",))[1]["ea"]
            folder = RUNS / f"e27_adaptive_{domain}_sym{symmetry}"
            for label, rs in load_source(folder, METHODS)[1].items():
                yield domain, symmetry, label, folder, rs


def contrasts_by_condition(values):
    return {condition: {f"{method}_minus_{ref}": bootstrap_mean_difference(v[method], v[ref])
                        for method in METHODS for ref in FIXED} |
            {"racing_minus_cumulative": bootstrap_mean_difference(v["racing"], v["cumulative"])}
            for condition, v in values.items()}


def draw_quality(path, groups):
    width, height = 510, 285
    image = Image.new("RGB", (2 * width, 2 * height + 38), "white")
    draw = ImageDraw.Draw(image)
    font, heading = ImageFont.load_default(14), ImageFont.load_default(18)
    for i, domain in enumerate(DOMAINS):
        for j, symmetry in enumerate(SYMMETRIES):
            x0, x1 = j * width + 60, (j + 1) * width - 22
            y0, y1 = i * height + 50, (i + 1) * height - 46
            condition = groups[f"{domain}/sym{symmetry}"]
            bounds = [row["final_quality"] for row in condition.values()]
            lower = np.floor(min(q["q25"] for q in bounds) * 20) / 20
            upper = max(lower + 0.10, np.ceil(max(q["q75"] for q in bounds) * 20) / 20)

            def y(value):
                return y1 - (y1 - y0) * (value - lower) / (upper - lower)

            draw.text(((x0 + x1) / 2, y0 - 26), f"{domain.title()} · symmetry {symmetry}",
                      font=heading, fill="black", anchor="mm")
            for value in np.arange(lower, upper + 1e-7, 0.05):
                draw.line((x0, y(value), x1, y(value)), fill=(228, 228, 228))
                draw.text((x0 - 7, y(value)), f"{value:.2f}", font=font, fill="black", anchor="rm")
            draw.rectangle((x0, y0, x1, y1), outline=(120, 120, 120))
            for k, (label, title) in enumerate(LABELS.items()):
                q = condition[label]["final_quality"]
                x = x0 + (x1 - x0) * (k + 0.5) / len(LABELS)
                color = {"cumulative": (25, 105, 119), "racing": (144, 49, 112)}.get(label, (93, 93, 93))
                m = y(q["median"])
                draw.line((x, y(q["q25"]), x, y(q["q75"])), fill=color, width=3)
                draw.ellipse((x - 4, m - 4, x + 4, m + 4), fill=color)
                draw.text((x, y1 + 8), title, font=font, fill="black", anchor="ma")
    draw.text((image.width / 2, 2 * height + 13), "Median and interquartile range · 1,000 raw calls · held-out seeds 30-59",
              font=font, fill="black", anchor="mm")
    image.save(path)


def compare(output, *, workers=1, executable=None, command="Python API"):
    output = Path(output).resolve()
    output.mkdir(parents=True)
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    inputs = list(sources())
    items = [(run["domain"], run["best"]["genotype"], run["config"]["wfc"])
             for _, _, _, _, rs in inputs for run in rs]
    panel = Panel(PANEL_SEEDS)
    if executable is None:
        panel.prefetch(items, workers)
    else:
        prefetch_go(panel, items, executable, workers)
    rows, groups, values, manifests = [], {}, {}, {}
    for domain, symmetry, strategy, path, runs in inputs:
        condition = f"{domain}/sym{symmetry}"
        groups.setdefault(condition, {})
        manifests.setdefault(condition, {})[strategy] = str(path.relative_to(ROOT))
        final, success_rates, search = [], [], []
        for run in runs:
            genotype = run["best"]["genotype"]
            quality = panel.quality(run["domain"], genotype, run["config"]["wfc"])
            final.append(quality["mean"])
            search.append(run["best"]["fitness"])
            success_rates.append(quality["success_rate"])
            rows.append({"domain": domain, "symmetry": symmetry, "strategy": strategy, "search_seed": run["seed"],
                         "genotype": genotype_key(genotype), "evaluations": run["evaluations"],
                         "search_fitness": search[-1], "final_quality": final[-1],
                         "final_generation_success": success_rates[-1]})
        values.setdefault(condition, {})[strategy] = final
        groups[condition][strategy] = {"runs": len(runs), "final_quality": stats(final), "search_fitness": stats(search),
                                       "final_generation_success": float(np.mean(success_rates)),
                                       "search_minus_holdout": stats(np.asarray(search) - np.asarray(final))}
    summary = {"name": "e27_adaptive_reevaluation", "note": "Equal raw WFC call budget for elite resampling strategies",
               "command": command, "started": started, "finished": datetime.now().astimezone().isoformat(timespec="seconds"),
               "output": str(output.relative_to(ROOT)), "git": git_state(), "population": 10, "budget": BUDGET,
               "search_seeds": SEARCH_SEEDS, "generation_seeds": list(PANEL_SEEDS), "sources": manifests,
               "groups": groups, "contrasts": contrasts_by_condition(values),
               "policy": {"holdout_engine": "Go" if executable is not None else "Python",
                          "fixed": "Paper EA; k=1,2,5,10 with 100,50,20,10 generations respectively",
                          "adaptive": "50 generations; 1 WFC call per slot plus 10 extra per generation",
                          "cumulative": "Pool samples by genotype across generations; all extra samples go to the incumbent",
                          "racing": "Incumbent and up to two distinct challengers; one extra each, then mean + "
                                    "sqrt(log(20)/(2*n)); choose highest final mean among raced candidates",
                          "final_quality": "Regenerate each original selected genotype once per held-out seed; failures score 0",
                          "contrasts": "Difference of means, unpaired 95% percentile bootstrap, 10,000 draws, rng 2026"}}
    write_csv(output / "per_seed.csv", rows)
    write_json(output / "summary.json", summary)
    draw_quality(output / "final_quality.png", groups)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--go-scorer", type=Path)
    args = parser.parse_args()
    summary = compare(args.output, workers=args.workers, executable=args.go_scorer,
                      command=shlex.join(["python", "-m", "Python.EA.compare_adaptive", *sys.argv[1:]]))
    print(json.dumps({name: {method: row["final_quality"]["median"] for method, row in methods.items()}
                      for name, methods in summary["groups"].items()}, indent=2))


if __name__ == "__main__":
    main()
