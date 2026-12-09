"""Generate Python fixtures for repeated evaluation (SearchConfig.repeats); run from the repo root:
uv run --locked python Go/ea/testdata/make_repeats_golden.py"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from Python.EA import SearchConfig, direct_maze_domain, maze_domain, run, zelda_domain  # noqa: E402
from Python.WFC import Config  # noqa: E402


def without_timings(value):
    if isinstance(value, dict):
        return {k: without_timings(v) for k, v in value.items() if k != "elapsed_seconds"}
    if isinstance(value, list):
        return [without_timings(v) for v in value]
    return value


# (domain kind, method, seed, config); nonperiodic inputs and max_steps=0 produce partial failures.
CASES = [
    ("maze", "ea", 0, SearchConfig(generations=6, repeats=2)),
    ("maze", "random", 1, SearchConfig(generations=4, repeats=3)),
    ("maze", "ea", 2, SearchConfig(population=4, generations=8, repeats=5, wfc=Config(input_periodic=False))),
    ("maze", "ea", 2**60 + 3, SearchConfig(population=4, generations=3, repeats=2, wfc=Config(max_steps=0))),
    ("zelda", "ea", 0, SearchConfig(generations=4, repeats=2)),
    ("zelda", "random", 3, SearchConfig(population=4, generations=3, repeats=2, wfc=Config(input_periodic=False))),
    ("direct-maze", "ea", 0, SearchConfig(population=4, generations=3, repeats=2)),
]
DOMAINS = {"maze": maze_domain, "zelda": zelda_domain, "direct-maze": direct_maze_domain}


def main():
    runs = []
    for kind, method, seed, config in CASES:
        domain = DOMAINS[kind]()
        result = run(method, domain, seed=seed, config=config)
        evaluation = result.best.evaluation
        grid = evaluation.grid if kind.startswith("direct") else evaluation.wfc.grid
        runs.append({"kind": kind, "result": without_timings(result.metadata()),
                     "best_grid": None if grid is None else grid.tolist()})
        rates = sorted({h["success_rate"] for h in result.history})
        print(kind, method, seed, f"repeats={config.repeats}", result.best.fitness, "success rates", rates, flush=True)
    out = Path(__file__).with_name("repeats_golden.json")
    out.write_text(json.dumps({"generator": "Go/ea/testdata/make_repeats_golden.py", "runs": runs},
                              separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{out}: {len(runs)} runs")


if __name__ == "__main__":
    main()
