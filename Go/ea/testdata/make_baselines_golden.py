"""Generate Python fixtures for the ES/GA baselines; run from the repo root:
uv run --locked python Go/ea/testdata/make_baselines_golden.py"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from Python.EA import direct_maze_domain, direct_zelda_domain, maze_domain, zelda_domain  # noqa: E402
from Python.EA.baselines import BaselineConfig, run_baseline  # noqa: E402
from Python.WFC import Config  # noqa: E402


def without_timings(value):
    if isinstance(value, dict):
        return {k: without_timings(v) for k, v in value.items() if k != "elapsed_seconds"}
    if isinstance(value, list):
        return [without_timings(v) for v in value]
    return value


CASES = [  # (domain kind, method, seed, config)
    ("maze", "es", 0, BaselineConfig(population=10, offspring=10, budget=230)),
    ("maze", "ga", 1, BaselineConfig(population=10, offspring=10, budget=205, wfc=Config(symmetry=8))),
    ("zelda", "ga", 2, BaselineConfig(population=8, offspring=8, budget=60, tournament=3)),
    ("direct-maze", "es", 3, BaselineConfig(population=6, offspring=4, budget=150, mutation_rate=0.2)),
    ("direct-maze", "ga", 2**60 + 5, BaselineConfig(population=20, budget=310, crossover_rate=0.9, elitism=0.25)),
    ("direct-zelda", "es", 4, BaselineConfig(population=10, offspring=10, budget=120)),
    ("direct-zelda", "ga", 5, BaselineConfig(population=10, budget=125)),
    ("maze", "es", 6, BaselineConfig(budget=225, wfc=Config(symmetry=8))),
    ("direct-zelda", "ga", 7, BaselineConfig(budget=225)),
]
DOMAINS = {"maze": maze_domain, "zelda": zelda_domain, "direct-maze": direct_maze_domain,
           "direct-zelda": direct_zelda_domain}


def main():
    runs = []
    for kind, method, seed, config in CASES:
        result = run_baseline(method, DOMAINS[kind](), seed=seed, config=config)
        runs.append({"kind": kind, "result": without_timings(result.metadata())})
        print(kind, method, seed, result.evaluations, result.best.fitness, flush=True)
    out = Path(__file__).with_name("baselines_golden.json")
    out.write_text(json.dumps({"generator": "Go/ea/testdata/make_baselines_golden.py", "runs": runs},
                              separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
