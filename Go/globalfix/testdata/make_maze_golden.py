"""Run from the repository root to record the Python Maze repair cases."""
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from Python.globalfix import repair_maze  # noqa: E402


def exact_case(level):
    repaired = repair_maze(level)
    return {
        "level": level.tolist(),
        **repaired.metadata(),
        "carve_level": repaired.carve_level.tolist(),
        "fill_level": repaired.fill_level.tolist(),
    }


if __name__ == "__main__":
    rng = np.random.default_rng(2026)
    levels = [np.zeros((8, 8), dtype=int), np.ones((8, 8), dtype=int), np.indices((8, 8)).sum(axis=0) % 2]
    for density in (0.15, 0.35, 0.5, 0.65, 0.85):
        levels.extend((rng.random((8, 8)) <= density).astype(int) for _ in range(3))
    text = ",\n".join("  " + json.dumps(exact_case(level)) for level in levels)
    Path(__file__).with_name("maze_golden.json").write_text("[\n" + text + "\n]\n", encoding="utf-8")
