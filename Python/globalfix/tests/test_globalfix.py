import numpy as np
import pytest
from pcg_benchmark.probs.utils import get_number_regions

from Python.WFC import Config, generate
from Python.globalfix import PLACEMENT_TILES, check, pattern_set, place, repair, repair_maze, violations
from Python.globalfix.zelda import DOOR, EMPTY, KEY, PLAYER, WALL


def level(rows):
    """16x16 Zelda level from short rows padded with walls: '#' wall, '.' empty, P K D, 'e' enemy."""
    code = {"#": WALL, ".": EMPTY, "P": PLAYER, "K": KEY, "D": DOOR, "e": 5}
    grid = np.zeros((16, 16), int)
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            grid[y, x] = code[ch]
    return grid


def test_check_follows_the_benchmark_semantics():
    assert check(level(["P.K.D"]))["solvable"]
    assert check(level(["PeK.D"]))["solvable"]            # enemies are passable
    assert not check(level(["P.D.K"]))["solvable"]        # the door blocks the way to the key
    assert check(level(["K.P.D"]))["solvable"]            # key -> door may pass the player
    assert not check(level(["P#K.D"]))["solvable"]        # wall
    assert not check(level(["P.K.D.P"]))["solvable"]      # two players


def test_place_on_a_corridor():
    result = place(level(["........"]))
    assert result.status == "ok" and result.cost == 3
    # Player and door at the ends of the longest path; the key in between.
    assert result.positions[0] in (0, 7) and result.positions[2] in (0, 7)
    assert check(result.level)["solvable"]
    assert (result.level != level(["........"])).sum() == 3


def test_place_needs_room_and_an_entity_free_level():
    assert place(level([".."])).status == "no_room"
    with pytest.raises(ValueError, match="without players"):
        place(level(["P..."]))


def test_repair_costs():
    assert repair(level(["P.K.D"])).cost == 0
    assert repair(level(["P#K.D"])).cost == 1               # open one wall
    fixed = repair(level(["P.K.D.P"]))                      # drop one player
    assert fixed.cost == 1 and fixed.removed == 1 and check(fixed.level)["solvable"]
    missing = repair(level(["P....D"]))                     # add a key between them
    assert missing.cost == 1 and missing.placed == 1 and check(missing.level)["solvable"]
    # The door sits in a one-cell corridor between player and key: keep it but open a detour of two walls.
    corridor = level(["####", "P.D.K", "####"])
    corridor[0, :] = WALL
    detour = repair(corridor)
    assert check(detour.level)["solvable"] and detour.cost == (detour.level != corridor).sum()


def test_repair_reuses_removed_cells_and_respects_the_cap():
    # Two players, no door: turning the extra player into the door changes one cell, not two.
    grid = level(["P.K.P"])
    result = repair(grid)
    assert result.cost == 1 and result.base == 2 and check(result.level)["solvable"]
    many = level(["PPPPPPPPP.K.D"])
    assert repair(many, cap=4).status == "over_budget" and repair(many, cap=4).cost is None
    assert repair(many, cap=8).cost == 8


def test_repair_and_place_on_generated_levels():
    rng = np.random.default_rng(3)
    for symmetry in (1, 8):
        for _ in range(6):
            raw = generate(rng.choice([0, 0, 1, 1, 1, 1, 2, 3, 4, 5], size=(4, 4)), output_shape=(16, 16),
                           seed=int(rng.integers(2**31)), config=Config(symmetry=symmetry))
            if raw.status != "success":
                continue
            fixed = repair(raw.grid, cap=40)
            if fixed.cost is not None:
                assert check(fixed.level)["solvable"] and fixed.cost == (fixed.level != raw.grid).sum()
                slow = repair(raw.grid, cap=40, prune=False)
                assert (slow.cost, slow.positions) == (fixed.cost, fixed.positions)
                assert (slow.level == fixed.level).all()
            layout = generate(rng.choice(PLACEMENT_TILES, size=(4, 4)), output_shape=(16, 16),
                              seed=int(rng.integers(2**31)), config=Config(symmetry=symmetry))
            if layout.status == "success" and (placed := place(layout.grid)).status == "ok":
                assert check(placed.level)["solvable"]


def test_maze_repair():
    two = np.zeros((8, 8), int)
    two[0, :3] = 1
    two[0, 4:] = 1                       # one wall between two corridors
    result = repair_maze(two)
    assert result.regions == 2 and result.carve_cost == 1 and result.fill_cost == 3
    assert get_number_regions(result.carve_level, [1]) == get_number_regions(result.fill_level, [1]) == 1
    assert repair_maze(np.zeros((8, 8), int)).carve_cost is None
    rng = np.random.default_rng(0)
    for _ in range(50):
        m = (rng.random((8, 8)) < 0.5).astype(int)
        r = repair_maze(m)
        assert r.regions == get_number_regions(m, [1])
        if r.carve_cost is not None:
            assert get_number_regions(r.carve_level, [1]) == 1 and (r.carve_level != m).sum() == r.carve_cost


def test_maze_repair_keeps_original_regions_and_fills_ties_in_scan_order():
    result = repair_maze([[1, 0, 1, 0, 1]])
    assert result.metadata() == {"regions": 3, "carve_cost": 2, "fill_cost": 2}
    assert result.carve_level.tolist() == [[1, 1, 1, 1, 1]]
    assert result.fill_level.tolist() == [[1, 0, 0, 0, 0]]


def test_structure_violations():
    rng = np.random.default_rng(1)
    for symmetry in (1, 8):
        sample = rng.integers(0, 8, size=(4, 4))
        config = Config(symmetry=symmetry)
        raw = generate(sample, output_shape=(16, 16), seed=5, config=config)
        patterns = pattern_set(sample, config)
        assert violations(raw.grid, patterns) == (0, 225)    # every window of a WFC output is a pattern
        broken = raw.grid.copy()
        broken[8, 8] = 99
        assert violations(broken, patterns)[0] == 4
