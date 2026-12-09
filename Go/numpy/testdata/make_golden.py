"""Regenerate golden.json from NumPy; run from EWFC: uv run --locked python Go/numpy/testdata/make_golden.py"""
import json
from pathlib import Path

import numpy as np

HIGHS = [1, 2, 3, 8, 16, 1000, 2**31, 2**32 - 1, 2**32, 2**32 + 1, 2**40, 2**63]
CHOICES = [(10, 3), (16, 1), (16, 5), (5, 5), (1, 1), (3, 0), (300, 40)]


def op_sequence(seed, length, plan):
    """Interleave Generator calls so the 32-bit buffer carries across methods, as in Python.EA."""
    rng = np.random.default_rng(seed)
    ops = []
    for _ in range(length):
        kind = plan.choice(["random", "integers", "choice", "tiles"])
        if kind == "random":
            ops.append({"op": "random", "args": [], "float": float(rng.random())})
        elif kind == "integers":
            high, size = int(plan.choice(HIGHS)), int(plan.integers(1, 6))
            ops.append({"op": "integers", "args": [high, size], "ints": [int(v) for v in rng.integers(high, size=size)]})
        elif kind == "choice":
            n, k = CHOICES[plan.integers(len(CHOICES))]
            ops.append({"op": "choice", "args": [n, k], "ints": [int(v) for v in rng.choice(n, size=k, replace=False)]})
        else:  # rng.choice(tiles) and rng.choice(tiles, size=...) as random_population and mutate use them
            m, size = int(plan.integers(1, 9)), int(plan.integers(0, 4))
            tiles = np.arange(m)
            out = [int(rng.choice(tiles))] if size == 0 else [int(v) for v in rng.choice(tiles, size=(size, 4)).flat]
            ops.append({"op": "tiles", "args": [m, size], "ints": out})
    return ops


def main():
    seeds = [{"seed": s, "state": [int(v) for v in np.random.SeedSequence(s).generate_state(4, np.uint64)],
              "random": np.random.default_rng(s).random(8).tolist()} for s in (0, 1, 42, 2**32 + 5, 2**63 - 1)]
    plan = np.random.default_rng(2026)
    sequences = [{"seed": s, "ops": op_sequence(s, 400, plan)} for s in (0, 7, 2**40 + 3)]
    stats = []
    for n in (1, 2, 7, 8, 9, 10, 15, 16, 17, 100, 128, 129, 200, 300, 1000):
        a = plan.normal(size=n) * plan.choice([1e-3, 1.0, 1e6]) + plan.choice([0.0, 0.5, 1e3])
        stats.append({"values": a.tolist(), "sum": float(a.sum()), "mean": float(a.mean()), "std": float(a.std())})
    golden = {"generator": "Go/numpy/testdata/make_golden.py", "numpy": np.__version__,
              "seeds": seeds, "sequences": sequences, "stats": stats}
    out = Path(__file__).with_name("golden.json")
    out.write_text(json.dumps(golden, separators=(",", ":")), encoding="utf-8")
    print(f"{out}: {sum(len(s['ops']) for s in sequences)} ops, {len(stats)} arrays")


if __name__ == "__main__":
    main()
