"""Regenerate golden.json from Python.evaluation; run from EWFC: uv run --locked python Go/enumerate/testdata/make_golden.py

Genotype IDs are decoded here independently of the Go code: format(id, "016b") read row by row.
"""
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from Python.WFC import Config  # noqa: E402
from Python.evaluation import evaluate_maze  # noqa: E402

SEEDS = list(range(30))
PATH_TARGET = 32


def genotype(genotype_id):
    return np.array([int(bit) for bit in format(genotype_id, "016b")]).reshape(4, 4)


def case(genotype_id, config):
    evaluations = [evaluate_maze(genotype(genotype_id), seed=seed, config=config, path_target=PATH_TARGET)
                   for seed in SEEDS]
    scores = np.array([e.fitness for e in evaluations], dtype=float)
    return {"id": genotype_id, "genotype": genotype(genotype_id).tolist(), "input_periodic": config.input_periodic,
            "scores": scores.tolist(), "failed": [s for s, e in zip(SEEDS, evaluations) if e.status != "success"],
            "mean": float(np.mean(scores)), "std": float(np.std(scores)), "total": math.fsum(scores),
            "success_rate": sum(e.status == "success" for e in evaluations) / len(SEEDS)}


def main():
    draw = np.random.default_rng(2026)
    # Edges of the encoding, the Maze example (Python/WFC/examples/maze.json) and random IDs.
    fixed = [0, 1, 0x8000, 0xFFFF, 0b0000_0110_0100_0111]
    periodic = fixed + [int(i) for i in draw.choice(2**16, 40, replace=False)]
    nonperiodic = [int(i) for i in draw.choice(2**16, 12, replace=False)]
    cases = [case(i, Config()) for i in periodic] + [case(i, Config(input_periodic=False)) for i in nonperiodic]

    sums = []
    for length in (1, 2, 7, 8, 9, 30, 31, 129, 300):
        for _ in range(4):
            values = draw.random(length) * (10.0 ** draw.integers(-20, 1, length))
            sums.append({"values": values.tolist(), "fsum": math.fsum(values)})
    sums.append({"values": [1.0, 1e-16, 1e-16, 1e-16], "fsum": math.fsum([1.0, 1e-16, 1e-16, 1e-16])})
    sums.append({"values": [5e-324, 1.0, 5e-324], "fsum": math.fsum([5e-324, 1.0, 5e-324])})

    out = Path(__file__).with_name("golden.json")
    out.write_text(json.dumps({"generator": "Go/enumerate/testdata/make_golden.py", "seeds": SEEDS,
                               "path_target": PATH_TARGET, "cases": cases, "sums": sums},
                              separators=(",", ":")), encoding="utf-8")
    failures = sum(len(c["failed"]) for c in cases)
    print(f"{out}: {len(cases)} genotypes x {len(SEEDS)} seeds ({failures} failed generations), {len(sums)} sums")


if __name__ == "__main__":
    main()
