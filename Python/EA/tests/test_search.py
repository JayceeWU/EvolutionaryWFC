import json
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from Python.WFC import Config
from Python.EA import MAZE, ZELDA, Domain, SearchConfig, maze_domain, run, run_ea, run_random, zelda_domain
from Python.EA.baselines import BaselineConfig, run_baseline
from Python.evaluation import evaluate_maze, evaluate_zelda
from Python.evaluation.zelda import BENCHMARK_TILES
from Python.EA.search import adapt_p, mutation_count
from Python.EA.common import ROOT

SMALL = SearchConfig(population=6, generations=8)


def counting_domain():
    """Deterministic fitness = fraction of 1 tiles; records every evaluated genotype by call."""
    calls = []

    def evaluate(genotype, seed, config):
        calls.append((genotype.copy(), seed))
        return SimpleNamespace(status="success", fitness=float(genotype.mean()),
                               wfc=SimpleNamespace(grid=None), metadata=lambda: {"seed": seed})
    return Domain("ones", (0, 1), evaluate), calls


def test_search_rejects_invalid_protocol_before_evaluating():
    domain, calls = counting_domain()
    with pytest.raises(ValueError, match="method"):
        run("typo", domain, seed=0, config=SMALL)
    with pytest.raises(ValueError, match="generations"):
        SearchConfig(generations=0)
    with pytest.raises(ValueError, match="genotype cells"):
        run_ea(domain, seed=0, config=SearchConfig(max_mutations=17))
    with pytest.raises(ValueError, match="newly evaluated children"):
        run_baseline("ga", domain, seed=0, config=BaselineConfig(population=10, budget=20, elitism=.95))
    assert not calls


def test_mutation_count_and_p_adaptation():
    config = SearchConfig()
    assert mutation_count(0.0, config) == 5
    assert mutation_count(0.25, config) == mutation_count(1.0, config) == 1
    assert mutation_count(0.125, config) == 3
    assert adapt_p(0.5, True, config) == pytest.approx(0.45)
    assert adapt_p(0.5, False, config) == pytest.approx(0.5 / 0.9)
    assert adapt_p(0.1, True, config) == 0.1 and adapt_p(1.0, False, config) == 1.0


def test_optional_mutation_count_rules_and_metadata():
    canonical = SearchConfig()
    assert "mutation_count_rule" not in canonical.metadata()
    assert "p_adaptation_rule" not in canonical.metadata()
    direct = SearchConfig(mutation_count_rule="direct-std", p_adaptation_rule="reverse-best-so-far")
    assert direct.metadata()["mutation_count_rule"] == "direct-std"
    assert direct.metadata()["p_adaptation_rule"] == "reverse-best-so-far"
    assert [mutation_count(sd, direct) for sd in (0, .03125, .125, .25, 1)] == [1, 1, 3, 5, 5]
    fixed = SearchConfig(min_mutations=3, max_mutations=3, std_reference=.1)
    assert [mutation_count(sd, fixed) for sd in (0, .05, .1, 1)] == [3, 3, 3, 3]


@pytest.mark.parametrize(("rule", "p_exponents"), [
    ("best-so-far", [0, -1, -2, -3, -2]),
    ("generation-best", [0, -1, 0, -1, 0]),
    ("reverse-best-so-far", [0, 1, 2, 3, 2]),
])
def test_p_adaptation_uses_selected_improvement_signal(rule, p_exponents):
    # Generation 3 is better than generation 2 but below the best seen in generation 1.
    levels = iter(np.repeat([.6, .4, .5, .5, .7], 4))

    def evaluate(genotype, seed, config):
        return SimpleNamespace(status="success", fitness=next(levels))

    config = SearchConfig(population=4, generations=5, p_adaptation_rule=rule)
    result = run_ea(Domain("controlled", (0, 1), evaluate), seed=0, config=config)
    assert [h["mutation_p"] for h in result.history] == pytest.approx(
        [config.initial_p * config.p_decay ** x for x in p_exponents])
    assert [h["best_so_far"] for h in result.history] == [.6, .6, .6, .6, .7]


def test_fixed_probability_and_random_search_policy_invariance():
    config = SearchConfig(population=6, generations=8, mutation_count_rule="direct-std",
                          p_adaptation_rule="generation-best", p_decay=.97, p_min=.5, p_max=.5)
    domain, _ = counting_domain()
    assert all(h["mutation_p"] == .5 for h in run_ea(domain, seed=3, config=config).history)
    baseline = run_random(domain, seed=3, config=SMALL)
    changed = run_random(domain, seed=3, config=config)
    assert changed.history == baseline.history
    np.testing.assert_array_equal(changed.best.genotype, baseline.best.genotype)


@pytest.mark.parametrize("method", ["ea", "random"])
def test_budget_and_repeatability(method):
    domain, calls = counting_domain()
    first = run(method, domain, seed=7, config=SMALL)
    assert len(calls) == first.evaluations == 6 * 8
    assert len(first.history) == 8
    assert all(np.isin(g, (0, 1)).all() and g.shape == (4, 4) for g, _ in calls)
    second = run(method, domain, seed=7, config=SMALL)
    assert first.history == second.history
    np.testing.assert_array_equal(first.best.genotype, second.best.genotype)
    assert first.history != run(method, domain, seed=8, config=SMALL).history


def test_methods_share_initial_population_and_seeds():
    domain, calls = counting_domain()
    run_ea(domain, seed=3, config=SMALL)
    ea = calls[:6]
    calls.clear()
    run_random(domain, seed=3, config=SMALL)
    for (a, sa), (b, sb) in zip(ea, calls[:6]):
        np.testing.assert_array_equal(a, b)
        assert sa == sb


def test_ea_structure_and_elitism():
    domain, calls = counting_domain()
    result = run_ea(domain, seed=1, config=SMALL)
    gens = [calls[g * 6:(g + 1) * 6] for g in range(8)]
    for prev, nxt in zip(gens, gens[1:]):
        elite = max(prev, key=lambda c: c[0].mean())[0]
        assert any(np.array_equal(elite, g) for g, _ in nxt)
        # Even slots are unmutated copies of tournament winners from the previous generation.
        assert all(any(np.array_equal(nxt[k][0], g) for g, _ in prev) for k in range(0, 6, 2))
    best_so_far = [h["best_so_far"] for h in result.history]
    assert best_so_far == sorted(best_so_far)
    assert result.best.fitness == max(h["best"] for h in result.history)
    assert all(1 <= h["mutations"] <= 5 and 0.1 <= h["mutation_p"] <= 1 for h in result.history)


def test_ea_beats_random_on_easy_objective():
    domain, _ = counting_domain()
    config = SearchConfig(generations=60)
    ea = [run_ea(domain, seed=s, config=config).history[-1]["mean"] for s in range(3)]
    rnd = [run_random(domain, seed=s, config=config).history[-1]["mean"] for s in range(3)]
    assert min(ea) > max(rnd)


def test_real_maze_run_and_failures_count_as_zero():
    result = run_ea(MAZE, seed=0, config=SearchConfig(population=4, generations=3))
    assert result.evaluations == 12 and result.best.evaluation.status == "success"
    json.dumps(result.metadata(), allow_nan=False)
    failing = run_random(MAZE, seed=0, config=SearchConfig(population=4, generations=2,
                                                          wfc=Config(max_steps=0)))
    assert all(h["success_rate"] == 0 and h["best"] == 0 for h in failing.history)
    assert failing.best.evaluation.status == "step_limit" and failing.best.evaluation.wfc.grid is None


def test_maze_domain_uses_shared_evaluation():
    sample = np.array([[0, 0, 0, 0], [0, 1, 1, 0], [0, 1, 0, 0], [0, 1, 1, 1]])
    for target in (16, 32):
        domain = maze_domain(target)
        for seed in range(5):
            ours, shared = domain.evaluate(sample, seed, Config()), evaluate_maze(sample, seed=seed, path_target=target)
            assert (ours.status, ours.fitness, ours.regions, ours.path) ==                 (shared.status, shared.fitness, shared.regions, shared.path)
            assert ours.metadata()["scoring"]["path_target"] == target
            np.testing.assert_array_equal(ours.wfc.grid, shared.wfc.grid)
    assert maze_domain(32).name == maze_domain().name == MAZE.name == "maze-path32"


def test_zelda_domain_uses_shared_evaluation():
    sample = np.array([[0, 0, 0, 0], [0, 1, 2, 0], [0, 3, 1, 4], [0, 1, 7, 6]])
    domain = zelda_domain()
    assert domain.tiles == tuple(range(8)) and domain.name == ZELDA.name == "zelda-8tiles-enemies1to25-path128"
    for seed in range(3):
        ours, shared = domain.evaluate(sample, seed, Config()), evaluate_zelda(sample, seed=seed)
        assert (ours.status, ours.fitness, ours.score) == (shared.status, shared.fitness, shared.score)
    assert domain.render(ours.wfc.grid).size == (18 * 16, 18 * 16)
    six = zelda_domain(BENCHMARK_TILES, (15, 25), 32)
    assert six.tiles == tuple(range(6)) and six.name == "zelda-6tiles-enemies15to25-path32"


def test_real_zelda_run_uses_whole_tileset():
    result = run_random(ZELDA, seed=0, config=SearchConfig(population=10, generations=2))
    assert result.evaluations == 20 and result.best.evaluation.status == "success"
    assert np.isin(result.best.genotype, range(8)).all()
    json.dumps(result.metadata(), allow_nan=False)


def test_cli_outputs_records_and_refuses_overwrite(tmp_path):
    out, records = tmp_path / "search", tmp_path / "records"
    command = [sys.executable, "-m", "Python.EA", "--seed-range", "0", "2", "--population", "4",
               "--generations", "3", "--path-target", "32", "--note", "smoke", "--output", str(out),
               "--record-dir", str(records)]
    done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    summary = json.loads((out / "summary.json").read_text())
    assert summary["seeds"] == [0, 1] and set(summary["methods"]) == {"ea", "random"}
    assert summary["domain"] == "maze-path32" and summary["note"] == "smoke"
    assert len(summary["methods"]["ea"]["curves"]["best_so_far_mean"]) == 3
    assert json.loads((records / "search" / "summary.json").read_text()) == summary
    assert (out / "curves.png").exists() and (records / "search" / "curves.png").exists()
    for method in ("ea", "random"):
        for seed in (0, 1):
            dest = out / method / f"seed_{seed}"
            assert json.loads((dest / "run.json").read_text())["evaluations"] == 12
            assert np.load(dest / "best_genotype.npy").shape == (4, 4)
            assert (dest / "best_output.png").exists()
    again = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    assert again.returncode != 0 and "FileExistsError" in again.stderr


def test_cli_zelda_domain(tmp_path):
    out = tmp_path / "zelda"
    command = [sys.executable, "-m", "Python.EA", "--domain", "zelda", "--method", "ea", "--population", "4",
               "--generations", "2", "--enemy-range", "15", "25", "--output", str(out),
               "--record-dir", str(tmp_path / "records")]
    done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    summary = json.loads((out / "summary.json").read_text())
    assert summary["domain"] == "zelda-8tiles-enemies15to25-path128" and set(summary["methods"]) == {"ea"}
    assert (out / "ea" / "seed_0" / "best_output.png").exists()
    bad = subprocess.run(command[:-4] + ["--tiles", "7", "--output", str(tmp_path / "bad")],
                         cwd=ROOT, capture_output=True, text=True)
    assert bad.returncode != 0


def test_cli_rectangular_genotype(tmp_path):
    out = tmp_path / "search"
    command = [sys.executable, "-m", "Python.EA", "--method", "ea", "--population", "4", "--generations", "2",
               "--genotype-size", "3x5", "--pattern-size", "3", "--min-mutations", "2", "--max-mutations", "11",
               "--output", str(out), "--record-dir", str(tmp_path / "records")]
    done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    summary = json.loads((out / "summary.json").read_text())
    run = json.loads((out / "ea" / "seed_0" / "run.json").read_text())
    assert summary["genotype_shape"] == [3, 5]
    assert np.shape(run["best"]["genotype"]) == (3, 5) and run["evaluations"] == 8
    assert run["config"]["wfc"]["pattern_size"] == 3 and run["config"]["max_mutations"] == 11
