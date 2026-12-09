"""Regenerate zelda_golden.json from Python.evaluation; run from EWFC: uv run --locked python Go/evaluation/testdata/make_zelda_golden.py"""
import json
import sys
from dataclasses import asdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from Python.WFC import Config  # noqa: E402
from Python.evaluation import evaluate_zelda, score_zelda  # noqa: E402
from Python.evaluation.zelda import BENCHMARK_TILES, TILES  # noqa: E402

SCORINGS = [((1, 25), 128), ((15, 25), 128), ((0, 0), 64), ((3, 200), 300)]


def placed_level(draw, wall_density, enemies):
    """Walls and floor, then exactly one player, key and door, so Rplay and both distances are exercised."""
    level = np.where(draw.random((16, 16)) < wall_density, 0, 1)
    cells = draw.choice(256, size=3 + enemies, replace=False)
    level.flat[cells[:3]] = (2, 3, 4)
    level.flat[cells[3:]] = draw.integers(5, 8, size=enemies)
    return level


def main():
    draw = np.random.default_rng(2026)
    levels = [np.zeros((16, 16), int), np.ones((16, 16), int)]
    levels += [draw.integers(0, 8, size=(16, 16)) for _ in range(40)]
    levels += [draw.choice(8, size=(16, 16), p=[0.3, 0.6, 0.01, 0.01, 0.01, 0.03, 0.02, 0.02]) for _ in range(60)]
    for density in (0.0, 0.2, 0.35, 0.5, 0.7):
        levels += [placed_level(draw, density, int(draw.integers(0, 40))) for _ in range(40)]
    corridor = np.zeros((16, 16), int)
    corridor[8] = 1
    corridor[8, [0, 7, 15]] = (2, 3, 4)  # player-key 7 steps, key-door 8 steps
    levels.append(corridor)
    scores = [{"level": level.tolist(),
               "results": [{"enemy_range": list(enemy_range), "path_target": target,
                            **asdict(score_zelda(level, enemy_range=enemy_range, path_target=target))}
                           for enemy_range, target in SCORINGS]} for level in levels]
    evaluations = []
    for i in range(160):
        tiles = (TILES, BENCHMARK_TILES)[i % 2]
        genotype = draw.choice(tiles, size=(4, 4))
        seed, config = int(draw.integers(2**63)), Config(input_periodic=i % 4 != 0)
        enemy_range, target = SCORINGS[i % len(SCORINGS)]
        e = evaluate_zelda(genotype, seed=seed, config=config, tiles=tiles, enemy_range=enemy_range,
                           path_target=target)
        evaluations.append({"genotype": genotype.tolist(), "seed": seed, "input_periodic": config.input_periodic,
                            "tiles": list(tiles), "enemy_range": list(enemy_range), "path_target": target,
                            "status": e.status, "fitness": e.fitness,
                            "score": asdict(e.score) if e.score is not None else None})
    out = Path(__file__).with_name("zelda_golden.json")
    out.write_text(json.dumps({"generator": "Go/evaluation/testdata/make_zelda_golden.py", "scores": scores,
                               "evaluations": evaluations}, separators=(",", ":")), encoding="utf-8")
    results = [r for s in scores for r in s["results"]]
    playable = sum(r["play"] > 0 for r in results)
    statuses = {s: sum(e["status"] == s for e in evaluations) for s in ("success", "contradiction")}
    print(f"{out}: {len(scores)} levels x {len(SCORINGS)} scorings ({playable} with Rplay > 0), "
          f"{len(evaluations)} evaluations {statuses}")


if __name__ == "__main__":
    main()
