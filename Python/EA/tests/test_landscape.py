import numpy as np
import pytest

from Python.EA import landscape as ls


def test_id_encoding_matches_the_enumeration():
    assert ls.id_of(ls.grid_of(22357)) == 22357
    assert ls.grid_of(22357).tolist() == [[0, 1, 0, 1], [0, 1, 1, 1], [0, 1, 0, 1], [0, 1, 0, 1]]


def test_equivalence_classes():
    # E08: 22357's cyclic-shift class has 16 members; symmetry 8 adds rotations and reflections.
    shifts = ls.equivalent_ids(22357, 1)
    assert len(shifts) == 16 and 22357 in shifts
    full = ls.equivalent_ids(22357, 8)
    assert set(shifts) < set(full) and len(full) % 16 == 0
    assert ls.equivalent_ids(0, 8) == [0] and ls.equivalent_ids(0xFFFF, 1) == [0xFFFF]


def test_neighbours_and_popcount():
    nb = ls.neighbours()
    assert nb.shape == (ls.N, 16) and nb[0].tolist() == [1 << b for b in range(16)]
    assert (ls.popcount(nb ^ np.arange(ls.N)[:, None]) == 1).all()


def test_single_peak_landscape():
    target = 12345
    f = -ls.popcount(np.arange(ls.N) ^ target).astype(float)
    reached = ls.hill_climb(f, ls.neighbours())
    assert (reached == target).all()
    result, _, d_class, strict = ls.analyse(f, 1, ls.neighbours(), np.random.default_rng(0))
    assert result["optimum"]["id"] == target and result["strict_local_optima"] == 1 and strict.sum() == 1
    assert result["hill_climb"]["reach_optimum_class_share"] == 1.0
    assert result["fdc"]["plain_hamming"] == pytest.approx(-1.0)
    assert result["neighbour_correlation"]["1"] > result["neighbour_correlation"]["4"] > 0


def test_ties_stay_put():
    f = np.zeros(ls.N)
    assert (ls.hill_climb(f, ls.neighbours()) == np.arange(ls.N)).all()
