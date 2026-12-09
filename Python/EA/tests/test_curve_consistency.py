import numpy as np

from Python.EA.curve_consistency import discrepancy, holm, leave_one_out, p_value, percentiles, snap


def test_snap_moves_only_maze_readings_near_the_score_grid():
    assert snap([0.72014, 0.7266], "maze").tolist() == [0.71875, 0.7266]  # 0.7266 is 0.0078 from the grid
    assert snap([0.72014], "zelda").tolist() == [0.72014]


def test_percentiles_use_mid_ranks_with_ties():
    pool = np.array([[0.1, 0.5], [0.2, 0.5], [0.3, 0.5], [0.4, 0.5]])
    assert percentiles(pool, np.array([0.25, 0.5])).tolist() == [50.0, 50.0]
    assert percentiles(pool, np.array([0.0, 0.9])).tolist() == [0.0, 100.0]


def test_leave_one_out_excludes_the_run_itself():
    pool = np.array([[0.0], [1.0], [2.0]])
    assert leave_one_out(pool)[:, 0].tolist() == [0.0, 50.0, 100.0]
    same = np.zeros((4, 3))
    assert np.all(leave_one_out(same) == 50.0)


def test_discrepancy_and_p_value():
    assert discrepancy([50, 50]) == 0 and discrepancy([0, 100]) == 1
    assert p_value([0.1, 0.2, 0.3], 0.25) == 2 / 4
    assert p_value([0.1, 0.2, 0.3], 0.9) == 1 / 4


def test_holm_is_monotone_and_capped():
    assert holm([0.01, 0.04, 0.03]) == [0.03, 0.06, 0.06]
    assert holm([0.5, 0.9]) == [1.0, 1.0]
