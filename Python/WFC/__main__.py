"""Run from EWFC: uv run python -m Python.WFC --help."""
import argparse
import json
import platform
from importlib.metadata import version
from pathlib import Path
from statistics import mean

import numpy as np
from PIL import Image

from .core import Config, generate


def preview(grid, path, palette):
    # Display colors are deliberately separate from game tile semantics.
    colors = np.array([palette[int(v)] for v in grid.flat], dtype=np.uint8)
    image = Image.fromarray(colors.reshape(*grid.shape, 3))
    image.resize((grid.shape[1] * 20, grid.shape[0] * 20), Image.Resampling.NEAREST).save(path)


def load_sample(path):
    if path.suffix.lower() == ".json":
        return np.asarray(json.loads(path.read_text(encoding="utf-8"))), None
    if path.suffix.lower() == ".npy":
        return np.load(path), None
    with Image.open(path) as image:
        rgb = np.asarray(image.convert("RGB"))
    palette, indices = {}, {}
    grid = np.empty(rgb.shape[:2], dtype=np.int64)
    for y, x in np.ndindex(grid.shape):
        color = tuple(int(v) for v in rgb[y, x])
        if color not in indices:
            indices[color] = len(indices)
            palette[indices[color]] = color
        grid[y, x] = indices[color]
    return grid, palette


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", type=Path, help="2D integer JSON/NPY or PNG (colors become tile IDs)")
    parser.add_argument("--preset", choices=("maze", "zelda"), default="maze")
    parser.add_argument("--height", type=int)
    parser.add_argument("--width", type=int)
    seeds = parser.add_mutually_exclusive_group()
    seeds.add_argument("--seed", type=int, default=0)
    seeds.add_argument("--seeds", type=int, nargs="+", help="Explicit seeds, e.g. --seeds 0 1 2")
    seeds.add_argument("--seed-range", type=int, nargs=2, metavar=("START", "STOP"), help="Half-open range")
    parser.add_argument("--pattern-size", type=int, default=2)
    parser.add_argument("--input-periodic", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--output-periodic", action=argparse.BooleanOptionalAction, default=False)
    parser.add_argument("--symmetry", type=int, choices=range(1, 9), default=1)
    parser.add_argument("--max-steps", type=int)
    parser.add_argument("--output", type=Path, required=True, help="new run directory")
    args = parser.parse_args()
    if args.seed_range is not None and not 0 <= args.seed_range[0] < args.seed_range[1]:
        parser.error("--seed-range requires 0 <= START < STOP")
    sample_path = args.sample or Path(__file__).parent / "examples" / f"{args.preset}.json"
    sample, palette = load_sample(sample_path)
    if palette is None:
        palette = {int(v): tuple(int(c) for c in np.random.default_rng(int(v) % (2**64)).integers(40, 240, 3))
                   for v in np.unique(sample)}
    config = Config(args.pattern_size, args.input_periodic, args.output_periodic, args.symmetry, args.max_steps)
    size = 8 if args.preset == "maze" else 16
    shape = (args.height if args.height is not None else size, args.width if args.width is not None else size)
    runs = args.seeds if args.seeds is not None else (
        list(range(*args.seed_range)) if args.seed_range is not None else [args.seed])
    results = [generate(sample, output_shape=shape, seed=seed, config=config) for seed in runs]
    args.output.mkdir(parents=True, exist_ok=False)
    np.save(args.output / "input.npy", sample)
    preview(sample, args.output / "input.png", palette)
    (args.output / "palette.json").write_text(json.dumps(palette, indent=2), encoding="utf-8")
    records = []
    for result in results:
        dest = args.output / f"seed_{result.seed}"
        dest.mkdir()
        record = result.metadata() | {"output_shape": shape}
        (dest / "result.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
        if result.grid is not None:
            np.save(dest / "output.npy", result.grid)
            (dest / "output.json").write_text(json.dumps(result.grid.tolist()), encoding="utf-8")
            preview(result.grid, dest / "output.png", palette)
        records.append(record)
    summary = {"sample": str(sample_path), "output_shape": shape,
               "environment": {"python": platform.python_version(), "numpy": version("numpy"),
                               "pillow": version("pillow")},
               "runs": len(results), "success_rate": sum(r.status == "success" for r in results) / len(results),
               "outcomes": {s: sum(r.status == s for r in results)
                            for s in ("success", "contradiction", "step_limit")},
               "mean_elapsed_seconds": mean(r.elapsed_seconds for r in results), "records": records}
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "records"}, indent=2))


if __name__ == "__main__":
    main()
