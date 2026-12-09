"""Generate independent Zelda search fixtures from Python; run from the repo root."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from Python.EA import SearchConfig, run, zelda_domain  # noqa: E402
from Python.WFC import Config  # noqa: E402


def without_timings(value):
    if isinstance(value, dict):
        return {k: without_timings(v) for k, v in value.items() if k != "elapsed_seconds"}
    if isinstance(value, list):
        return [without_timings(v) for v in value]
    return value


CASES = [
    ("ea", 8, (1, 25), 128, 0, SearchConfig(generations=10)),
    ("random", 8, (1, 25), 128, 1, SearchConfig(generations=10)),
    ("ea", 6, (15, 25), 32, 2, SearchConfig(population=4, generations=5)),
    ("random", 6, (0, 10), 64, 3, SearchConfig(population=4, generations=5)),
    ("ea", 8, (1, 25), 128, 4,
     SearchConfig(population=4, generations=5, wfc=Config(input_periodic=False))),
    ("random", 8, (1, 25), 128, 5,
     SearchConfig(population=4, generations=3, wfc=Config(max_steps=0))),
]


def main():
    runs = []
    for method, count, enemies, target, seed, config in CASES:
        result = run(method, zelda_domain(tuple(range(count)), enemies, target), seed=seed, config=config)
        grid = result.best.evaluation.wfc.grid
        runs.append({"tiles": list(range(count)), "enemy_range": enemies, "path_target": target,
                     "result": without_timings(result.metadata()),
                     "best_grid": None if grid is None else grid.tolist()})
        print(method, count, seed, result.best.fitness, flush=True)
    Path(__file__).with_name("zelda_golden.json").write_text(
        json.dumps({"generator": "Go/ea/testdata/make_zelda_golden.py", "runs": runs},
                   separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
