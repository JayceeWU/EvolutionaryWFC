import json
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from Python.WFC import Config
from Python.EA import MAZE, Domain, SearchConfig, run
from Python.evaluation import evaluate_maze
from Python.EA.common import ROOT


def noisy_domain():
    """Fitness depends on the seed, and seeds divisible by 5 fail, so repeats change the outcome."""
    calls = []

    def evaluate(genotype, seed, config):
        calls.append((genotype.copy(), seed))
        failed = seed % 5 == 0
        return SimpleNamespace(status="contradiction" if failed else "success",
                               fitness=0.0 if failed else float(genotype.mean()) * (seed % 7) / 6,
                               wfc=SimpleNamespace(grid=None), metadata=lambda: {"seed": seed})
    return Domain("noisy", (0, 1), evaluate), calls


def without_timing(value):
    if isinstance(value, dict):
        return {k: without_timing(v) for k, v in value.items() if k != "elapsed_seconds"}
    return [without_timing(v) for v in value] if isinstance(value, list) else value


@pytest.mark.parametrize("method", ["ea", "random"])
def test_one_repeat_reproduces_the_original_protocol(method):
    config = SearchConfig(population=4, generations=3)
    default, explicit = (run(method, MAZE, seed=3, config=c)
                         for c in (config, SearchConfig(population=4, generations=3, repeats=1)))
    assert without_timing(default.metadata()) == without_timing(explicit.metadata())
    assert "repeats" not in default.metadata()["config"]
    assert default.evaluations == 12


@pytest.mark.parametrize("method", ["ea", "random"])
def test_repeats_average_independent_evaluations(method):
    domain, calls = noisy_domain()
    config = SearchConfig(population=6, generations=4, repeats=3)
    result = run(method, domain, seed=11, config=config)
    assert len(calls) == result.evaluations == 6 * 4 * 3
    assert result.metadata()["config"]["repeats"] == 3
    for gen in range(4):
        block = calls[gen * 18:(gen + 1) * 18]
        assert len({s for _, s in block}) == 18  # every evaluation gets its own seed
        for k in range(6):  # each individual's three evaluations are consecutive
            assert all(np.array_equal(block[3 * k][0], g) for g, _ in block[3 * k:3 * k + 3])
        failures = sum(s % 5 == 0 for _, s in block)
        assert result.history[gen]["success_rate"] == pytest.approx((18 - failures) / 18)
    best = result.metadata()["best"]["evaluation"]
    assert best["repeats"] == 3 and len(best["fitnesses"]) == len(best["evaluations"]) == 3
    assert result.best.fitness == pytest.approx(np.mean(best["fitnesses"]))
    assert result.best.fitness == max(h["best"] for h in result.history)


def test_repeated_maze_elite_matches_its_seeds():
    result = run("ea", MAZE, seed=0, config=SearchConfig(population=4, generations=2, repeats=2))
    best = result.best
    seeds = [e["wfc"]["seed"] for e in result.metadata()["best"]["evaluation"]["evaluations"]]
    again = [evaluate_maze(best.genotype, seed=s, config=Config()).fitness for s in seeds]
    assert best.fitness == float(np.mean(again))
    assert best.evaluation.wfc.grid is not None and best.evaluation.status in ("success", "partial_failure")


def test_cli_repeats(tmp_path):
    out, records = tmp_path / "search", tmp_path / "records"
    done = subprocess.run([sys.executable, "-m", "Python.EA", "--seed-range", "0", "2", "--population", "4",
                           "--generations", "2", "--repeats", "3", "--output", str(out), "--record-dir", str(records)],
                          cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    summary = json.loads((out / "summary.json").read_text())
    assert summary["config"]["repeats"] == 3
    assert json.loads((out / "ea" / "seed_0" / "run.json").read_text())["evaluations"] == 24
    assert (out / "ea" / "seed_0" / "best_output.png").exists()
