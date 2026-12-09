"""E19: the Maze fitness landscape over all 65,536 WFC inputs, from the exhaustive enumeration tables.

Neighbours differ in one cell (one bit). Fitness is an input's mean score over fixed WFC seeds: 0-29
("f30", the E08 panel) or 0-59 ("f60", both panels; less seed noise). Distances to the optimum are taken to
its whole equivalence class: cyclic shifts of a wrapped input give the same pattern set, and with symmetry 8
so do its rotations and reflections. Run from EWFC:

    python -m Python.EA.landscape --output runs/e19_maze_landscape
"""
import argparse
import csv
import json
import shlex
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .final_quality import load_source
from .heldout import read_enumeration, spearman
from .input_periodic import SOURCES
from .common import archive_files, git_state, in_runs, ROOT, write_json

N = 1 << 16
BITS = np.arange(16)
SETTINGS = {  # symmetry: (enumeration seeds 0-29, enumeration seeds 30-59, E02/E17-style search runs)
    1: ("runs/maze_enumeration_path32_seeds_0_29", "runs/maze_enumeration_path32_seeds_30_59",
        f"runs/{SOURCES['maze', 1][0]}"),
    8: ("runs/maze_enumeration_path32_symmetry8_seeds_0_29", "runs/maze_enumeration_path32_symmetry8_seeds_30_59",
        f"runs/{SOURCES['maze', 8][0]}"),
}
COLORS = {1: (31, 119, 180), 8: (214, 39, 40)}


def grid_of(i):
    """4x4 cells of input id: bit 15 is cell (0,0), bit 0 is cell (3,3), as format(id, "016b") read by rows."""
    return np.array([(i >> (15 - k)) & 1 for k in range(16)]).reshape(4, 4)


def id_of(grid):
    return int("".join(str(int(v)) for v in np.asarray(grid).flat), 2)


def equivalent_ids(i, symmetry):
    """Inputs with the same pattern set as i: its 16 cyclic shifts, times the 8 rotations/reflections for symmetry 8."""
    base, out = grid_of(i), set()
    variants = [base]
    if symmetry == 8:
        variants, g = [], base
        for _ in range(4):
            variants += [g, np.fliplr(g)]
            g = np.rot90(g)
    for v in variants:
        for dy in range(4):
            for dx in range(4):
                out.add(id_of(np.roll(np.roll(v, dy, axis=0), dx, axis=1)))
    return sorted(out)


def popcount(x):
    x = np.asarray(x, dtype=np.int64)
    return ((x[..., None] >> BITS) & 1).sum(axis=-1)


def neighbours():
    """(65536, 16) ids reachable by flipping one bit; column b flips bit b."""
    return np.arange(N)[:, None] ^ (1 << BITS)


def hill_climb(f, nb):
    """Steepest ascent from every input: move to the best neighbour while it is strictly better (ties: lowest bit).
    Returns the local optimum each input reaches."""
    best = nb[np.arange(N), np.argmax(f[nb], axis=1)]
    step = np.where(f[best] > f, best, np.arange(N))
    while True:
        nxt = step[step]
        if np.array_equal(nxt, step):
            return step
        step = nxt


def neighbour_correlation(f, rng, distances=range(1, 9), pairs=200_000):
    """Pearson correlation of fitness between inputs at Hamming distance d (d = 1 exact over all edges)."""
    nb = neighbours()
    out = {"1": float(np.corrcoef(np.repeat(f, 16), f[nb].ravel())[0, 1])}
    for d in distances:
        if d == 1:
            continue
        x = rng.integers(0, N, pairs)
        flips = np.array([rng.choice(16, d, replace=False) for _ in range(pairs)])
        y = x ^ np.bitwise_or.reduce(1 << flips, axis=1)
        out[str(d)] = float(np.corrcoef(f[x], f[y])[0, 1])
    return out


def analyse(f, symmetry, nb, rng):
    """Landscape statistics of one fitness vector."""
    nf = f[nb]
    strict = f > nf.max(axis=1)
    weak = f >= nf.max(axis=1)
    reached = hill_climb(f, nb)
    optimum = int(np.argmax(f))
    members = equivalent_ids(optimum, symmetry)
    d_class = np.min(np.stack([popcount(np.arange(N) ^ m) for m in members]), axis=0)
    d_plain = popcount(np.arange(N) ^ optimum)
    reached_f = f[reached]
    optima = np.flatnonzero(strict)
    return {
        "optimum": {"id": optimum, "genotype": format(optimum, "016b"), "fitness": float(f[optimum]),
                    "equivalent_inputs": len(members)},
        "strict_local_optima": int(strict.sum()), "strict_local_optima_positive": int((strict & (f > 0)).sum()),
        "weak_local_optima": int(weak.sum()),
        "local_optima_fitness_quantiles": {q: float(np.quantile(f[optima], float(q))) for q in ("0.5", "0.9", "0.99")},
        "local_optima_within_0.01_of_optimum": int((f[optima] >= f[optimum] - 0.01).sum()),
        "hill_climb": {
            "reach_optimum_class_share": float(np.isin(reached, members).mean()),
            "reached_fitness_quantiles": {q: float(np.quantile(reached_f, float(q)))
                                          for q in ("0.1", "0.25", "0.5", "0.75", "0.9")},
            "reached_within_0.02_of_optimum_share": float((reached_f >= f[optimum] - 0.02).mean()),
            "mean_steps_proxy_hamming_to_reached": float(popcount(np.arange(N) ^ reached).mean())},
        "fdc": {"class_distance": float(np.corrcoef(f, d_class)[0, 1]),
                "plain_hamming": float(np.corrcoef(f, d_plain)[0, 1])},
        "fitness_by_class_distance": {str(d): {"inputs": int((d_class == d).sum()),
                                               **{q: float(np.quantile(f[d_class == d], float(q)))
                                                  for q in ("0.25", "0.5", "0.75")}}
                                      for d in range(int(d_class.max()) + 1) if (d_class == d).any()},
        "neighbour_correlation": neighbour_correlation(f, rng),
    }, reached, d_class, strict


def elite_rows(symmetry, source, f30, f60, reached60, d_class60, strict60):
    _, runs = load_source(source)
    rows = []
    order60 = np.argsort(-f60, kind="stable")
    rank60 = np.empty(N, int)
    rank60[order60] = np.arange(1, N + 1)
    for method, rs in runs.items():
        for run in rs:
            i = id_of(run["best"]["genotype"])
            rows.append({"symmetry": symmetry, "method": method, "search_seed": run["seed"], "id": i,
                         "genotype": format(i, "016b"), "search_best": run["best"]["fitness"],
                         "f30": float(f30[i]), "f60": float(f60[i]), "rank60": int(rank60[i]),
                         "top_percent60": 100 * rank60[i] / N, "strict_local_optimum60": bool(strict60[i]),
                         "class_distance_to_optimum60": int(d_class60[i]),
                         "hill_climb_gain60": float(f60[reached60[i]] - f60[i])})
    return rows


def group_summary(rows):
    out = {}
    for method in ("ea", "random"):
        sub = [r for r in rows if r["method"] == method]
        out[method] = {"f60_median": float(np.median([r["f60"] for r in sub])),
                       "top_percent60_median": float(np.median([r["top_percent60"] for r in sub])),
                       "strict_local_optima": sum(r["strict_local_optimum60"] for r in sub),
                       "class_distance_median": float(np.median([r["class_distance_to_optimum60"] for r in sub])),
                       "hill_climb_gain60_median": float(np.median([r["hill_climb_gain60"] for r in sub]))}
    return out


def plot(path, results):
    w, h, margin = 600, 460, 70
    image = Image.new("RGB", (2 * w, h + 40), "white")
    draw = ImageDraw.Draw(image)
    font, title = ImageFont.load_default(15), ImageFont.load_default(18)

    def frame(ox, xlo, xhi, ylo, yhi, heading, xlabel, ylabel, xticks, yticks):
        x0, y0, x1, y1 = ox + margin, 50, ox + w - 20, h - 50
        sx = lambda v: x0 + (x1 - x0) * (v - xlo) / (xhi - xlo)
        sy = lambda v: y1 - (y1 - y0) * (v - ylo) / (yhi - ylo)
        for t in xticks:
            draw.line((sx(t), y0, sx(t), y1), fill=(235, 235, 235))
            draw.text((sx(t), y1 + 6), f"{t:g}", font=font, fill="black", anchor="ma")
        for t in yticks:
            draw.line((x0, sy(t), x1, sy(t)), fill=(235, 235, 235))
            draw.text((x0 - 6, sy(t)), f"{t:g}", font=font, fill="black", anchor="rm")
        draw.rectangle((x0, y0, x1, y1), outline="black")
        draw.text(((x0 + x1) / 2, 22), heading, font=title, fill="black", anchor="mm")
        draw.text(((x0 + x1) / 2, y1 + 30), xlabel, font=font, fill="black", anchor="mm")
        label = Image.new("RGB", (260, 20), "white")
        ImageDraw.Draw(label).text((130, 10), ylabel, font=font, fill="black", anchor="mm")
        image.paste(label.rotate(90, expand=True), (ox + 4, int((y0 + y1) / 2) - 130))
        return sx, sy

    top = max(int(d) for res in results.values() for d in res["f60"]["fitness_by_class_distance"])
    sx, sy = frame(0, -0.4, top + 0.4, 0, 0.8, "Fitness vs. distance to the optimum's class",
                   "cells to flip to reach an equivalent of the optimum", "60-seed mean fitness",
                   range(0, top + 1), [0, 0.2, 0.4, 0.6, 0.8])
    for k, (sym, res) in enumerate(results.items()):
        offset = (k - 0.5) * 0.25
        for d, q in res["f60"]["fitness_by_class_distance"].items():
            x = sx(int(d) + offset)
            draw.line((x, sy(q["0.25"]), x, sy(q["0.75"])), fill=COLORS[sym], width=3)
            draw.ellipse((x - 4, sy(q["0.5"]) - 4, x + 4, sy(q["0.5"]) + 4), fill=COLORS[sym])
    sx, sy = frame(w, 0, 0.8, 0, 1, "Steepest ascent from every input", "fitness of the local optimum reached (60 seeds)",
                   "share of inputs reaching at most x", [0, 0.2, 0.4, 0.6, 0.8], [0, 0.25, 0.5, 0.75, 1])
    for sym, res in results.items():
        values = np.sort(res["_reached_f60"])
        xs = np.linspace(0, len(values) - 1, 400).astype(int)
        draw.line([(sx(values[i]), sy((i + 1) / len(values))) for i in xs], fill=COLORS[sym], width=3)
        for method, (step, length) in (("ea", (12, 8)), ("random", (6, 2))):
            m = res["elites"][method]["f60_median"]
            for y in range(50, h - 50, step):
                draw.line((sx(m), y, sx(m), y + length), fill=COLORS[sym], width=2)
    for k, sym in enumerate(results):
        x = 40 + k * 180
        draw.line((x, h + 20, x + 30, h + 20), fill=COLORS[sym], width=3)
        draw.text((x + 38, h + 20), f"symmetry {sym}", font=font, fill="black", anchor="lm")
    draw.text((420, h + 20), "Left: median, 25-75% per distance. Right: median elite, long dash EA, "
              "short dash random", font=font, fill="black", anchor="lm")
    image.save(path)


def landscape(sources, output, *, record_dir=None, name="e19_maze_landscape", command="Python API"):
    output = Path(output)
    output.mkdir(parents=True)
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    nb, results, rows = neighbours(), {}, []
    for symmetry, (folder_a, folder_b, runs) in sources.items():
        a, b = read_enumeration(folder_a), read_enumeration(folder_b)
        f30, f60 = a["total"] / 30, (a["total"] + b["total"]) / 60
        res30, _, _, _ = analyse(f30, symmetry, nb, np.random.default_rng(2026))
        res60, reached60, d60, strict60 = analyse(f60, symmetry, nb, np.random.default_rng(2026))
        elites = elite_rows(symmetry, runs, f30, f60, reached60, d60, strict60)
        rows += elites
        results[symmetry] = {"f30": res30, "f60": res60, "elites": group_summary(elites),
                             "spearman_panels": spearman(a["total"], b["total"]), "_reached_f60": f60[reached60]}
    plot(output / "landscape.png", results)
    for r in results.values():
        del r["_reached_f60"]
    with (output / "elites.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    summary = {"name": name, "command": command, "started": started,
               "finished": datetime.now().astimezone().isoformat(timespec="seconds"), "git": git_state(),
               "note": "Maze fitness landscape from exhaustive enumeration, symmetry 1 and 8",
               "output": str(output.resolve().relative_to(ROOT)),
               "sources": {str(s): [str(Path(p).resolve().relative_to(ROOT)) for p in v] for s, v in sources.items()},
               "results": {str(s): r for s, r in results.items()},
               "policy": {"neighbourhood": "inputs differing in one of the 16 cells",
                          "fitness": "f30 = mean over WFC seeds 0-29; f60 = mean over seeds 0-59",
                          "hill_climb": "steepest ascent, strictly better moves only, ties to the lowest bit",
                          "distance": "Hamming distance to the nearest input with the optimum's pattern set "
                                      "(cyclic shifts; plus rotations/reflections for symmetry 8)",
                          "neighbour_correlation": "d = 1 exact over all edges; d > 1 from 200,000 random pairs, rng 2026"}}
    write_json(output / "summary.json", summary)
    archive_files(output, record_dir, name, "summary.json", "elites.csv", "landscape.png")
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for s, (a, b, runs) in SETTINGS.items():
        parser.add_argument(f"--symmetry{s}", nargs=3, type=Path, metavar=("ENUM_0_29", "ENUM_30_59", "RUNS"),
                            default=(in_runs(a), in_runs(b), in_runs(runs)))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--record-dir", type=Path)
    parser.add_argument("--name", default="e19_maze_landscape")
    args = parser.parse_args(argv)
    sources = {s: tuple(getattr(args, f"symmetry{s}")) for s in SETTINGS}
    summary = landscape(sources, args.output, record_dir=args.record_dir, name=args.name,
                        command=shlex.join(["python", "-m", "Python.EA.landscape",
                                            *(sys.argv[1:] if argv is None else argv)]))
    print(json.dumps({s: {k: r["f60"][k] for k in ("optimum", "strict_local_optima", "hill_climb", "fdc")}
                      | {"elites": r["elites"]} for s, r in summary["results"].items()}, indent=2))


if __name__ == "__main__":
    main()
