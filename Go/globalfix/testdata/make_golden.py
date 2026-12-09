"""Regenerate golden.json from Python.globalfix; run from EWFC:
uv run --locked python Go/globalfix/testdata/make_golden.py"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from Python.WFC import Config, generate  # noqa: E402
from Python.globalfix import PLACEMENT_TILES, place, repair  # noqa: E402

CAP = 40


def corridor():
    grid = np.zeros((16, 16), int)
    grid[1, :5] = [2, 1, 4, 1, 3]   # door between player and key in a one-cell corridor
    return grid


def main():
    rng = np.random.default_rng(2026)
    layouts, levels = [], [corridor(), np.zeros((16, 16), int), np.ones((16, 16), int)]
    # Entity-heavy, medium and sparse inputs; sparse ones give small repair costs.
    weights = {"heavy": [1, 1, 1, 1, 1, 1, 1, 1], "medium": [3, 4, 1, 1, 1, 1, 1, 1], "sparse": [6, 8, .4, .4, .4, 1, 1, 1]}
    for symmetry in (1, 8):
        config = Config(symmetry=symmetry)
        for name, w in weights.items():
            p = np.array(w) / sum(w)
            for _ in range(20):
                raw = generate(rng.choice(8, size=(4, 4), p=p), output_shape=(16, 16), seed=int(rng.integers(2**31)),
                               config=config)
                if raw.status == "success":
                    levels.append(raw.grid)
        for _ in range(25):
            raw = generate(rng.choice(PLACEMENT_TILES, size=(4, 4)), output_shape=(16, 16),
                           seed=int(rng.integers(2**31)), config=config)
            if raw.status == "success":
                layouts.append(raw.grid)
    cases = {"place": [], "repair": []}
    for grid in layouts + [np.zeros((16, 16), int), np.ones((16, 16), int)]:
        r = place(grid)
        cases["place"].append({"level": grid.tolist(), "result": r.metadata(), "out": r.level.tolist()})
    known = 0
    for grid in levels + layouts:
        r = repair(grid, CAP)
        known += r.cost is not None
        cases["repair"].append({"level": grid.tolist(), "result": r.metadata(), "out": r.level.tolist()})
    out = Path(__file__).with_name("golden.json")
    out.write_text(json.dumps({"generator": "Go/globalfix/testdata/make_golden.py", "cap": CAP, **cases},
                              separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{out}: {len(cases['place'])} placements, {len(cases['repair'])} repairs ({known} with known cost)")


if __name__ == "__main__":
    main()
