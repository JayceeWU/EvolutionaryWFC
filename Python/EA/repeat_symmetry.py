"""E23: re-evaluate the original elites of the symmetry-8 repeated searches on both generation-seed panels."""
import argparse
import shlex
import sys
from pathlib import Path

from .final_quality import final_quality
from .common import RUNS


REPEATS = (1, 2, 5, 10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--domain", choices=("maze", "zelda"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--go-scorer", type=Path)
    parser.add_argument("--record-dir", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    sources = {f"k{k}": RUNS / f"go_e23_{args.domain}_symmetry8_repeats{k}" for k in REPEATS}
    for start in (0, 30):
        name = f"e23_{args.domain}_seeds_{start}_{start + 29}"
        final_quality(sources, range(start, start + 30), args.output / name,
                      record_dir=args.record_dir, workers=args.workers, go_executable=args.go_scorer,
                      baseline="k1", name=name,
                      command=shlex.join(["python", "-m", "Python.EA.repeat_symmetry", *sys.argv[1:]]),
                      note="Symmetry 8, 1,000 generation calls per run")
    print(f"{args.domain}: 240 search runs re-evaluated on both E23 panels.")


if __name__ == "__main__":
    main()
