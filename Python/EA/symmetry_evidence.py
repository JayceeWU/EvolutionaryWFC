"""E18: evidence that the paper's WFC used rotated/reflected patterns (symmetry > 1) for Zelda.

Three checks, none of which depends on our assumptions about the Zelda score's free parameters:
  1. Fig. 1(c)/(d) maps: with 2x2 patterns from a periodic 4x4 input, symmetry 1 allows at most 16 distinct
     2x2 windows in any output (9 without wrapping); count the paper's.
  2. With symmetry 1 most outputs are an exact tiling of the input, whose score (Rplay = 0 with 16 copies of
     every entity) depends only on the input's entity counts; with symmetry 8 none are.
  3. Which plateaus of the paper's Fig. 3 lie on that tiling-score lattice.
Run from EWFC: python -m Python.EA.symmetry_evidence --output Python/EA/experiments/e18_zelda_random_gap
"""
import argparse
import itertools
import json
from pathlib import Path

import numpy as np
from PIL import Image

from Python.WFC import Config, generate
from Python.evaluation import score_zelda
from .paper_figures import FIGURES, read_curves
from .common import write_json

HERE = Path(__file__).resolve().parent / "experiments"
FIG1 = {"Fig. 1(c) Zelda EA": "paper_fig1c_zelda_ea.png", "Fig. 1(d) Zelda random": "paper_fig1d_zelda_random.png"}
TILE_PX = 16
TOLERANCE = 0.0005  # paper values are read to ~0.0003


def tile_classes(path, threshold=12):
    """16x16 grid of tile classes: 16-px blocks grouped greedily by mean absolute RGB difference."""
    img = np.asarray(Image.open(path).convert("RGB")).astype(int)
    rows, cols = img.shape[0] // TILE_PX, img.shape[1] // TILE_PX
    blocks = img[:rows * TILE_PX, :cols * TILE_PX].reshape(rows, TILE_PX, cols, TILE_PX, 3)
    blocks = blocks.transpose(0, 2, 1, 3, 4).reshape(rows * cols, -1)
    labels, representatives = [], []
    for block in blocks:
        for k, rep in enumerate(representatives):
            if np.abs(block - rep).mean() < threshold:
                labels.append(k)
                break
        else:
            representatives.append(block)
            labels.append(len(representatives) - 1)
    return np.array(labels).reshape(rows, cols)


def windows(grid, size=2):
    return {tuple(grid[y:y + size, x:x + size].ravel())
            for y in range(grid.shape[0] - size + 1) for x in range(grid.shape[1] - size + 1)}


def canonical(window, size=2):
    """Smallest of a window's 8 rotations/reflections."""
    w, variants = np.array(window).reshape(size, size), []
    for _ in range(4):
        variants += [tuple(w.ravel()), tuple(np.fliplr(w).ravel())]
        w = np.rot90(w)
    return min(variants)


def is_tiling(output, sample):
    h, w = sample.shape
    tiled = np.tile(sample, (output.shape[0] // h + 2, output.shape[1] // w + 2))
    return any(np.array_equal(output, tiled[dy:dy + output.shape[0], dx:dx + output.shape[1]])
               for dy in range(h) for dx in range(w))


def tiling_fraction(symmetry, samples, seed=2026, tiles=8):
    """Share of successful 16x16 generations from uniform random 4x4 inputs that tile their input exactly."""
    rng = np.random.default_rng(seed)
    succeeded = tiled = 0
    for _ in range(samples):
        sample = rng.integers(0, tiles, size=(4, 4))
        result = generate(sample, output_shape=(16, 16), seed=int(rng.integers(2**31)), config=Config(symmetry=symmetry))
        if result.status == "success":
            succeeded += 1
            tiled += is_tiling(np.asarray(result.grid), sample)
    return {"samples": samples, "succeeded": succeeded, "exact_tilings": tiled, "fraction": tiled / succeeded}


def tiling_scores():
    """Every score an exact tiling can get: it depends only on the input's player/key/door/enemy counts."""
    scores = set()
    for counts in itertools.product(range(17), repeat=4):
        if sum(counts) > 16:
            continue
        flat, i = np.ones(16, int), 0  # empty floor, then players, keys, doors, enemies
        for tile, n in zip((2, 3, 4, 5), counts):
            flat[i:i + n] = tile
            i += n
        scores.add(float(score_zelda(np.tile(flat.reshape(4, 4), (4, 4))).fitness))
    return np.array(sorted(scores))


def plateaus(values):
    out = []
    for g, v in enumerate(values):
        if not out or abs(v - out[-1][1]) > 1e-9:
            out.append((g + 1, v))
    return out


def evidence(samples=300):
    report = {"figure1": {}, "tiling": {}, "fig3_plateaus": {}}
    for title, name in FIG1.items():
        grid = tile_classes(HERE / name)
        found = windows(grid)
        report["figure1"][title] = {"tile_classes": int(grid.max() + 1), "distinct_2x2_windows": len(found),
                                    "distinct_up_to_rotation_reflection": len({canonical(w) for w in found}),
                                    "symmetry1_maximum": 16, "symmetry1_maximum_nonperiodic_input": 9}
    for symmetry in (1, 8):
        report["tiling"][f"symmetry_{symmetry}"] = tiling_fraction(symmetry, samples)
    lattice = tiling_scores()
    report["tiling_scores"] = {"count": len(lattice), "between_0.59_and_0.70": [round(v, 4) for v in lattice
                                                                                if 0.59 <= v <= 0.70]}
    curves = read_curves(HERE / FIGURES["Fig. 3 Zelda"][0], FIGURES["Fig. 3 Zelda"][1])
    for method, values in curves.items():
        report["fig3_plateaus"][method] = [
            {"generation": g, "value": round(v, 4), "nearest_tiling_score": round(float(lattice[np.argmin(np.abs(lattice - v))]), 4),
             "on_lattice": bool(np.min(np.abs(lattice - v)) <= TOLERANCE),
             "note": "first point, read to ~0.002 only" if g == 1 else ""}
            for g, v in plateaus(values)]
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, required=True, help="new directory for evidence.json")
    parser.add_argument("--samples", type=int, default=300, help="random inputs per symmetry for the tiling check")
    args = parser.parse_args(argv)
    args.output.mkdir(parents=True)
    report = evidence(args.samples)
    write_json(args.output / "evidence.json", report)
    print(json.dumps({"figure1": report["figure1"], "tiling": report["tiling"],
                      "fig3_off_lattice": {m: [p["value"] for p in ps if not p["on_lattice"]]
                                           for m, ps in report["fig3_plateaus"].items()}}, indent=2))


if __name__ == "__main__":
    main()
