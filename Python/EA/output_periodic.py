"""E28: compare output wrap settings with the digitized paper and held-out generation."""
import argparse
from collections import defaultdict
from datetime import datetime
from pathlib import Path
import shlex
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .compare_repeats import bootstrap_mean_difference
from .final_quality import Panel, load_source
from .go_final_quality import prefetch_go
from .input_periodic import SOURCES
from .paper_comparison import H, W, draw_panel, percentile
from .paper_figures import FIGURES, read_curves
from .common import first_hit, record, RECORDS, ROOT, RUNS, stats, write_csv


BASELINES = {key: pair[0] for key, pair in SOURCES.items()}
PANEL = range(30, 60)
NAME = "e28_output_periodic"


def run(output, go, workers, record_dir, command):
    output.mkdir(parents=True)
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    snapshots, items = [], []
    papers = {domain: read_curves(RECORDS / FIGURES[figure][0], FIGURES[figure][1])
              for domain, figure in (("maze", "Fig. 2 Maze"), ("zelda", "Fig. 3 Zelda"))}
    for (domain, symmetry), baseline in BASELINES.items():
        control = load_source(RUNS / baseline)
        wrapped = load_source(RUNS / f"e28_{domain}_sym{symmetry}_go")
        for periodic, (summary, methods) in ((False, control), (True, wrapped)):
            snapshots.append((domain, symmetry, periodic, summary, methods))
            items += [(summary["domain"], result["best"]["genotype"], result["config"]["wfc"])
                      for runs in methods.values() for result in runs]
    panel = Panel(PANEL)
    prefetch_go(panel, items, go, workers)
    rows, groups, comparisons, results = [], {}, {}, defaultdict(dict)
    row_height = H + 28
    image = Image.new("RGBA", (W * 2, row_height * 2), "white")
    for i, (domain, symmetry, periodic, summary, methods) in enumerate(snapshots):
        if periodic:
            strip = Image.new("RGBA", (W, H), "white")
            draw_panel(strip, 0, f"{domain.title()} · symmetry {symmetry} · wrapped output",
                       {m: summary["methods"][m]["curves"] for m in methods}, papers[domain],
                       {m: [r["best"]["fitness"] for r in rs] for m, rs in methods.items()})
            k = i // 2
            image.alpha_composite(strip, ((k % 2) * W, (k // 2) * row_height))
        for method, runs in methods.items():
            paper = papers[domain][method]
            subset = []
            for result in runs:
                curve = [entry["best_so_far"] for entry in result["history"]]
                q =panel.quality(summary["domain"], result["best"]["genotype"], result["config"]["wfc"])
                metric = "solvable" if domain == "zelda" else "connected"
                subset.append({"domain": domain, "symmetry": symmetry, "output_periodic": periodic, "method": method,
                               "search_seed": result["seed"], "initial": curve[0], "terminal": curve[-1],
                               "first_at_069": first_hit(curve, 0.69), "final_quality": q["mean"],
                               "generation_success": q["success_rate"],
                               "qualification_rate": q["qualifications"][metric] / len(PANEL)})
            hits = [r["first_at_069"] for r in subset if r["first_at_069"] is not None]
            key = f"{domain}/sym{symmetry}/{method}"
            groups[f"{key}/{'wrap' if periodic else 'control'}"] = {
                "paper_initial": paper[0], "paper_terminal": paper[-1], "paper_first_at_069": first_hit(paper, 0.69),
                "paper_initial_percentile": percentile([r["initial"] for r in subset], paper[0]),
                "paper_terminal_percentile": percentile([r["terminal"] for r in subset], paper[-1]),
                "by_generation_27": sum(g <= 27 for g in hits) / len(subset),
                "ever_at_069": len(hits) / len(subset),
                "median_first_at_069_among_hits": float(np.median(hits)) if hits else None,
                **{metric: stats([r[metric] for r in subset]) for metric in (
                    "initial", "terminal", "final_quality", "generation_success", "qualification_rate")},
            }
            results[key][periodic] = subset
            rows.extend(subset)
    for key, values in results.items():
        comparisons[key] = {metric: bootstrap_mean_difference([r[metric] for r in values[True]],
                                                                [r[metric] for r in values[False]])
                            for metric in ("final_quality", "generation_success", "qualification_rate")}
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(14)
    for y in (H + 12, row_height + H + 12):
        draw.text((W, y), "Solid: reproduction median and interquartile band · Dashed: published single run",
                  fill=(75, 75, 75), font=font, anchor="mm")
    image.convert("RGB").save(output / "paper_wrapped.png")
    write_csv(output / "per_seed.csv", rows)
    return record(output, record_dir, NAME, {
        "started": started, "note": "Effect of WFC output wrapping in Maze and Zelda",
        "output": output.resolve().relative_to(ROOT).as_posix(), "generation_seeds": list(PANEL),
        "groups": groups, "wrapped_minus_control": comparisons, "new_searches": len(rows) // 2,
    }, ("per_seed.csv", "paper_wrapped.png"), command)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--go-scorer", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--record-dir", type=Path)
    args = parser.parse_args()
    run(args.output, args.go_scorer, args.workers, args.record_dir,
        shlex.join(["python", "-m", "Python.EA.output_periodic", *sys.argv[1:]]))


if __name__ == "__main__":
    main()
