from unittest.mock import patch

import numpy as np
import pytest
from pcg_benchmark.probs.zelda.problem import ZeldaProblem

from Python.WFC import Config, Result
from Python.evaluation import evaluate_zelda, score_zelda
from Python.evaluation.zelda import (BAT, DOOR, EMPTY, KEY, PLAYER, SCORPION, SPIDER, WALL,
                                     benchmark_level, zelda_info)

SAMPLE = [[0, 0, 0, 0], [0, 1, 2, 0], [0, 3, 1, 4], [0, 1, 5, 1]]


def corridor(enemies=(), door_blocked=False):
    """Walls except row 0: player at x=0, key at x=5, door at x=10, so both paths have length 5."""
    level = np.full((16, 16), WALL)
    level[0, :] = EMPTY
    level[0, 0], level[0, 5], level[0, 10] = PLAYER, KEY, DOOR
    for x, tile in enemies:
        level[0, x] = tile
    if door_blocked:
        level[0, 9] = WALL
    return level


def test_playable_level_by_hand():
    score = score_zelda(corridor(enemies=[(12, BAT)]))
    assert (score.players, score.keys, score.doors, score.enemies) == (1, 1, 1, 1)
    assert (score.player_key, score.key_door) == (5, 5)
    assert score.entity == 1
    assert score.play == pytest.approx((1 + 10 / 128) / 2)
    assert score.fitness == pytest.approx(0.7 + 0.3 * (1 + 10 / 128) / 2)


def test_enemy_types_merge_and_enemy_range():
    mixed = score_zelda(corridor(enemies=[(12, BAT), (13, SCORPION), (14, SPIDER)]))
    assert mixed.enemies == 3 and mixed.entity == 1
    none = score_zelda(corridor())
    assert none.enemies == 0 and none.entity == 0.75
    assert score_zelda(corridor(), enemy_range=(0, 25)).entity == 1
    assert score_zelda(corridor(enemies=[(12, BAT)]), enemy_range=(15, 25)).entity == pytest.approx((3 + 1 / 15) / 4)


def test_unreachable_door_and_extra_entities():
    blocked = score_zelda(corridor(enemies=[(12, BAT)], door_blocked=True))
    assert blocked.key_door == -1 and blocked.play == 0.25  # half reachable, no length bonus
    two_players = corridor(enemies=[(12, BAT)])
    two_players[0, 2] = PLAYER
    score = score_zelda(two_players)
    assert score.players == 2 and score.play == 0
    assert score.entity == pytest.approx((254 / 255 + 3) / 4)
    assert score.fitness == pytest.approx(0.7 * score.entity)


def test_metrics_match_benchmark():
    problem = ZeldaProblem(width=16, height=16, enemies=20)
    rng = np.random.default_rng(0)
    for _ in range(20):
        level = rng.choice(8, size=(16, 16), p=[.3, .4, .05, .05, .05, .05, .05, .05])
        native = problem.info(benchmark_level(level))
        assert zelda_info(level) == {k: native[k] for k in zelda_info(level)}


def test_single_generation_and_repeatability():
    from Python.evaluation.zelda import generate
    with patch("Python.evaluation.zelda.generate", wraps=generate) as call:
        first = evaluate_zelda(SAMPLE, seed=3)
        call.assert_called_once()
        assert call.call_args.kwargs == {"output_shape": (16, 16), "seed": 3, "config": Config()}
    second = evaluate_zelda(SAMPLE, seed=3)
    assert first.status == "success" and first.fitness == second.fitness == first.score.fitness
    np.testing.assert_array_equal(first.wfc.grid, second.wfc.grid)
    assert first.metadata()["scoring"] == {"name": "0.7 * Rentity + 0.3 * Rplay", "enemy_range": [1, 25],
                                           "path_target": 128, "failure_fitness": 0.0}


@pytest.mark.parametrize("status", ["contradiction", "step_limit"])
def test_failures_score_zero(status):
    result = Result(status, None, 5, Config(), 2, 0, 0.01)
    with patch("Python.evaluation.zelda.generate", return_value=result) as generate:
        evaluated = evaluate_zelda(SAMPLE, seed=5)
    assert generate.call_count == 1
    assert evaluated.status == status and evaluated.fitness == 0 and evaluated.score is None
    assert evaluated.metadata()["score"] is None
