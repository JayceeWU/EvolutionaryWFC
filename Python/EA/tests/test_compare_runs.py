"""Test parity acceptance and diagnostics using a real Python fixture."""
import copy
import json
from pathlib import Path

import numpy as np
import pytest

from Python.EA.compare_runs import Comparison, compare_runs, main

ROOT = Path(__file__).resolve().parents[3]


def write_json(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


@pytest.fixture
def paired_runs(tmp_path):
    fixture = json.loads((ROOT / "Go/ea/testdata/zelda_golden.json").read_text(encoding="utf-8"))["runs"][0]
    run = fixture["result"]
    curve = [h["best_so_far"] for h in run["history"]]
    method = {"runs": 1, "per_seed_final_best": {"0": run["best"]["fitness"]},
              "final_best": {"mean": run["best"]["fitness"], "std": 0.0},
              "mean_success_rate": 1.0, "mean_elapsed_seconds": 1.0,
              "curves": {"best_so_far_mean": curve, "best_so_far_q25": curve, "best_so_far_q75": curve}}
    summary = {"domain": run["domain"], "seeds": [0], "config": run["config"], "methods": {"ea": method}}
    py, go = tmp_path / "python", tmp_path / "go"
    for folder in (py, go):
        dest = folder / "ea/seed_0"
        dest.mkdir(parents=True)
        write_json(dest / "run.json", run)
        write_json(folder / "summary.json", summary)
    np.save(py / "ea/seed_0/best_output.npy", fixture["best_grid"])
    write_json(go / "ea/seed_0/best_output.json", fixture["best_grid"])
    return py, go, tmp_path / "report"


def test_parity_ignores_timings_and_allows_summary_rounding(paired_runs):
    py, go, output = paired_runs
    record = json.loads((go / "ea/seed_0/run.json").read_text())
    record["elapsed_seconds"] = 999
    record["best"]["evaluation"]["wfc"]["elapsed_seconds"] = 999
    write_json(go / "ea/seed_0/run.json", record)
    summary = json.loads((go / "summary.json").read_text())
    summary["methods"]["ea"]["final_best"]["mean"] += 5e-13
    summary["methods"]["ea"]["mean_elapsed_seconds"] = 999
    write_json(go / "summary.json", summary)
    assert main(["--python", str(py), "--go", str(go), "--output", str(output)]) == 0
    report = json.loads((output / "report.json").read_text())
    assert report["passed"] and report["runs_compared"] == 1
    assert 0 < report["max_summary_abs_difference"] <= 1e-12
    assert (output / "curves.png").exists()
    with pytest.raises(FileExistsError):
        main(["--python", str(py), "--go", str(go), "--output", str(output)])


def test_run_difference_is_exact_and_identifies_generation(paired_runs):
    py, go, output = paired_runs
    record = json.loads((go / "ea/seed_0/run.json").read_text())
    record["history"][2]["mean"] += 1e-15
    write_json(go / "ea/seed_0/run.json", record)
    assert main(["--python", str(py), "--go", str(go), "--output", str(output)]) == 1
    report = json.loads((output / "report.json").read_text())
    assert any(d["path"] == "ea.seed_0.history[2].mean" for d in report["differences"])


@pytest.mark.parametrize("kind", ["missing_map", "map", "summary", "seed"])
def test_differences_cannot_pass(paired_runs, kind):
    py, go, _ = paired_runs
    if kind == "missing_map":
        (go / "ea/seed_0/best_output.json").unlink()
    elif kind == "map":
        grid = json.loads((go / "ea/seed_0/best_output.json").read_text())
        grid[0][0] = 99
        write_json(go / "ea/seed_0/best_output.json", grid)
    elif kind == "summary":
        summary = json.loads((go / "summary.json").read_text())
        summary["methods"]["ea"]["final_best"]["mean"] += 2e-12
        write_json(go / "summary.json", summary)
    else:
        record = json.loads((go / "ea/seed_0/run.json").read_text())
        record["seed"] = 1
        write_json(go / "ea/seed_0/run.json", record)
    report, _ = compare_runs(py, go)
    assert not report["passed"] and report["differences"]


def test_failed_runs_need_no_map(paired_runs):
    py, go, _ = paired_runs
    for folder in (py, go):
        record = json.loads((folder / "ea/seed_0/run.json").read_text())
        record["best"]["evaluation"]["status"] = "step_limit"
        write_json(folder / "ea/seed_0/run.json", record)
    (py / "ea/seed_0/best_output.npy").unlink()
    (go / "ea/seed_0/best_output.json").unlink()
    report, _ = compare_runs(py, go)
    assert report["passed"]


def test_integer_mismatches():
    check = Comparison()
    original = {"seed": 2**60, "status": "success", "elapsed_seconds": 1}
    other = copy.deepcopy(original)
    other["seed"] += 1
    check.compare(original, other, "summary", summary=True)
    assert len(check.differences) == 1
    check.compare({"runs": 1}, {"runs": 1 + 1e-13}, "summary", summary=True)
    assert len(check.differences) == 2


@pytest.mark.parametrize("seed", [2**53 - 1, 2**53, 2**53 + 1, 2**60, 2**60 + 1, 2**64 - 1])
@pytest.mark.parametrize("summary", [False, True])
def test_large_integer_seeds_remain_exact(seed, summary):
    check = Comparison()
    check.compare(seed, seed + 1, "seed", summary=summary)
    assert len(check.differences) == 1
    for left, right in [(seed, float(seed)), (float(seed), seed)]:
        exact = Comparison()
        exact.compare(left, right, "seed")
        assert bool(exact.differences) == (left != right)
    mixed = Comparison()
    mixed.compare(seed, float(seed), "seed", summary=True)
    assert bool(mixed.differences) == (seed != float(seed))
    same = Comparison()
    same.compare(7, 7.0, "integer", summary=summary)
    same.compare(7.0, 7, "integer", summary=summary)
    assert not same.differences
