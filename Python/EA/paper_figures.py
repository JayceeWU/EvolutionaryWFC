"""Read the best-so-far step values off the paper's Fig. 2 and Fig. 3 (the PNGs embedded in the PDF).

Run from EWFC: python -m Python.EA.paper_figures. Accuracy is about 0.0003 (one pixel); on Fig. 2 it
recovers the values (1 + path/32) / 2 used for decision D1.
"""
from pathlib import Path

import numpy as np
from PIL import Image

FIGURES = {"Fig. 2 Maze": ("paper_fig2_maze.png", [0.85, 0.80, 0.75]),
           "Fig. 3 Zelda": ("paper_fig3_zelda.png", [0.68, 0.66, 0.64, 0.62, 0.60])}
SERIES = {"ea": (31, 119, 180), "random": (255, 127, 14)}  # matplotlib C0 and C1


def gridlines(img):
    """Rows of the light horizontal gridlines just inside the left axis, top to bottom."""
    dark = img.sum(axis=2) < 100
    left = next(x for x in range(img.shape[1]) if dark[:, x].sum() > img.shape[0] // 2)
    frame = [y for y in range(img.shape[0]) if dark[y].sum() > img.shape[1] // 2]
    top, bottom = frame[0], frame[-1]
    column = img[:, left + 3, 0]
    rows = [y for y in range(top + 3, bottom - 3) if 215 < column[y] < 240]
    groups = []
    for y in rows:
        if groups and y - groups[-1][-1] == 1:
            groups[-1].append(y)
        else:
            groups.append([y])
    return left, [float(np.mean(g)) for g in groups]


def read_steps(path, ticks):
    """{series: [(first_x, value), ...]} for every plateau at least 4 px wide."""
    img = np.asarray(Image.open(path).convert("RGB")).astype(int)
    left, rows = gridlines(img)
    slope, intercept = np.polyfit(rows[-len(ticks):], ticks, 1)
    steps = {}
    for name, color in SERIES.items():
        mask = np.abs(img - color).sum(axis=2) < 60
        mask[:, :left + 3] = False
        mask[int(img.shape[0] * 0.62):, int(img.shape[1] * 0.66):] = False  # legend
        points = [(x, slope * ys.mean() + intercept, len(ys))
                  for x in range(img.shape[1]) if len(ys := np.nonzero(mask[:, x])[0])]
        runs, run = [], [points[0]]
        for p in points[1:]:
            if abs(p[1] - run[-1][1]) < 0.0004 and p[0] - run[-1][0] == 1:
                run.append(p)
            else:
                runs.append(run)
                run = [p]
        runs.append(run)
        steps[name] = []
        for r in runs:
            value = float(np.median([p[1] for p in r]))
            if len(r) >= 4 and not (steps[name] and abs(steps[name][-1][1] - value) < 0.0004):
                steps[name].append((r[0][0], value))
    return steps


def vertical_gridlines(img, count=6):
    """Columns of the light vertical gridlines (generations 0, 20, ..., 100) just above the bottom axis."""
    dark = img.sum(axis=2) < 100
    columns = [x for x in range(img.shape[1]) if dark[:, x].sum() > img.shape[0] // 2]
    bottom = [y for y in range(img.shape[0]) if dark[y].sum() > img.shape[1] // 2][-1]
    row = img[bottom - 3, :, 0]
    groups = []
    for x in range(columns[0] + 3, columns[-1] - 3):
        if 215 < row[x] < 240:
            if groups and x - groups[-1][-1] == 1:
                groups[-1].append(x)
            else:
                groups.append([x])
    if len(groups) != count:
        raise ValueError(f"expected {count} vertical gridlines, found {len(groups)}")
    return [float(np.mean(g)) for g in groups]


def read_curves(path, ticks, generations=100):
    """{series: [value at paper generation 1, ..., generations]}: the plotted point of every generation.

    The paper numbers generations from 1 (the initial population), i.e. our generation 0. matplotlib joins
    consecutive points with straight segments, so at a step the generation's own column also holds the steep
    segment beside it. The value is therefore read a few pixels to the side where the curve is flat (right
    first, then left), falling back to the column itself between two slopes, and snapped to the nearest
    plateau value from read_steps when within 0.002.
    """
    img = np.asarray(Image.open(path).convert("RGB")).astype(int)
    left, rows = gridlines(img)
    slope, intercept = np.polyfit(rows[-len(ticks):], ticks, 1)
    xs = vertical_gridlines(img)
    x_slope, x_intercept = np.polyfit(np.linspace(0, generations, len(xs)), xs, 1)
    plateaus = read_steps(path, ticks)
    masks = {}
    for name, color in SERIES.items():
        mask = np.abs(img - color).sum(axis=2) < 60
        mask[:, :left + 3] = False
        mask[int(img.shape[0] * 0.62):, int(img.shape[1] * 0.66):] = False  # legend
        masks[name] = mask
    candidates = [v for steps in plateaus.values() for _, v in steps]

    def height(name, x):
        ys = np.nonzero(masks[name][:, x])[0]
        if not len(ys):  # hidden under the series drawn later, which then has the same value
            ys = np.nonzero(np.logical_or.reduce([m[:, x] for m in masks.values()]))[0]
        return float(slope * np.median(ys) + intercept) if len(ys) else None

    curves = {}
    for name in SERIES:
        values = []
        for g in range(1, generations + 1):
            x = int(round(x_intercept + x_slope * g))
            near, far = (height(name, x + 2), height(name, x + 4)), (height(name, x - 2), height(name, x - 4))
            flat = lambda pair: None not in pair and abs(pair[0] - pair[1]) < 0.001
            value = (near[0] if g < generations and flat(near) else far[0] if g > 1 and flat(far)
                     else height(name, x))
            if value is None:
                raise ValueError(f"{path}: no curve pixels at generation {g}")
            nearest = min(candidates, key=lambda v: abs(v - value))
            values.append(nearest if abs(nearest - value) < 0.002 else value)
        curves[name] = values
    return curves


def main():
    here = Path(__file__).resolve().parent / "experiments"
    for title, (name, ticks) in FIGURES.items():
        print(title)
        for series, steps in read_steps(here / name, ticks).items():
            print(f"  {series:6}", " -> ".join(f"{v:.4f}" for _, v in steps))


if __name__ == "__main__":
    main()
