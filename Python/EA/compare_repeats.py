"""E15: final quality of elites found with k repeated evaluations per individual (paper's future work).

Each source is a `python -m Python.EA` run with --repeats k and 100 / k generations, so every run spends
the same 1,000 evaluations. Elites are never reselected: each run's elite is regenerated and scored once
per fixed WFC seed 0-29, as in E12. Run from EWFC:

    python -m Python.EA.compare_repeats --output runs/e15_repeated_evaluation
"""
import argparse
import json
import shlex
import sys
from datetime import datetime
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from Python.WFC import Config
from Python.evaluation import evaluate_maze, evaluate_zelda
from .plot import COLORS, LABELS
from .common import archive_files, git_state, read_json, ROOT, RUNS, stats, write_csv, write_json

REPEATS = (1, 2, 5, 10)
SEEDS = list(range(30))
BUDGET = 1000
DOMAINS = {"maze": ("e13_maze_repeats", "Maze periodic"), "zelda": ("e14_zelda_repeats", "Zelda")}
EVALUATE = {"maze": evaluate_maze, "zelda": evaluate_zelda}


def final_quality(run, domain):
    """Regenerate the elite once per fixed seed; failures score 0 as in the search."""
    genotype = np.asarray(run["best"]["genotype"])
    config = Config(**run["config"]["wfc"])
    scores, failures = [], 0
    for seed in SEEDS:
        e = EVALUATE[domain](genotype, seed=seed, config=config)
        scores.append(e.fitness)
        failures += e.status != "success"
    return {"scores": scores, "mean": float(np.mean(scores)), "std": float(np.std(scores)),
            "success_rate": (len(SEEDS) - failures) / len(SEEDS)}


def bootstrap_mean_difference(values, baseline, draws=10000, seed=2026):
    """Difference of means (values - baseline) with a 95% percentile bootstrap interval; runs are unpaired."""
    rng = np.random.default_rng(seed)
    a, b = np.asarray(values), np.asarray(baseline)
    diffs = rng.choice(a, (draws, len(a))).mean(axis=1) - rng.choice(b, (draws, len(b))).mean(axis=1)
    return {"difference": float(a.mean() - b.mean()),
            "ci95": [float(np.quantile(diffs, .025)), float(np.quantile(diffs, .975))]}


def plot(path, results):
    width, height = 760, 520
    canvas = Image.new("RGB", (width * len(results), height), "white")
    draw = ImageDraw.Draw(canvas)
    font, title = ImageFont.load_default(16), ImageFont.load_default(21)
    for panel, (domain, data) in enumerate(results.items()):
        rows = data["rows"]
        values = [r[key] for r in rows for key in ("final_mean", "search_best")]
        lo, hi = np.floor(min(values) * 10) / 10, min(np.ceil(max(values) * 10) / 10, 1.0)
        x0, x1, y0, y1 = panel * width + 75, (panel + 1) * width - 20, 70, 420
        sy = lambda v: y1 - (y1 - y0) * (v - lo) / (hi - lo)
        draw.text(((x0 + x1) / 2, 28), f"{DOMAINS[domain][1].split()[0]}: final quality vs. repeats k",
                  font=title, fill="black", anchor="mm")
        for tick in np.arange(lo, hi + 1e-9, 0.1):
            draw.line((x0, sy(tick), x1, sy(tick)), fill=(225, 225, 225))
            draw.text((x0 - 10, sy(tick)), f"{tick:.1f}", font=font, fill="black", anchor="rm")
        for i, k in enumerate(REPEATS):
            center = x0 + (x1 - x0) * (i + .5) / len(REPEATS)
            for j, method in enumerate(("ea", "random")):
                x, color = center + (j - .5) * 70, COLORS[method]
                finals = [r["final_mean"] for r in rows if r["k"] == k and r["method"] == method]
                s = stats(finals)
                draw.line((x, sy(s["min"]), x, sy(s["max"])), fill=color, width=2)
                draw.rectangle((x - 22, sy(s["q75"]), x + 22, sy(s["q25"])), outline=color, width=3)
                draw.line((x - 22, sy(s["median"]), x + 22, sy(s["median"])), fill=color, width=3)
                for n, v in enumerate(finals):
                    dx = ((n * 7) % 15 - 7) * 2
                    draw.ellipse((x + dx - 2, sy(v) - 2, x + dx + 2, sy(v) + 2), fill=color)
                search = float(np.median([r["search_best"] for r in rows if r["k"] == k and r["method"] == method]))
                ys = sy(search)
                draw.polygon([(x, ys - 7), (x + 7, ys), (x, ys + 7), (x - 7, ys)], outline=color, width=2)
            draw.text((center, y1 + 14), f"k = {k}", font=font, fill="black", anchor="mt")
            draw.text((center, y1 + 34), f"{BUDGET // (10 * k)} gens", font=font, fill=(90, 90, 90), anchor="mt")
        draw.rectangle((x0, y0, x1, y1), outline="black")
        for j, method in enumerate(("ea", "random")):
            lx = x0 + 10 + j * 200
            draw.rectangle((lx, y0 + 10, lx + 22, y0 + 24), outline=COLORS[method], width=3)
            draw.text((lx + 30, y0 + 17), LABELS[method], font=font, fill="black", anchor="lm")
    draw.text((canvas.width / 2, height - 22), "Boxes: final quality of each run's elite (mean over WFC seeds 0-29), "
              "30 search seeds; diamond: median search-time fitness of the same elites", font=font,
              fill="black", anchor="mm")
    canvas.save(path)


def compare_repeats(sources, output, *, record_dir=None, name="e15_repeated_evaluation", command="Python API"):
    output = Path(output)
    output.mkdir(parents=True)
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    results, all_rows = {}, []
    for domain in DOMAINS:
        rows, groups = [], {}
        for k in REPEATS:
            folder = Path(sources[domain][k])
            for method in ("ea", "random"):
                for seed in SEEDS:
                    run = read_json(folder / method / f"seed_{seed}" / "run.json")
                    clock = perf_counter()
                    final = final_quality(run, domain)
                    rows.append({"domain": domain, "k": k, "generations": BUDGET // (10 * k), "method": method,
                                 "search_seed": seed, "search_best": run["best"]["fitness"],
                                 "final_mean": final["mean"], "final_std": final["std"],
                                 "final_success_rate": final["success_rate"],
                                 "optimism": run["best"]["fitness"] - final["mean"],
                                 "final_seconds": perf_counter() - clock})
        baseline = {m: [r["final_mean"] for r in rows if r["k"] == 1 and r["method"] == m] for m in ("ea", "random")}
        for k in REPEATS:
            for method in ("ea", "random"):
                subset = [r for r in rows if r["k"] == k and r["method"] == method]
                finals = [r["final_mean"] for r in subset]
                groups[f"k{k}_{method}"] = {
                    "k": k, "method": method, "generations": BUDGET // (10 * k),
                    "search_best": stats([r["search_best"] for r in subset]),
                    "final_quality": stats(finals),
                    "optimism": stats([r["optimism"] for r in subset]),
                    "final_success_rate_mean": float(np.mean([r["final_success_rate"] for r in subset])),
                    "vs_k1": None if k == 1 else bootstrap_mean_difference(finals, baseline[method])}
        results[domain] = {"rows": rows, "groups": groups}
        all_rows += rows
    plot(output / "final_quality.png", results)
    write_csv(output / "per_seed.csv", all_rows)
    summary = {"name": name, "command": command, "started": started,
               "finished": datetime.now().astimezone().isoformat(timespec="seconds"), "git": git_state(),
               "note": "Repeated evaluation per individual under a fixed 1000-evaluation budget; no reselection",
               "domain": "maze+zelda", "repeats": list(REPEATS), "search_seeds": SEEDS, "generation_seeds": SEEDS,
               "budget": BUDGET, "output": str(output.resolve().relative_to(ROOT)),
               "sources": {d: {str(k): str(Path(p).resolve().relative_to(ROOT)) for k, p in s.items()}
                           for d, s in sources.items()},
               "results": {d: {"groups": r["groups"]} for d, r in results.items()},
               "policy": {"selection": "original search elite; never reselected by final quality",
                          "final_quality": "mean over one generation per WFC seed 0-29, failures score 0",
                          "optimism": "elite's search-time fitness minus its final quality",
                          "vs_k1": "difference of means against k=1, 95% percentile bootstrap (10,000 draws, "
                                   "unpaired, rng 2026)",
                          "scope": "fixed generation seeds 0-29; same seeds as E08/E12, no held-out claim"}}
    write_json(output / "summary.json", summary)
    archive_files(output, record_dir, name, "summary.json", "per_seed.csv", "final_quality.png")
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for domain, (prefix, _) in DOMAINS.items():
        parser.add_argument(f"--{domain}-prefix", type=Path, default=RUNS / prefix,
                            help=f"source directories are <prefix><k>, default runs/{prefix}<k>")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--record-dir", type=Path)
    parser.add_argument("--name", default="e15_repeated_evaluation")
    args = parser.parse_args(argv)
    sources = {d: {k: Path(f"{getattr(args, d + '_prefix')}{k}") for k in REPEATS} for d in DOMAINS}
    summary = compare_repeats(sources, args.output, record_dir=args.record_dir, name=args.name,
                              command=shlex.join(["python", "-m", "Python.EA.compare_repeats",
                                                  *(sys.argv[1:] if argv is None else argv)]))
    print(json.dumps({d: {g: round(v["final_quality"]["median"], 4) for g, v in r["groups"].items()}
                      for d, r in summary["results"].items()}, indent=2))


if __name__ == "__main__":
    main()
