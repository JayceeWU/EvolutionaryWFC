import numpy as np
import pytest

from Python.EA.placement_increment import map_identity, mean_wall_distance, summarize_block


def test_map_identity_ignores_square_symmetries_but_not_entity_permutations():
    level = np.zeros((16, 16), dtype=np.uint8)
    level[1, 2:6] = (2, 3, 4, 1)
    identity = map_identity(level)
    assert map_identity(np.fliplr(np.rot90(level))) == identity

    level[1, 2], level[1, 3] = level[1, 3], level[1, 2]
    tiles, walls = map_identity(level)
    assert tiles != identity[0]
    assert walls == identity[1]


def test_throughput_deduplicates_and_includes_failed_attempts_and_setup():
    terrain = np.ones((16, 16), dtype=np.uint8)
    level = terrain.copy()
    level[2, 1:4] = (2, 3, 4)
    valid = {"seed": 100, "status": "success", "process": "ok", "solvable": True, "cost": 3,
             "score": .9, "raw": terrain.tolist(), "placed": level.tolist(), "elapsed_ns": 250_000_000}
    duplicate = {**valid, "seed": 101, "placed": np.rot90(level).tolist()}
    failure = {"seed": 102, "status": "contradiction", "process": "failed", "solvable": False,
               "cost": 0, "score": 0, "raw": None, "placed": None, "elapsed_ns": 500_000_000}
    summary, audit = summarize_block(("ea", 19), [valid, duplicate, failure], {"setup_seconds": 1})
    assert summary["qualified"] == 2
    assert summary["distinct_qualified"] == summary["distinct_walls"] == 1
    assert summary["unique_per_second"] == .5
    assert summary["hot_unique_per_second"] == 1
    assert summary["mean_wall_distance"] == 0
    assert audit[0]["map_sha256"] == audit[1]["map_sha256"]
    assert audit[2]["map_sha256"] is None
    assert mean_wall_distance([b"\0\0", b"\1\0"]) == pytest.approx(.5)
