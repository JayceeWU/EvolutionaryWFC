"""Our multi-seed best-so-far curves with the paper's published traces (Fig. 2, Fig. 3) drawn on top.

The paper's curves are read off its figures (paper_figures.read_curves, about 0.0003; the first point of
each curve about 0.002). Our curves come from committed experiment summaries. Each panel also places the
paper's final value among our 30 per-seed final values. Run from EWFC:

    python -m Python.EA.paper_comparison --output Python/EA/experiments/paper_comparison

Use --preset symmetry8 --compact for the report figure.
"""
import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .paper_figures import FIGURES, read_curves
from .plot import COLORS, LABELS, nice_step, ticks
from .common import read_json, ROOT, write_json

PRESETS = {  # name: [(title, summary.json relative to EWFC, paper figure)]
    "default": [("Maze (E02) vs. paper Fig. 2", "Python/EA/experiments/e02_maze_path32/summary.json", "Fig. 2 Maze"),
                ("Zelda (E04) vs. paper Fig. 3", "Python/EA/experiments/e04_zelda/summary.json", "Fig. 3 Zelda")],
    "symmetry8": [("Maze, symmetry 8 (E17) vs. Fig. 2", "Python/EA/experiments/e17_maze_symmetry8/summary.json",
                   "Fig. 2 Maze"),
                  ("Zelda, symmetry 8 (E17) vs. Fig. 3", "Python/EA/experiments/e17_zelda_symmetry8/go_summary.json",
                   "Fig. 3 Zelda")],
}
METHODS = ("ea", "random")
SHORT = {"ea": "EA", "random": "Random"}
TIE = 0.0005  # digitized paper values are within ~0.0003 of the exact plotted value
W, H, LEFT, RIGHT, TOP, BOTTOM = 760, 500, 85, 25, 55, 120


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def percentile(values, x):
    """Mid-rank percentile of x among values, counting |v - x| <= TIE as a tie."""
    values = np.asarray(values)
    below, ties = np.sum(values < x - TIE), np.sum(np.abs(values - x) <= TIE)
    return float(100 * (below + 0.5 * ties) / len(values))


def dashed(draw, points, color, width=2, dash=9, gap=6):
    """Polyline drawn as dashes of constant length along its path."""
    on, left = True, dash
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        length = math.hypot(x1 - x0, y1 - y0)
        pos = 0.0
        while pos < length:
            step = min(left, length - pos)
            if on:
                a, b = pos / length, (pos + step) / length
                draw.line((x0 + (x1 - x0) * a, y0 + (y1 - y0) * a, x0 + (x1 - x0) * b, y0 + (y1 - y0) * b),
                          fill=color, width=width)
            pos += step
            left -= step
            if left <= 1e-9:
                on, left = not on, gap if on else dash


def draw_panel(image, ox, title, curves, paper, finals, *, compact=False):
    generations = len(paper["ea"])
    x0, y0, x1, y1 = ox + LEFT, TOP, ox + W - RIGHT, H - BOTTOM
    values = [v for m in METHODS for v in curves[m]["best_so_far_q25"] + curves[m]["best_so_far_q75"] + paper[m]]
    lo, hi = math.floor(min(values) / 0.05) * 0.05, min(math.ceil(max(values) / 0.05) * 0.05, 1.0)
    sx = lambda g: x0 + (x1 - x0) * (g - 1) / (generations - 1)  # paper numbering: 1 = initial population
    sy = lambda v: y1 - (y1 - y0) * (v - lo) / (hi - lo)
    draw = ImageDraw.Draw(image)
    small, big = ImageFont.load_default(15), ImageFont.load_default(20)
    for v in ticks(lo, hi, nice_step(hi - lo, 7)):
        draw.line((x0, sy(v), x1, sy(v)), fill=(232, 232, 232))
        draw.text((x0 - 8, sy(v)), f"{v:g}", font=small, fill="black", anchor="rm")
    for g in (1, 20, 40, 60, 80, 100):
        draw.line((sx(g), y0, sx(g), y1), fill=(232, 232, 232))
        draw.text((sx(g), y1 + 6), str(g), font=small, fill="black", anchor="ma")
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    shade = ImageDraw.Draw(overlay)
    for m in METHODS:
        low, high = curves[m]["best_so_far_q25"], curves[m]["best_so_far_q75"]
        shade.polygon([(sx(g + 1), sy(v)) for g, v in enumerate(high)] +
                      [(sx(g + 1), sy(v)) for g, v in reversed(list(enumerate(low)))], fill=(*COLORS[m], 45))
    image.alpha_composite(overlay)
    draw = ImageDraw.Draw(image)
    for m in METHODS:
        draw.line([(sx(g + 1), sy(v)) for g, v in enumerate(curves[m]["best_so_far_median"])], fill=COLORS[m], width=3)
        darker = tuple(int(c * 0.6) for c in COLORS[m])
        dashed(draw, [(sx(g + 1), sy(v)) for g, v in enumerate(paper[m])], darker, width=3)
    draw.rectangle((x0, y0, x1, y1), outline="black")
    draw.text(((x0 + x1) / 2, 22), title, font=big, fill="black", anchor="mm")
    xlabel = "Generation" if compact else "Generation (1 = initial population, as in the paper)"
    draw.text(((x0 + x1) / 2, y1 + 28), xlabel, font=small, fill="black", anchor="mm")
    if compact:
        return
    draw.text((x0, y1 + 54), "Final best: paper | ours median (25-75%) | paper's percentile among our 30 seeds",
              font=small, fill=(90, 90, 90), anchor="lm")
    for k, m in enumerate(METHODS):
        p = round(percentile(finals[m], paper[m][-1]))
        draw.text((x0, y1 + 76 + 20 * k), f"{SHORT[m]}: {paper[m][-1]:.3f} | {np.median(finals[m]):.3f} "
                  f"({np.quantile(finals[m], .25):.3f}-{np.quantile(finals[m], .75):.3f}) | {ordinal(p)}",
                  font=small, fill=COLORS[m], anchor="lm")


def draw_legend(image, top, *, compact):
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(23 if compact else 15)
    line, gap = (42, 10) if compact else (34, 8)
    if compact:
        items = [(kind, m, f"{SHORT[m]} ({source})") for m in METHODS
                 for kind, source in (("solid", "ours"), ("dash", "paper"))]
        spacing = 48
        widths = [line + gap + font.getlength(text) for _, _, text in items]
        x = (image.width - sum(widths) - spacing * (len(items) - 1)) / 2
        positions = []
        for width in widths:
            positions.append((x, top + 23))
            x += width + spacing
    else:
        items = [("solid", m, f"Ours: {LABELS[m]}, median of 30 seeds (band 25-75%)") for m in METHODS] + \
                [("dash", m, f"Paper: {LABELS[m]}, published trace") for m in METHODS]
        positions = [(30 + (k % 2) * W, top + 18 + 26 * (k // 2)) for k in range(len(items))]
    for (kind, m, text), (x, y) in zip(items, positions):
        if kind == "solid":
            draw.line((x, y, x + line, y), fill=COLORS[m], width=3)
        else:
            dashed(draw, [(x, y), (x + line, y)], tuple(int(c * 0.6) for c in COLORS[m]), width=3)
        draw.text((x + line + gap, y), text, font=font, fill="black", anchor="lm")


def paper_comparison(output, *, preset="default", filename=None, source_paths=None, compact=False):
    output = Path(output)
    filename = filename or f"paper_comparison_{preset}.png"
    panels = PRESETS[preset]
    if source_paths is not None:
        panels = [(title, source, figure) for (title, _, figure), source in zip(panels, source_paths)]
    here = Path(__file__).resolve().parent / "experiments"
    legend_top = H - 80 if compact else H
    image = Image.new("RGBA", (W * len(panels), legend_top + (50 if compact else 70)), "white")
    compact_flag = " --compact" if compact else ""
    generator = (f"python -m Python.EA.paper_comparison --preset {preset}{compact_flag}" if source_paths is None
                 else "Python.EA.paper_comparison.paper_comparison (custom summaries)")
    data = {"generator": generator,
            "note": "Paper curves read off its figures; generation 1 is the initial population (our generation 0)",
            "panels": []}
    for k, (title, source, figure) in enumerate(panels):
        if compact:
            title = figure.split(maxsplit=2)[-1]
        experiment = str(Path(source).parent.name)
        summary = read_json(ROOT / source)
        name, tick_values = FIGURES[figure]
        paper = read_curves(here / name, tick_values)
        curves = {m: summary["methods"][m]["curves"] for m in METHODS}
        finals = {m: list(summary["methods"][m]["per_seed_final_best"].values()) for m in METHODS}
        draw_panel(image, k * W, title, curves, paper, finals, compact=compact)
        data["panels"].append({"title": title, "experiment": experiment, "figure": figure, "paper_curves": paper,
                               "paper_final": {m: paper[m][-1] for m in METHODS},
                               "ours_final_median": {m: float(np.median(finals[m])) for m in METHODS},
                               "paper_final_percentile": {m: percentile(finals[m], paper[m][-1]) for m in METHODS}})
        if source_paths is not None:
            path = (ROOT / source).resolve()
            data["panels"][-1]["summary_source"] = (path.relative_to(ROOT) if path.is_relative_to(ROOT) else path).as_posix()
    draw_legend(image, legend_top, compact=compact)
    output.mkdir(parents=True, exist_ok=True)
    image.convert("RGB").save(output / filename)
    write_json(output / filename.replace(".png", ".json"), data)
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--preset", choices=sorted(PRESETS), default="default")
    parser.add_argument("--compact", action="store_true", help="Shorten the titles and omit endpoint annotations.")
    args = parser.parse_args(argv)
    data = paper_comparison(args.output, preset=args.preset, compact=args.compact)
    print(json.dumps([{"panel": p["title"], "paper_final": p["paper_final"], "ours_final_median": p["ours_final_median"],
                       "paper_final_percentile": p["paper_final_percentile"]} for p in data["panels"]], indent=2))


if __name__ == "__main__":
    main()
