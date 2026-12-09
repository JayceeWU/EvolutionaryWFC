import json
import subprocess
import sys
from unittest.mock import patch

import numpy as np
import pytest
from pcg_benchmark.probs.binary.problem import BinaryProblem

from Python.WFC import Config, Result
from Python.evaluation import evaluate_maze, score_maze
from Python.evaluation.__main__ import ROOT

SAMPLE = [[0, 0, 0, 0], [0, 1, 1, 0], [0, 1, 0, 0], [0, 1, 1, 1]]


@pytest.mark.parametrize("kind,regions,path", [("walls", 0, 0), ("open", 1, 14),
                                               ("corridor", 1, 7), ("disconnected", 2, 7)])
def test_known_metrics_and_native_score(kind, regions, path):
    level = np.zeros((8, 8), dtype=int)
    if kind == "open":
        level[:] = 1
    elif kind == "corridor":
        level[3] = 1
    elif kind == "disconnected":
        level[1] = level[6] = 1
    score = score_maze(level)
    assert (score.regions, score.path) == (regions, path)
    problem = BinaryProblem(width=8, height=8, path=16)
    assert score_maze(level, path_target=16).fitness == problem.quality(problem.info(level))
    if kind == "walls":
        assert score.fitness == 0
    if kind == "corridor":
        assert score.fitness == pytest.approx((1 + 7 / 32) / 2)
        assert score_maze(level, path_target=16).fitness == pytest.approx((1 + 7 / 16) / 2)


@pytest.mark.parametrize("size", [16, 32])
def test_scaled_maze_scoring_and_metadata(size):
    level = np.zeros((size, size), dtype=int)
    level[0] = 1
    score = score_maze(level, size=size)
    assert (score.regions, score.path) == (1, size - 1)
    assert score.fitness == (1 + (size - 1) / (size * size // 2 + 1e-8)) / 2
    assert score_maze(level, size=size, path_target=size - 1).fitness == 1
    result = evaluate_maze(np.ones((4, 4), dtype=int), size=size, seed=30)
    assert result.wfc.grid.shape == (size, size)
    assert result.metadata()["output_shape"] == [size, size]
    assert result.metadata()["scoring"]["path_target"] == size * size // 2
    assert result.regions == 1 and result.path == 2 * (size - 1)
    failed = evaluate_maze(SAMPLE, size=size, seed=30, config=Config(max_steps=0))
    assert failed.status == "step_limit"
    assert failed.metadata()["output_shape"] == [size, size]


def test_repeatability_and_single_generation():
    from Python.evaluation.maze import generate
    with patch("Python.evaluation.maze.generate", wraps=generate) as call:
        first = evaluate_maze(SAMPLE, seed=42)
        call.assert_called_once()
        np.testing.assert_array_equal(call.call_args.args[0], SAMPLE)
        assert call.call_args.kwargs == {"output_shape": (8, 8), "seed": 42, "config": Config()}
    second = evaluate_maze(SAMPLE, seed=42)
    assert first.status == second.status == "success"
    assert (first.fitness, first.regions, first.path) == (second.fitness, second.regions, second.path)
    np.testing.assert_array_equal(first.wfc.grid, second.wfc.grid)


@pytest.mark.parametrize("status", ["contradiction", "step_limit"])
def test_failures_are_not_scored_or_retried(status):
    result = Result(status, None, 5, Config(), 2, 0, 0.01)
    with patch("Python.evaluation.maze.generate", return_value=result) as generate, \
            patch("Python.evaluation.maze._score_maze") as score:
        evaluated = evaluate_maze(SAMPLE, seed=5)
    assert generate.call_count == 1
    score.assert_not_called()
    assert evaluated.wfc is result
    assert evaluated.status == status and evaluated.fitness == 0
    assert evaluated.regions is evaluated.path is None


def test_invalid_maps_are_not_scored_with_the_wrong_settings():
    with pytest.raises(ValueError, match="grid shape"):
        score_maze(np.zeros((4, 4), dtype=int))
    with pytest.raises(ValueError, match="tile IDs"):
        evaluate_maze(np.full((4, 4), 2), seed=0)
    with pytest.raises(ValueError, match="path_target"):
        score_maze(np.zeros((8, 8), dtype=int), path_target=0)


def run_cli(*args):
    return subprocess.run([sys.executable, "-m", "Python.evaluation", *map(str, args)],
                          cwd=ROOT, capture_output=True, text=True)


def test_cli_artifacts_and_summary(tmp_path):
    output = tmp_path / "batch"
    result = run_cli("--seed-range", 0, 3, "--output", output)
    assert result.returncode == 0, result.stderr
    summary = json.loads((output / "summary.json").read_text())
    records = [json.loads(p.read_text()) for p in sorted(output.glob("seed_*/result.json"))]
    assert summary["records"] == records
    assert summary["mean_fitness"] == pytest.approx(np.mean([r["fitness"] for r in records]))
    assert summary["success_rate"] == 1
    assert summary["mean_success_fitness"] == summary["mean_fitness"]
    assert summary["path_target"] == 32
    assert all(r["scoring"]["path_target"] == 32 for r in records)
    assert summary["environment"]["benchmark_source"]["vcs_info"]["commit_id"] == "657aec8b3ad06b033bde4d88f02c3145bb7848fe"
    for seed in range(3):
        assert (output / f"seed_{seed}/output.png").exists()
        score = score_maze(np.load(output / f"seed_{seed}/output.npy"))
        assert score.fitness == records[seed]["fitness"]
    original = (output / "summary.json").read_bytes()
    assert run_cli("--output", output).returncode != 0
    assert (output / "summary.json").read_bytes() == original


def test_cli_failure_and_npy_input(tmp_path):
    sample = tmp_path / "sample.npy"
    np.save(sample, SAMPLE)
    output = tmp_path / "failure"
    result = run_cli("--sample", sample, "--max-steps", 0, "--output", output)
    assert result.returncode == 0, result.stderr
    summary = json.loads((output / "summary.json").read_text())
    assert summary["outcomes"]["step_limit"] == 1
    assert summary["mean_fitness"] == 0 and summary["mean_success_fitness"] is None
    record = summary["records"][0]
    assert record["regions"] is record["path"] is None
    assert not list((output / "seed_0").glob("output.*"))
