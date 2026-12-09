from dataclasses import replace

import numpy as np
import pytest

from Python.EA.implementation_sweep import ARMS, config
from Python.EA.search import SearchConfig, run, tournament

SMALL = SearchConfig(generations=12)


def test_defaults_leave_records_unchanged():
    data = SearchConfig().metadata()
    assert not {"cache_unchanged", "tournament_replacement", "random_keep_best"} & set(data)
    assert config("A").metadata()["cache_unchanged"] is True
    assert config("D2").metadata()["random_keep_best"] == "reevaluate"
    assert all(ARMS[arm][0] in ("ea", "random") for arm in ARMS)


def test_cache_reuses_parent_evaluations_and_counts_real_generations():
    plain = run("ea", seed=3, config=SMALL)
    cached = run("ea", seed=3, config=replace(SMALL, cache_unchanged=True))
    assert plain.evaluations == 120
    assert 10 + 11 * 1 <= cached.evaluations < 120  # at least one new mutant per generation after the first
    first = plain.history[0]
    assert cached.history[0] == first  # the first generation is evaluated identically


def test_tournament_with_replacement_draws_scalar_integers():
    fitness = np.array([0.1, 0.9, 0.5, 0.3])
    a, b = np.random.default_rng(7), np.random.default_rng(7)
    winner = tournament(fitness, 3, a, replacement=True)
    entrants = [b.integers(4) for _ in range(3)]
    assert winner == entrants[int(np.argmax(fitness[entrants]))]


@pytest.mark.parametrize("mode", ["cached", "reevaluate"])
def test_random_search_keeps_its_best_input(mode):
    result = run("random", seed=5, config=replace(SMALL, random_keep_best=mode))
    scores = [h["best_so_far"] for h in result.history]
    assert scores == sorted(scores)
    assert result.evaluations == (120 - 11 if mode == "cached" else 120)
