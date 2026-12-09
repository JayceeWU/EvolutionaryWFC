import json
import subprocess
import sys
from dataclasses import replace

import numpy as np
import pytest

from Python.EA import SearchConfig, direct_maze_domain, direct_zelda_domain, run
from Python.EA.search import mutate
from Python.WFC import Config
from Python.evaluation import score_maze, score_zelda
from Python.EA.compare_runs import compare_runs
from Python.EA.common import ROOT


@pytest.mark.parametrize("factory,shape,tiles", [(direct_maze_domain, (8,8), 2), (direct_zelda_domain, (16,16), 8)])
def test_direct_scores_without_wfc(monkeypatch, factory, shape, tiles):
    def forbidden(*a, **k):
        raise AssertionError("direct search called WFC")
    monkeypatch.setattr("Python.evaluation.maze.generate", forbidden)
    monkeypatch.setattr("Python.evaluation.zelda.generate", forbidden)
    d = factory()
    grid = np.random.default_rng(3).integers(tiles, size=shape)
    expected = score_maze(grid) if tiles == 2 else score_zelda(grid)
    for seed in (0, 1, 2**60 + 1):
        e = d.evaluate(grid, seed, Config(max_steps=0))
        assert e.score == expected and e.fitness == expected.fitness
        assert e.status == "success" and "wfc" not in e.metadata()
        assert e.metadata()["representation"] == "direct"
    grid[:] = 99
    assert (e.grid < tiles).all()


@pytest.mark.parametrize("factory", [direct_maze_domain, direct_zelda_domain])
def test_direct_budget_repeatability_and_initial_population(factory):
    d = factory()
    calls = []
    def evaluate(g, s, c):
        calls.append((g.copy(), s))
        return d.evaluate(g, s, c)
    counted = replace(d, evaluate=evaluate)
    cfg = SearchConfig(population=4, generations=4)
    first = run("ea", counted, seed=5, config=cfg)
    assert first.evaluations == len(calls) == 16
    initial = calls[:4]
    calls.clear()
    second = run("ea", counted, seed=5, config=cfg)
    assert first.history == second.history
    np.testing.assert_array_equal(first.best.genotype, second.best.genotype)
    calls.clear()
    random = run("random", counted, seed=5, config=cfg)
    assert random.evaluations == len(calls) == 16
    for (g, seed), (g2, seed2) in zip(initial, calls[:4]):
        np.testing.assert_array_equal(g, g2)
        assert seed == seed2
    assert all(h["success_rate"] == 1 for h in first.history)
    assert first.best.genotype.shape == d.shape
    np.testing.assert_array_equal(first.best.genotype, first.best.evaluation.grid)


def test_direct_mutations_span_full_map_and_preserve_parent():
    d = direct_zelda_domain()
    parent = np.zeros(d.shape, dtype=int)
    positions = set()
    for seed in range(40):
        child = mutate(parent, 5, 1, d, np.random.default_rng(seed))
        assert np.count_nonzero(child) <= 5
        positions.update(np.flatnonzero(child))
    assert max(positions) > 200 and not parent.any()


def test_direct_cli_and_comparator(tmp_path):
    out = tmp_path / "direct"
    cmd = [sys.executable,"-m","Python.EA","--representation","direct","--domain","maze",
           "--seed-range","0","2","--population","4","--generations","2","--output",str(out),
           "--record-dir",str(tmp_path / "records")]
    done = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    summary = json.loads((out / "summary.json").read_text())
    assert summary["domain"] == "direct-maze-path32"
    for method in ("ea","random"):
        g = np.load(out / method / "seed_0/best_genotype.npy")
        np.testing.assert_array_equal(g, np.load(out / method / "seed_0/best_output.npy"))
        assert g.shape == (8,8)
    assert compare_runs(out,out)[0]["passed"]
