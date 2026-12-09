"""Evaluate 4x4 binary genotypes through WFC and BinaryProblem Maze scoring."""
import argparse
import json
import platform
from importlib.metadata import distribution, version
from pathlib import Path
from statistics import mean

import numpy as np

from Python.WFC import Config
from .maze import MAZE_SIZE, evaluate_maze, maze_path_target, maze_problem

ROOT = Path(__file__).resolve().parents[2]


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", type=Path, default=ROOT / "Python/WFC/examples/maze.json")
    seeds = parser.add_mutually_exclusive_group()
    seeds.add_argument("--seed", type=int, default=0)
    seeds.add_argument("--seed-range", nargs=2, type=int, metavar=("START", "STOP"))
    parser.add_argument("--pattern-size", type=int, default=2)
    parser.add_argument("--input-periodic", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--output-periodic", action=argparse.BooleanOptionalAction, default=False)
    parser.add_argument("--symmetry", type=int, choices=range(1, 9), default=1)
    parser.add_argument("--max-steps", type=int)
    parser.add_argument("--size", type=int, default=MAZE_SIZE, help="Maze output width and height (default 8)")
    parser.add_argument("--path-target", type=int, help="Maze path target (default half the level area)")
    parser.add_argument("--output", type=Path, default=ROOT / "runs/maze_evaluation")
    args = parser.parse_args()
    if args.seed_range is not None and not 0 <= args.seed_range[0] < args.seed_range[1]:
        parser.error("--seed-range requires 0 <= START < STOP")
    output = args.output.resolve()
    runs = list(range(*args.seed_range)) if args.seed_range is not None else [args.seed]
    if args.sample.suffix.lower() == ".npy":
        sample = np.load(args.sample)
    else:
        sample = np.asarray(json.loads(args.sample.read_text(encoding="utf-8")))
    config = Config(args.pattern_size, args.input_periodic, args.output_periodic, args.symmetry, args.max_steps)
    target = maze_path_target(args.path_target, args.size)
    results = [evaluate_maze(sample, seed=seed, config=config, path_target=target, size=args.size)
               for seed in runs]
    output.mkdir(parents=True)
    np.save(output / "input.npy", sample)
    write_json(output / "input.json", sample.tolist())
    records = []
    for result in results:
        dest = output / f"seed_{result.wfc.seed}"
        dest.mkdir()
        record = result.metadata()
        write_json(dest / "result.json", record)
        if result.status == "success":
            np.save(dest / "output.npy", result.wfc.grid)
            write_json(dest / "output.json", result.wfc.grid.tolist())
            maze_problem().render(result.wfc.grid).save(dest / "output.png")
        records.append(record)
    successful = [r for r in results if r.status == "success"]
    direct_url = distribution("pcg-benchmark").read_text("direct_url.json")
    summary = {"sample": str(args.sample), "path_target": target, "runs": len(results),
               "success_rate": len(successful) / len(results),
               "mean_fitness": mean(r.fitness for r in results),
               "mean_success_fitness": mean(r.fitness for r in successful) if successful else None,
               "mean_elapsed_seconds": mean(r.elapsed_seconds for r in results),
               "outcomes": {s: sum(r.status == s for r in results)
                            for s in ("success", "contradiction", "step_limit")},
               "environment": {"python": platform.python_version(),
                               **{p: version(p) for p in ("numpy", "pillow", "pcg-benchmark")},
                               "benchmark_source": json.loads(direct_url) if direct_url else None},
               "records": records}
    if args.size != MAZE_SIZE:
        summary["size"] = args.size
    write_json(output / "summary.json", summary)
    print(json.dumps({k: v for k, v in summary.items() if k != "records"}, indent=2))


if __name__ == "__main__":
    main()
