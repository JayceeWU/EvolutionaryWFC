"""E24 compares direct maps and WFC inputs under four optimizers and matched score budgets.

Generate sources with `python -m Python.EA.run_algorithms`; reuse their original search elites.
WFC final quality uses generation seeds 30–59. Direct maps are scored deterministically.
"""
import argparse
import json
import shlex
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .compare_repeats import bootstrap_mean_difference
from .final_quality import Panel
from .go_final_quality import prefetch_go
from .run_algorithms import CONDITIONS, DOMAINS, REPRESENTATIONS, SEEDS, read_runs, searches
from .common import archive_files, git_state, ROOT, stats, write_csv, write_json

PANEL = range(30, 60)
LABELS = {"ea": "Paper EA", "random": "Random", "es": "ES", "ga": "GA"}
COLORS = {"ea": (31, 119, 180), "random": (114, 114, 114), "es": (24, 125, 60), "ga": (204, 64, 40)}
REPS = {"direct": "Direct maps", "wfc_symmetry1": "WFC symmetry 1", "wfc_symmetry8": "WFC symmetry 8"}


def curve(summary, method):
    data = summary["methods"][method]["curves"]
    scores = data["best_so_far_mean"]
    if "evaluations" in data:
        return data["evaluations"], scores
    population = summary["config"]["population"]
    return [(g + 1) * population for g in range(len(scores))], scores


def axis(draw, x0, y0, x1, y1, lower, upper, name, font, title):
    draw.text(((x0 + x1) / 2, y0 - 25), name, font=title, fill="black", anchor="mm")
    for value in np.arange(lower, upper + 1e-8, 0.1):
        y = y1 - (y1 - y0) * (value - lower) / (upper - lower)
        draw.line((x0, y, x1, y), fill=(229, 229, 229))
        draw.text((x0 - 7, y), f"{value:.1f}", font=font, fill="black", anchor="rm")
    draw.rectangle((x0, y0, x1, y1), outline=(125, 125, 125))
    return lambda value: y1 - (y1 - y0) * (value - lower) / (upper - lower)


def legend(draw, y, font):
    for i, (method, label) in enumerate(LABELS.items()):
        x = 260 + i * 245
        draw.line((x, y, x + 32, y), fill=COLORS[method], width=3)
        draw.text((x + 40, y), label, fill="black", font=font, anchor="lm")


def score_bounds(minimum, maximum):
    lower = min(float(np.floor(minimum * 10) / 10), 0.9)
    upper = max(float(np.ceil(maximum * 10) / 10), lower + 0.1)
    return lower, min(upper, 1.0)


def plot_curves(path, curves):
    width, height = 480, 320
    image = Image.new("RGB", (3 * width, 2 * height + 50), "white")
    draw = ImageDraw.Draw(image)
    font, title = ImageFont.load_default(14), ImageFont.load_default(17)
    for j, domain in enumerate(DOMAINS):
        scores = [s for (d, _, _), (_, ys) in curves.items() if d == domain for s in ys]
        lower, upper = score_bounds(min(scores), max(scores))
        for i, rep in enumerate(REPRESENTATIONS):
            x0, y0, x1, y1 = i * width + 56, j * height + 52, (i + 1) * width - 24, (j + 1) * height - 48
            selected = {method: curves[domain, rep, method] for method in LABELS}
            y = axis(draw, x0, y0, x1, y1, lower, upper, f"{domain.title()} · {REPS[rep]}", font, title)

            def x(value):
                return x0 + (x1 - x0) * value / 10000

            for e in (0, 2500, 5000, 7500, 10000):
                draw.text((x(e), y1 + 7), f"{e:,}", font=font, fill="black", anchor="ma")
            for method, (xs, ys) in selected.items():
                draw.line([(x(e), y(s)) for e, s in zip(xs, ys)], fill=COLORS[method], width=2)
    legend(draw, 2 * height + 4, font)
    draw.text((image.width / 2, 2 * height + 32), "Mean search-time best vs. raw evaluations · population 100",
              font=font, fill="black", anchor="mm")
    image.save(path)


def plot_final(path, rows):
    width, height = 480, 320
    image = Image.new("RGB", (3 * width, 2 * height + 50), "white")
    draw = ImageDraw.Draw(image)
    font, title = ImageFont.load_default(14), ImageFont.load_default(17)
    for j, domain in enumerate(DOMAINS):
        selected = [r for r in rows if r["domain"] == domain]
        lower, upper = score_bounds(min(r["final_q25"] for r in selected), max(r["final_q75"] for r in selected))
        for i, (population, budget) in enumerate(CONDITIONS):
            x0, y0, x1, y1 = i * width + 56, j * height + 52, (i + 1) * width - 24, (j + 1) * height - 48
            name = f"{domain.title()} · p={population}, {budget:,} evaluations"
            y = axis(draw, x0, y0, x1, y1, lower, upper, name, font, title)
            subset = [r for r in selected if (r["population"], r["budget"]) == (population, budget)]
            dx = (x1 - x0) / len(REPS)
            for k, (rep, label) in enumerate(REPS.items()):
                mid = x0 + (k + 0.5) * dx
                draw.text((mid, y1 + 8), label, font=font, fill="black", anchor="ma")
                by_method = {r["algorithm"]: r for r in subset if r["representation"] == rep}
                for m, method in enumerate(LABELS):
                    r = by_method[method]
                    x = mid + (m - 1.5) * 19
                    ym = y(r["final_median"])
                    color = COLORS[method]
                    draw.line((x, y(r["final_q25"]), x, y(r["final_q75"])), fill=color, width=2)
                    draw.ellipse((x - 4, ym - 4, x + 4, ym + 4), fill=color)
    legend(draw, 2 * height + 4, font)
    draw.text((image.width / 2, 2 * height + 32), "Median and interquartile range of final elite quality · WFC seeds 30 to 59",
              font=font, fill="black", anchor="mm")
    image.save(path)


def direct_requirements(domain, run):
    score = run["best"]["evaluation"]["score"]
    if domain == "maze":
        return score["regions"] == 1, score["path"]
    return (score["players"] == score["keys"] == score["doors"] == 1 and score["player_key"] > 0
            and score["key_door"] > 0), None


def compare(output, *, record_dir=None, name="e24_algorithm_comparison", workers=1, executable=None,
            command="Python API"):
    output = Path(output)
    output.mkdir(parents=True)
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    inputs, items = {}, []
    for source in searches():
        summary, methods = read_runs(source, source.folder, SEEDS)
        inputs[source] = (summary, methods)
        if source.representation != "direct":
            items.extend((source.domain_name, r["best"]["genotype"], r["config"]["wfc"])
                         for rs in methods.values() for r in rs)
    panel = Panel(PANEL)
    if executable is None:
        panel.prefetch(items, workers)
    else:
        prefetch_go(panel, items, executable, workers)

    rows, per_run, curves, finals = [], [], {}, {}
    for source, (summary, methods) in inputs.items():
        direct = source.representation == "direct"
        for method, runs in methods.items():
            condition = {"domain": source.domain, "representation": source.representation, "algorithm": method,
                         "population": source.population, "budget": source.budget}
            group = []
            for run in runs:
                search = run["best"]["fitness"]
                if direct:
                    qualifies, path = direct_requirements(source.domain, run)
                    final, success = search, 1.0
                else:
                    quality = panel.quality(source.domain_name, run["best"]["genotype"], run["config"]["wfc"])
                    final, success = quality["mean"], quality["success_rate"]
                    qualifies = path = None
                group.append(condition | {"search_seed": run["seed"], "search_best": search, "final_quality": final,
                                           "final_generation_success": success, "direct_qualifies": qualifies,
                                           "direct_maze_path": path})
            per_run.extend(group)
            values = [r["final_quality"] for r in group]
            finals[source.domain, source.representation, method, source.population, source.budget] = values
            rows.append(condition | {f"final_{key}": value for key, value in stats(values).items()} |
                        {"search_median": float(np.median([r["search_best"] for r in group])),
                         "final_generation_success": float(np.mean([r["final_generation_success"] for r in group])),
                         "direct_qualification_rate": float(np.mean([r["direct_qualifies"] for r in group]))
                         if direct else None})
            if source.budget == 10000:
                curves[source.domain, source.representation, method] = curve(summary, method)

    contrasts, best = [], {}
    for domain in DOMAINS:
        for population, budget in CONDITIONS:
            for rep in REPRESENTATIONS:
                eligible = [r for r in rows if (r["domain"], r["representation"], r["population"], r["budget"])
                            == (domain, rep, population, budget)]
                best[f"{domain}/p{population}/b{budget}/{rep}"] = max(eligible, key=lambda r: r["final_mean"])
            for rep in REPRESENTATIONS[1:]:
                for method in LABELS:
                    a = finals[domain, "direct", method, population, budget]
                    b = finals[domain, rep, method, population, budget]
                    contrasts.append({"domain": domain, "algorithm": method, "population": population, "budget": budget,
                                      "wfc_representation": rep} | bootstrap_mean_difference(a, b))

    write_csv(output / "table.csv", rows)
    write_csv(output / "per_run.csv", per_run)
    write_csv(output / "curves.csv", [{"domain": domain, "representation": rep, "algorithm": method,
                                       "evaluations": x, "mean_search_best": y}
                                      for (domain, rep, method), (xs, ys) in curves.items() for x, y in zip(xs, ys)])
    plot_final(output / "algorithms.png", rows)
    plot_curves(output / "curves.png", curves)
    summary = {"name": name, "command": command, "started": started,
               "finished": datetime.now().astimezone().isoformat(timespec="seconds"), "git": git_state(),
               "note": "Representation and optimizer comparison with matched evaluation budgets",
               "output": str(output.resolve().relative_to(ROOT)), "generation_seeds": list(PANEL), "search_seeds": list(SEEDS),
               "counts": {"conditions": len(rows), "search_runs": len(per_run),
                          "raw_search_evaluations": sum(r["budget"] for r in per_run),
                          "unique_wfc_elites_evaluated": len(panel.cache)},
               "sources": [s._asdict() | {"folder": str(s.folder.relative_to(ROOT)), "historical": s.historical} for s in inputs],
               "table": rows, "best_by_mean": best, "direct_minus_wfc": contrasts,
               "policy": {"holdout_engine": "Go" if executable else "Python",
                          "final_quality": "Original elite; WFC mean over seeds 30–59 with failures scoring zero; "
                                           "direct deterministic score",
                          "direct_qualification": "Maze one floor region; Zelda exactly one player, key and door with both paths",
                          "confidence_intervals": "Matched algorithm and configuration; difference of means, unpaired "
                                                  "95% percentile bootstrap, 10,000 draws, rng 2026",
                          "curves": "Search-time best, not a held-out trajectory; population 100, budget 10,000"}}
    write_json(output / "summary.json", summary)
    archive_files(output, record_dir, name, "summary.json", "table.csv", "per_run.csv", "curves.csv", "algorithms.png", "curves.png")
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--record-dir", type=Path)
    parser.add_argument("--name", default="e24_algorithm_comparison")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--go-scorer", type=Path, help="optional path to compiled Go cmd/finalquality")
    args = parser.parse_args(argv)
    summary = compare(args.output, record_dir=args.record_dir, name=args.name, workers=args.workers,
                      executable=args.go_scorer, command=shlex.join(["python", "-m", "Python.EA.compare_algorithms",
                                                                    *(sys.argv[1:] if argv is None else argv)]))
    print(json.dumps(summary["best_by_mean"], indent=2))


if __name__ == "__main__":
    main()
