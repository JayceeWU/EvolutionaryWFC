"""Generate Python fixtures for the placement and repair-in-the-loop Zelda domains; run from the repo root:
uv run --locked python Go/ea/testdata/make_processed_golden.py"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from Python.EA import SearchConfig, run, zelda_placement_domain, zelda_repair_domain  # noqa: E402
from Python.WFC import Config  # noqa: E402


def without_timings(value):
    if isinstance(value, dict):
        return {k: without_timings(v) for k, v in value.items() if k != "elapsed_seconds"}
    if isinstance(value, list):
        return [without_timings(v) for v in value]
    return value


# (kind, domain arguments, method, seed, config)
CASES = [
    ("placement", {}, "ea", 0, SearchConfig(generations=4)),
    ("placement", {}, "random", 1, SearchConfig(population=4, generations=3, wfc=Config(symmetry=8))),
    ("placement", {"enemy_range": (2, 10), "path_target": 64}, "ea", 4,
     SearchConfig(population=4, generations=2, repeats=2)),
    ("repair", {}, "ea", 2, SearchConfig(generations=3)),
    ("repair", {"cap": 8, "penalty": 0.05}, "ea", 3, SearchConfig(population=4, generations=3, wfc=Config(symmetry=8))),
    ("repair", {"cap": 120, "penalty": 0.001}, "ea", 6, SearchConfig(population=4, generations=2)),
    ("repair", {}, "random", 5, SearchConfig(population=4, generations=2, wfc=Config(input_periodic=False))),
]


def main():
    runs = []
    for kind, args, method, seed, config in CASES:
        domain = (zelda_placement_domain if kind == "placement" else zelda_repair_domain)(**args)
        result = run(method, domain, seed=seed, config=config)
        grid = result.best.evaluation.grid
        runs.append({"kind": kind, "args": {k: list(v) if isinstance(v, tuple) else v for k, v in args.items()},
                     "result": without_timings(result.metadata()),
                     "best_grid": None if grid is None else [list(map(int, row)) for row in grid]})
        print(kind, method, seed, domain.name, result.best.fitness, flush=True)
    out = Path(__file__).with_name("processed_golden.json")
    out.write_text(json.dumps({"generator": "Go/ea/testdata/make_processed_golden.py", "runs": runs},
                              separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{out}: {len(runs)} runs")


if __name__ == "__main__":
    main()
