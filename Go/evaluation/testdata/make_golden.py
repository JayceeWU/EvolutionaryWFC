"""Regenerate golden.json from Python.evaluation; run from EWFC: uv run --locked python Go/evaluation/testdata/make_golden.py"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from Python.WFC import Config  # noqa: E402
from Python.evaluation import evaluate_maze, score_maze  # noqa: E402


def main():
    draw = np.random.default_rng(2026)
    levels = [np.zeros((8, 8), int), np.ones((8, 8), int)]
    for density in (0.2, 0.4, 0.5, 0.6, 0.8):
        levels += [(draw.random((8, 8)) < density).astype(int) for _ in range(100)]
    scores = []
    for level in levels:
        a, b = score_maze(level, path_target=16), score_maze(level, path_target=32)
        scores.append({"level": level.tolist(), "regions": a.regions, "path": a.path,
                       "fitness16": a.fitness, "fitness32": b.fitness})
    evaluations = []
    for i in range(120):
        genotype = draw.choice((0, 1), size=(4, 4))
        seed, config, target = int(draw.integers(2**63)), Config(input_periodic=i % 3 != 0), (16, 32)[i % 2]
        e = evaluate_maze(genotype, seed=seed, config=config, path_target=target)
        evaluations.append({"genotype": genotype.tolist(), "seed": seed, "input_periodic": config.input_periodic,
                            "path_target": target, "status": e.status, "fitness": e.fitness,
                            "regions": e.regions, "path": e.path})
    out = Path(__file__).with_name("golden.json")
    out.write_text(json.dumps({"generator": "Go/evaluation/testdata/make_golden.py", "scores": scores,
                               "evaluations": evaluations}, separators=(",", ":")), encoding="utf-8")
    statuses = {s: sum(e["status"] == s for e in evaluations) for s in ("success", "contradiction")}
    print(f"{out}: {len(scores)} levels, {len(evaluations)} evaluations {statuses}")


if __name__ == "__main__":
    main()
