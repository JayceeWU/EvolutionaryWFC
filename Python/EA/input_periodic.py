"""E34: one WFC input-boundary setting for both domains, checked against the paper and held-out generation.

E03 (Maze) fits Fig. 2 best with a non-periodic input and E17 (Zelda) fits Fig. 3 best with symmetry 8; E07
showed Zelda's non-periodic input fails under symmetry 1. This module adds symmetry 8 with a non-periodic
input and places the paper's single runs in all four input-boundary x symmetry cells of both domains.
"""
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
from .paper_comparison import H, W, draw_panel, percentile
from .paper_figures import FIGURES, read_curves
from .common import first_hit, record, RECORDS, ROOT, RUNS, stats, write_csv

# (domain, symmetry): (periodic-input control, non-periodic-input run)
SOURCES = {
    ("maze", 1): ("e02_maze_path32", "e03_maze_path32_nonperiodic_input"),
    ("maze", 8): ("paper_e17/maze", "e34_maze_sym8_go"),
    ("zelda", 1): ("e04_zelda", "e07_zelda_nonperiodic_input"),
    ("zelda", 8): ("paper_e17/zelda", "e34_zelda_sym8_go"),
}
PANEL = range(30, 60)
FIT = (5.0, 95.0)  # a single published run is "consistent" when its value lies in our central 90%
NAME = "e34_input_periodic"


def run(output, go, workers, record_dir, command):
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    papers = {domain: read_curves(RECORDS / FIGURES[figure][0], FIGURES[figure][1])
              for domain, figure in (("maze", "Fig. 2 Maze"), ("zelda", "Fig. 3 Zelda"))}
    snapshots, items = [], []
    for (domain, symmetry), (control_dir, open_dir) in SOURCES.items():
        control, opened = load_source(RUNS / control_dir), load_source(RUNS / open_dir)
        for periodic, (summary, methods) in ((True, control), (False, opened)):
            snapshots.append((domain, symmetry, periodic, summary, methods))
            for runs in methods.values():
                for result in runs:
                    items.append((summary["domain"], result["best"]["genotype"], result["config"]["wfc"]))
    panel = Panel(PANEL)
    prefetch_go(panel, items, go, workers)

    rows, groups, cells = [], {}, defaultdict(dict)
    row_height = H + 28
    image = Image.new("RGBA", (W * 2, row_height * 2), "white")
    for domain, symmetry, periodic, summary, methods in snapshots:
        setting = "periodic" if periodic else "open"
        if not periodic:
            strip = Image.new("RGBA", (W, H), "white")
            draw_panel(strip, 0, f"{domain.title()} · symmetry {symmetry} · non-periodic input",
                       {m: summary["methods"][m]["curves"] for m in methods}, papers[domain],
                       {m: [r["best"]["fitness"] for r in rs] for m, rs in methods.items()})
            image.alpha_composite(strip, ((symmetry == 8) * W, (domain == "zelda") * row_height))
        for method, runs in methods.items():
            paper = papers[domain][method]
            subset = []
            for result in runs:
                curve = [entry["best_so_far"] for entry in result["history"]]
                q = panel.quality(summary["domain"], result["best"]["genotype"], result["config"]["wfc"])
                metric = "solvable" if domain == "zelda" else "connected"
                subset.append({"domain": domain, "symmetry": symmetry, "input_periodic": periodic, "method": method,
                               "search_seed": result["seed"], "initial": curve[0], "terminal": curve[-1],
                               "first_at_069": first_hit(curve, 0.69),
                               "search_success": float(np.mean([h["success_rate"] for h in result["history"]])),
                               "final_quality": q["mean"], "generation_success": q["success_rate"],
                               "qualification_rate": q["qualifications"][metric] / len(PANEL)})
            hits = [r["first_at_069"] for r in subset if r["first_at_069"] is not None]
            percentiles = {"initial": percentile([r["initial"] for r in subset], paper[0]),
                           "terminal": percentile([r["terminal"] for r in subset], paper[-1])}
            groups[f"{domain}/sym{symmetry}/{setting}/{method}"] = {
                "paper_initial": paper[0], "paper_terminal": paper[-1],
                "paper_initial_percentile": percentiles["initial"], "paper_terminal_percentile": percentiles["terminal"],
                "by_generation_27": sum(g <= 27 for g in hits) / len(subset), "ever_at_069": len(hits) / len(subset),
                **{metric: stats([r[metric] for r in subset]) for metric in (
                    "initial", "terminal", "search_success", "final_quality", "generation_success",
                    "qualification_rate")},
            }
            cells[(domain, symmetry, setting)][method] = (subset, percentiles)
            rows.extend(subset)

    open_minus_periodic, ea_minus_random, fit = {}, {}, defaultdict(dict)
    for (domain, symmetry, setting), methods in cells.items():
        values = {m: [r["final_quality"] for r in subset] for m, (subset, _) in methods.items()}
        ea_minus_random[f"{domain}/sym{symmetry}/{setting}"] = bootstrap_mean_difference(values["ea"], values["random"])
        paper_values = {f"{m}_{k}": p for m, (_, ps) in methods.items() for k, p in ps.items()}
        fit[f"sym{symmetry}/{setting}"][domain] = {
            "paper_percentiles": paper_values, "consistent": all(FIT[0] <= p <= FIT[1] for p in paper_values.values())}
        if setting == "open":
            for method, (subset, _) in methods.items():
                control = cells[(domain, symmetry, "periodic")][method][0]
                open_minus_periodic[f"{domain}/sym{symmetry}/{method}"] = {
                    metric: bootstrap_mean_difference([r[metric] for r in subset], [r[metric] for r in control])
                    for metric in ("final_quality", "generation_success", "qualification_rate")}
    for setting in fit.values():
        setting["both_domains_consistent"] = all(setting[d]["consistent"] for d in ("maze", "zelda"))

    output.mkdir(parents=True)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(14)
    for y in (H + 12, row_height + H + 12):
        draw.text((W, y), "Solid: reproduction median and interquartile band · Dashed: published single run",
                  fill=(75, 75, 75), font=font, anchor="mm")
    image.convert("RGB").save(output / "paper_open_input.png")
    write_csv(output / "per_seed.csv", rows)
    return record(output, record_dir, NAME, {
        "started": started, "note": "One WFC input-boundary setting for both domains against the paper",
        "output": output.resolve().relative_to(ROOT).as_posix(), "generation_seeds": list(PANEL),
        "fit_interval": list(FIT), "sources": {f"{d}/sym{s}": list(v) for (d, s), v in SOURCES.items()},
        "fit": fit, "groups": groups, "ea_minus_random": ea_minus_random,
        "open_minus_periodic": open_minus_periodic, "new_searches": 120,
    }, ("per_seed.csv", "paper_open_input.png"), command)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--go-scorer", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--record-dir", type=Path)
    args = parser.parse_args()
    run(args.output, args.go_scorer, args.workers, args.record_dir,
        shlex.join(["python", "-m", "Python.EA.input_periodic", *sys.argv[1:]]))


if __name__ == "__main__":
    main()
