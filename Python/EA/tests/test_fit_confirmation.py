import numpy as np

from Python.EA.fit_confirmation import STEP, mean_curve_steps, plateau_grid, step_counts


def test_steps_count_changes_above_the_threshold_only():
    curve = [0.70, 0.70, 0.70 + STEP / 2, 0.72, 0.72, 0.75]
    assert step_counts(curve) == 2
    assert list(step_counts([curve, [0.5] * 6])) == [2, 0]


def test_mean_curves_step_wherever_any_member_steps():
    # two runs that improve at different generations: their mean steps twice, each run once
    runs = np.array([[0.0, 0.0, 1.0, 1.0], [0.0, 1.0, 1.0, 1.0]])
    assert list(step_counts(runs)) == [1, 1]
    assert set(mean_curve_steps(runs, 2)) == {2}
    assert set(mean_curve_steps(runs, 1)) == {1}


def test_plateau_grid_recovers_maze_path_lengths():
    grid = plateau_grid({"ea": [(0, 0.7655), (9, 0.8748)]})["ea"]
    assert [p["path"] for p in grid] == [17, 24]
    assert all(abs(p["distance"]) < 0.0003 for p in grid)
