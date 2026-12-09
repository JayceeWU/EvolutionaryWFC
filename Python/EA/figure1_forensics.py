"""E43: what the paper's Fig. 1 levels reveal (preregistered in doc/E40-E43-preregistration.md).

F1 scores the four Fig. 1 levels with the reproduction's scorers and compares them with the endpoints of the paper's
curves. F2 finds the 4x4 inputs that could have produced each level: WFC with 2x2 patterns and a non-wrapping
output builds every 2x2 window of the output from one pattern, so a level is reachable from an input exactly when
all its windows are among the input's patterns. Maze inputs are enumerated under the four WFC settings and looked up
in the held-out enumerations (seeds 30-59); Zelda inputs are searched under symmetry 8 with a wrapping input.

    python -m Python.EA.figure1_forensics --output runs/e43_figure1 --go-scorer .cache/finalquality.exe
"""
import argparse
import csv
from datetime import datetime
import json
from pathlib import Path
import shlex
import sys

import numpy as np
from PIL import Image

from Python.evaluation import score_maze, score_zelda
from .final_quality import Panel
from .go_final_quality import prefetch_go
from .paper_comparison import TIE
from .paper_figures import FIGURES, read_curves
from .common import read_csv, record, RECORDS, ROOT, RUNS, write_json

NAME = "e43_figure1"
CELL = 16
SETTINGS = {"sym1/wrap": (1, True), "sym1/open": (1, False), "sym8/wrap": (8, True), "sym8/open": (8, False)}
ENUMERATIONS = {"sym1/wrap": "maze_enumeration_path32_seeds_30_59",
                "sym1/open": "maze_enumeration_path32_nonperiodic_seeds_30_59",
                "sym8/wrap": "maze_enumeration_path32_symmetry8_seeds_30_59",
                "sym8/open": "maze_enumeration_path32_symmetry8_nonperiodic_seeds_30_59"}
ELITES = RECORDS / "e34_input_periodic" / "per_seed.csv"
ZELDA_CAP, ZELDA_SAMPLE, RNG = 100_000, 200, 2043
HELDOUT = range(30, 60)
REPLAY_SEEDS = range(1000)
REPLAY_TARGETS = {"zelda/ea": 0.6947, "zelda/random": 0.662}
ZELDA_DOMAIN = "zelda-8tiles-enemies1to25-path128"
ZELDA_WFC = {"pattern_size": 2, "input_periodic": True, "output_periodic": False, "symmetry": 8, "max_steps": None}
MAPPING = RECORDS / "e43_figure1_tiles.json"


def maze_level(path):
    """Gray floor cells are 1 and red brick walls 0 (16-pixel cells)."""
    image = np.asarray(Image.open(path).convert("RGB")).astype(float)
    h, w = image.shape[0] // CELL, image.shape[1] // CELL
    red = image[:h * CELL, :w * CELL].reshape(h, CELL, w, CELL, 3).mean(axis=(1, 3))[..., 0]
    return (red < 140).astype(int)


def cell_classes(path):
    """(class id grid, exemplar index per class): identical 16x16 cells share a class."""
    image = np.asarray(Image.open(path).convert("RGB")).astype(int)
    h, w = image.shape[0] // CELL, image.shape[1] // CELL
    cells = image[:h * CELL, :w * CELL].reshape(h, CELL, w, CELL, 3).transpose(0, 2, 1, 3, 4).reshape(h * w, -1)
    classes, keys = [], []
    for cell in cells:
        for k, key in enumerate(keys):
            if np.abs(cell - key).mean() < 12:  # same sprite up to JPEG-free rendering noise
                classes.append(k)
                break
        else:
            keys.append(cell)
            classes.append(len(keys) - 1)
    return np.array(classes).reshape(h, w)


def windows(level, periodic=False):
    level = np.asarray(level)
    h, w = level.shape
    rows = range(h) if periodic else range(h - 1)
    cols = range(w) if periodic else range(w - 1)
    return {tuple(int(v) for v in level[np.ix_([(y) % h, (y + 1) % h], [(x) % w, (x + 1) % w])].flat) for y in rows for x in cols}


def pattern_set(sample, symmetry, periodic):
    """build_catalog's pattern keys without its adjacency tables: each window's first `symmetry` variants."""
    return {tuple(w[i] for i in perm) for w in windows(sample, periodic) for perm in PERMUTATIONS[:symmetry]}


def maze_candidates(level):
    """Per setting: the enumerated inputs (ID bit 15 is cell (0,0)) whose patterns cover every window of level."""
    target = windows(level)
    out = {}
    for setting, (symmetry, periodic) in SETTINGS.items():
        ids = []
        for gid in range(65536):
            sample = np.array([(gid >> (15 - i)) & 1 for i in range(16)]).reshape(4, 4)
            if target <= pattern_set(sample, symmetry, periodic):
                ids.append(gid)
        out[setting] = ids
    return out


def enumeration_means(folder):
    with (RUNS / folder / "scores.csv").open(encoding="utf-8") as stream:
        return {int(r["id"]): float(r["mean"]) for r in csv.DictReader(stream)}


def elites(rows, domain, symmetry, periodic):
    return {m: [float(r["final_quality"]) for r in rows if (r["domain"], r["symmetry"], r["input_periodic"], r["method"])
                == (domain, str(symmetry), str(periodic), m)] for m in ("ea", "random")}


def describe(values, references):
    values = np.asarray(values)
    out = {"count": int(len(values))}
    if len(values):
        out.update(min=float(values.min()), median=float(np.median(values)), max=float(values.max()))
        for m, ref in references.items():
            out[f"share_above_{m}_elite_median"] = float(np.mean(values > np.median(ref)))
            out[f"{m}_elite_median"] = float(np.median(ref))
    return out


def zelda_candidates(level, tiles=range(8), cap=ZELDA_CAP):
    """4x4 inputs (symmetry 8, wrapping input) whose 16 windows' rotations and reflections cover every window of
    level; depth-first over cells in row order, pruning when the uncovered windows outnumber the windows left."""
    target_classes = {canonical(w) for w in windows(level)}
    need = len(target_classes)
    if need > 16:
        return [], need
    found = []
    grid = [[-1] * 4 for _ in range(4)]
    order = [(y, x) for y in range(4) for x in range(4)]
    # window (y, x) covers cells (y, x), (y, x+1), (y+1, x), (y+1, x+1) with wrap; it completes at its last cell
    completes = {}
    for y in range(4):
        for x in range(4):
            cells = [(y, x), (y, (x + 1) % 4), ((y + 1) % 4, x), ((y + 1) % 4, (x + 1) % 4)]
            last = max(order.index(c) for c in cells)
            completes.setdefault(last, []).append(cells)

    def search(k, covered, spare):
        if len(found) >= cap:
            return
        if k == 16:
            if covered >= target_classes:
                found.append(tuple(v for row in grid for v in row))
            return
        y, x = order[k]
        for t in tiles:
            grid[y][x] = t
            new, extra, ok = set(covered), spare, True
            for cells in completes.get(k, []):
                c = canonical(tuple(grid[cy][cx] for cy, cx in cells))
                if c in target_classes and c not in new:
                    new.add(c)
                else:
                    extra += 1
                if extra > 16 - need:
                    ok = False
                    break
            if ok:
                search(k + 1, new, extra)
        grid[y][x] = -1

    search(0, set(), 0)
    return found, need


def _dihedral_permutations():
    """Index permutations of a flattened 2x2 window for build_catalog's eight variants (rotations, reflections)."""
    p, perms = np.arange(4).reshape(2, 2), []
    for _ in range(4):
        perms += [tuple(p.flat), tuple(np.fliplr(p).flat)]
        p = np.rot90(p)
    return tuple(perms)


PERMUTATIONS = _dihedral_permutations()


def canonical(window):
    return min(tuple(window[i] for i in perm) for perm in PERMUTATIONS)


def replay_recovered(inputs, go_scorer, workers):
    """Generate the first recovered input per Zelda figure on seeds 0–999."""
    panel = Panel(REPLAY_SEEDS)
    requests = {key: (ZELDA_DOMAIN, grid, ZELDA_WFC) for key, grid in inputs.items()}
    prefetch_go(panel, requests.values(), go_scorer, workers)
    rows = {"note": "Exploratory replay of the first recovered input for each Zelda example.",
            "endpoint_tolerance": TIE}
    for key, item in requests.items():
        quality = panel.quality(*item)
        scores = np.asarray(quality["scores"])
        target = REPLAY_TARGETS[key]
        rows[key] = {"input": item[1], "paper_endpoint": target, "seeds": [REPLAY_SEEDS.start, REPLAY_SEEDS.stop - 1],
                     "mean": float(scores.mean()), "median": float(np.median(scores)),
                     "q95": float(np.quantile(scores, .95)), "max": float(scores.max()),
                     "share_reaching_paper_endpoint": float(np.mean(scores >= target - TIE)),
                     "generation_success": quality["success_rate"], "statically_solvable": quality["qualifications"]["solvable"]}
    return rows


def run(output, record_dir, go_scorer, workers, command, *, elites_csv=ELITES):
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    papers = {d: read_curves(RECORDS / FIGURES[f][0], FIGURES[f][1]) for d, f in (("maze", "Fig. 2 Maze"), ("zelda", "Fig. 3 Zelda"))}
    mapping = json.loads(MAPPING.read_text(encoding="utf-8"))
    levels = {"maze/ea": maze_level(RECORDS / "paper_fig1a_maze_ea.png"), "maze/random": maze_level(RECORDS / "paper_fig1b_maze_random.png")}
    for key, name in (("zelda/ea", "paper_fig1c_zelda_ea.png"), ("zelda/random", "paper_fig1d_zelda_random.png")):
        classes = cell_classes(RECORDS / name)
        lookup = mapping[name]["classes"]
        levels[key] = np.vectorize(lambda c: lookup[str(c)])(classes)
    scores = {}
    for key, level in levels.items():
        domain, method = key.split("/")
        score = score_maze(level, path_target=32) if domain == "maze" else score_zelda(level)
        scores[key] = {"score": score.fitness, "paper_endpoint": papers[domain][method][-1],
                       "matches": abs(score.fitness - papers[domain][method][-1]) <= TIE,
                       "detail": {k: (v if not isinstance(v, (np.integer, np.floating)) else v.item())
                                  for k, v in score.__dict__.items()}, "level": np.asarray(level).tolist()}
    elite_rows = read_csv(elites_csv)
    maze = {}
    for key in ("maze/ea", "maze/random"):
        ids = maze_candidates(levels[key])
        maze[key] = {}
        for setting, found in ids.items():
            symmetry, periodic = SETTINGS[setting]
            means = enumeration_means(ENUMERATIONS[setting])
            maze[key][setting] = {"ids": found[:50], **describe([means[i] for i in found], elites(elite_rows, "maze", symmetry, periodic))}
    zelda, recovered = {}, {}
    rng = np.random.default_rng(RNG)
    panel = Panel(HELDOUT)
    for key in ("zelda/ea", "zelda/random"):
        found, need = zelda_candidates(levels[key])
        sample = [found[i] for i in sorted(rng.choice(len(found), size=min(ZELDA_SAMPLE, len(found)), replace=False))] if found else []
        items = [(ZELDA_DOMAIN, np.array(g).reshape(4, 4).tolist(), ZELDA_WFC) for g in sample]
        if items:
            prefetch_go(panel, items, go_scorer, workers)
            recovered[key] = np.array(found[0]).reshape(4, 4).tolist()
        qualities = [panel.quality(*item)["mean"] for item in items]
        zelda[key] = {"window_classes": need, "candidates": len(found), "capped": len(found) >= ZELDA_CAP,
                      "sampled": len(sample), "examples": [list(g) for g in sample[:10]],
                      **describe(qualities, elites(elite_rows, "zelda", 8, True))}
    output.mkdir(parents=True)
    write_json(output / "recovered_inputs.json", replay_recovered(recovered, go_scorer, workers))
    headline = "; ".join(f"{k} score {v['score']:.4f} vs paper {v['paper_endpoint']:.4f}" for k, v in scores.items())
    return record(output, record_dir, NAME, {
        "started": started, "note": "Scores of the paper's Fig. 1 levels and the inputs that could produce them",
        "output": output.resolve().relative_to(ROOT).as_posix(), "preregistration": "doc/E40-E43-preregistration.md",
        "headline": headline, "scores": scores, "maze_candidates": maze,
        "zelda_candidates": zelda, "tile_mapping": str(MAPPING.relative_to(ROOT).as_posix())}, ("recovered_inputs.json",), command)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--record-dir", type=Path)
    parser.add_argument("--elites-csv", type=Path, default=ELITES, help="E34 per-seed results for comparison with recovered inputs")
    parser.add_argument("--go-scorer", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    summary = run(args.output, args.record_dir, args.go_scorer.resolve(), args.workers,
                  shlex.join(["python", "-m", "Python.EA.figure1_forensics", *sys.argv[1:]]), elites_csv=args.elites_csv)
    print(summary["headline"])


if __name__ == "__main__":
    main()
