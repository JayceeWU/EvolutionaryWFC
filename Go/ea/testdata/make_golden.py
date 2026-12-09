"""Regenerate golden.json from Python.EA; run from EWFC: uv run --locked python Go/ea/testdata/make_golden.py"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from Python.EA import SearchConfig, maze_domain, run  # noqa: E402
from Python.WFC import Config  # noqa: E402

CASES = [
    ("ea", 32, 0, SearchConfig()),
    ("ea", 32, 1, SearchConfig()),
    ("random", 32, 0, SearchConfig()),
    ("random", 32, 2, SearchConfig()),
    ("ea", 16, 3, SearchConfig(population=6, generations=30, tournament=2, wfc=Config(input_periodic=False))),
    ("ea", 32, 4, SearchConfig(population=4, generations=10, wfc=Config(max_steps=0))),
    ("ea", 32, 2**40, SearchConfig(generations=40, min_mutations=2, max_mutations=4, std_reference=0.1,
                                   initial_p=0.3, p_decay=0.8, p_min=0.2, p_max=0.9)),
    ("ea", 32, 5, SearchConfig(generations=30, wfc=Config(symmetry=8, output_periodic=True))),
]


def main():
    runs = []
    for method, target, seed, config in CASES:
        result = run(method, maze_domain(target), seed=seed, config=config)
        grid = result.best.evaluation.wfc.grid
        runs.append({"path_target": target, "result": result.metadata(),
                     "best_grid": None if grid is None else grid.tolist()})
        print(method, target, seed, result.best.fitness)
    out = Path(__file__).with_name("golden.json")
    out.write_text(json.dumps({"generator": "Go/ea/testdata/make_golden.py", "runs": runs},
                              separators=(",", ":")), encoding="utf-8")
    print(f"{out}: {len(runs)} runs")


if __name__ == "__main__":
    main()
