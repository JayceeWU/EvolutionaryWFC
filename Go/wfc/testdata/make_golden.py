"""Regenerate golden.json from Python.WFC; run from EWFC: uv run --locked python Go/wfc/testdata/make_golden.py"""
import json
import sys
from dataclasses import asdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from Python.WFC.core import Config, build_catalog, generate  # noqa: E402

EXAMPLES = ROOT / "Python/WFC/examples"
SAMPLES = {name: json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8")) for name in ("maze", "zelda")}


def config_json(config):
    return asdict(config)


def generation(sample, shape, seed, config):
    result = generate(sample, output_shape=shape, seed=seed, config=config)
    return {"sample": np.asarray(sample).tolist(), "height": shape[0], "width": shape[1], "seed": seed,
            "config": config_json(config), "status": result.status, "steps": result.steps,
            "pattern_count": result.pattern_count,
            "grid": None if result.grid is None else result.grid.tolist()}


def main():
    catalogs = []
    for name, size, symmetry, periodic in [("maze", 2, 1, True), ("maze", 2, 1, False), ("maze", 2, 8, True),
                                           ("maze", 3, 1, True), ("zelda", 2, 1, True), ("zelda", 2, 1, False),
                                           ("zelda", 2, 8, True), ("zelda", 3, 2, False)]:
        config = Config(pattern_size=size, input_periodic=periodic, symmetry=symmetry)
        catalog = build_catalog(SAMPLES[name], config)
        catalogs.append({"sample": name, "config": config_json(config),
                         "patterns": [p.flatten().tolist() for p in catalog.patterns],
                         "weights": catalog.weights.tolist(),
                         "allowed": [[a.tolist() for a in direction] for direction in catalog.allowed]})

    gens = []
    for seed in range(30):
        gens.append(generation(SAMPLES["maze"], (8, 8), seed, Config()))
        gens.append(generation(SAMPLES["zelda"], (16, 16), seed, Config()))
    for seed in range(10):
        gens.append(generation(SAMPLES["maze"], (8, 8), seed, Config(symmetry=8)))
        gens.append(generation(SAMPLES["maze"], (8, 8), seed, Config(output_periodic=True)))
        gens.append(generation(SAMPLES["zelda"], (16, 16), seed, Config(pattern_size=3)))
        gens.append(generation(SAMPLES["maze"], (5, 9), seed, Config(input_periodic=False)))
    for max_steps in (0, 3):
        gens.append(generation(SAMPLES["maze"], (8, 8), 7, Config(max_steps=max_steps)))
    # Random genotypes as the EA draws them: 4x4 tiles, WFC seeds below 2**63.
    draw = np.random.default_rng(2026)
    for i in range(150):
        genotype = draw.choice((0, 1), size=(4, 4))
        gens.append(generation(genotype, (8, 8), int(draw.integers(2**63)), Config(input_periodic=i % 2 == 0)))
    for i in range(40):
        genotype = draw.choice(6, size=(4, 4))
        gens.append(generation(genotype, (16, 16), int(draw.integers(2**63)), Config(input_periodic=i % 2 == 0)))

    golden = {"generator": "Go/wfc/testdata/make_golden.py", "numpy": np.__version__,
              "samples": SAMPLES, "catalogs": catalogs, "generations": gens}
    out = Path(__file__).with_name("golden.json")
    out.write_text(json.dumps(golden, separators=(",", ":")), encoding="utf-8")
    statuses = {s: sum(g["status"] == s for g in gens) for s in ("success", "contradiction", "step_limit")}
    print(f"{out}: {len(catalogs)} catalogs, {len(gens)} generations {statuses}")


if __name__ == "__main__":
    main()
