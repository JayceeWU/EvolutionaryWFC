"""Compare complete Python and Go search directories, excluding timings, and plot their summaries.

Run records, maps and integers must match exactly; floating summary statistics may differ by 1e-12.

Usage: python -m Python.EA.compare_runs --python runs/e04_zelda --go runs/go_e04_zelda --output runs/e04_parity
"""
import argparse
import json
import math
from pathlib import Path

import numpy as np

from .plot import plot_curves
from .common import read_json, write_json

TIMINGS = {"elapsed_seconds", "mean_elapsed_seconds"}
SUMMARY_ATOL = 1e-12


class Comparison:
    def __init__(self):
        self.differences = []
        self.max_summary_abs_difference = 0.0

    def difference(self, path, expected, actual, reason="value mismatch"):
        self.differences.append({"path": path, "python": expected, "go": actual, "reason": reason})

    def compare(self, expected, actual, path, *, summary=False):
        if isinstance(expected, dict) and isinstance(actual, dict):
            for key in sorted((expected.keys() | actual.keys()) - TIMINGS):
                field = f"{path}.{key}"
                if key not in expected or key not in actual:
                    self.difference(field, expected.get(key), actual.get(key), "missing field")
                else:
                    self.compare(expected[key], actual[key], field, summary=summary)
        elif isinstance(expected, list) and isinstance(actual, list):
            if len(expected) != len(actual):
                self.difference(path + ".length", len(expected), len(actual))
            for i, (left, right) in enumerate(zip(expected, actual)):
                self.compare(left, right, f"{path}[{i}]", summary=summary)
        elif type(expected) is bool or type(actual) is bool:
            if type(expected) is not type(actual) or expected != actual:
                self.difference(path, expected, actual)
        elif isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
            # Run records and integers (counts, 64-bit seeds) are exact; only floating summary statistics,
            # which the two languages may sum in a different order, get a tolerance.
            if not summary or isinstance(expected, int):
                if expected != actual:
                    self.difference(path, expected, actual)
                return
            delta = abs(expected - actual)
            self.max_summary_abs_difference = max(self.max_summary_abs_difference, delta)
            if not math.isfinite(delta) or delta > SUMMARY_ATOL:
                self.difference(path, expected, actual)
        elif type(expected) is not type(actual) or expected != actual:
            self.difference(path, expected, actual)


def best_grid(folder):
    """Python saves the best map as .npy, Go as .json; failed generations save none."""
    if (folder / "best_output.npy").exists():
        return np.load(folder / "best_output.npy").tolist()
    if (folder / "best_output.json").exists():
        return read_json(folder / "best_output.json")
    return None


def compare_runs(python_dir, go_dir):
    """Return a JSON-ready report and both summaries."""
    check = Comparison()
    expected, actual = (read_json(folder / "summary.json") for folder in (python_dir, go_dir))
    for key in ("domain", "seeds", "config"):
        check.compare(expected[key], actual[key], f"summary.{key}")
    check.compare(expected["methods"], actual["methods"], "summary.methods", summary=True)
    compared = 0
    for method in sorted(expected["methods"]):
        for seed in expected["seeds"]:
            relative = Path(method) / f"seed_{seed}"
            runs = [read_json(folder / relative / "run.json") for folder in (python_dir, go_dir)]
            grids = [best_grid(folder / relative) for folder in (python_dir, go_dir)]
            check.compare(runs[0], runs[1], f"{method}.seed_{seed}")
            check.compare(grids[0], grids[1], f"{method}.seed_{seed}.best_output")
            compared += 1
    report = {"passed": not check.differences, "runs_compared": compared,
              "domain": expected["domain"], "seeds": expected["seeds"], "config": expected["config"],
              "sources": {"python": str(python_dir), "go": str(go_dir)},
              "policy": {"run_comparison": "exact", "summary_absolute_tolerance": SUMMARY_ATOL,
                         "ignored_fields": sorted(TIMINGS)},
              "max_summary_abs_difference": check.max_summary_abs_difference,
              "differences": check.differences}
    return report, (expected, actual)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", type=Path, required=True, dest="python_dir")
    parser.add_argument("--go", type=Path, required=True, dest="go_dir")
    parser.add_argument("--output", type=Path, required=True, help="new directory for report.json and curves.png")
    args = parser.parse_args(argv)
    args.output.mkdir(parents=True)
    report, summaries = compare_runs(args.python_dir, args.go_dir)
    panels = [(f"{label}: mean, band 25-75%", {
        method: (data["curves"]["best_so_far_mean"], (data["curves"]["best_so_far_q25"], data["curves"]["best_so_far_q75"]))
        for method, data in summary["methods"].items()}) for label, summary in zip(("Python", "Go"), summaries)]
    plot_curves(args.output / "curves.png", panels, summaries[0]["config"]["generations"])
    write_json(args.output / "report.json", report)
    print(json.dumps({key: report[key] for key in ("passed", "runs_compared", "max_summary_abs_difference")}))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
