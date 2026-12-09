import numpy as np
import pytest

from Python.EA import smb_diagnostics as smb


def test_gate_counts_match_pinned_native_noise_limits():
    level = np.ones(smb.SHAPE, dtype=np.uint8)
    level[0, 5] = 0
    level[4, -1] = 0
    row = smb.inspect_level(level)
    assert smb.noise_limits()[1].tolist() == [0, 0, 0, 0, 2, 3, 7, 3, 3, 7, 15, 7, 7, 15, 7, 7]
    assert row["transitions_row_0"] == 2 and row["limit_row_0"] == 0
    assert row["transitions_row_4"] == 1 and row["limit_row_4"] == 2
    assert row["noise_row_0"] == pytest.approx(2 / 49)
    assert not row["pass_top_noise"] and row["pass_lower_noise"]
    assert not row["pass_empty"] and not row["simulator_entered"]


def test_repairs_edit_only_the_specified_cells_and_preserve_the_raw_map():
    level = np.ones(smb.SHAPE, dtype=np.uint8)
    level[6, :3] = 5
    level[6, -3:] = 5
    level[7, 3:5] = 5
    level[5, 2] = 7  # support disappears when the odd run is shortened
    level[5, 1] = 9  # support remains
    level[-1, 4] = 8
    raw = level.copy()
    top = smb.clear_top(level)
    fixed = smb.fix_pipes_and_enemies(top)
    assert np.array_equal(raw, level)
    assert int(np.count_nonzero(top != raw)) == 4 * 50
    assert np.argwhere(fixed != top).tolist() == [[5, 2], [6, 2], [6, 49], [15, 4]]
    assert fixed[5, 1] == 9 and fixed[7, 3:5].tolist() == [5, 5]
    row = smb.inspect_level(fixed)
    assert row["pass_top_noise"] and row["pass_pipes"] and row["pass_enemies"]


@pytest.mark.parametrize("top,other,launch", ((44, 0, False), (45, 45, False), (45, 44, True)))
def test_fixed_output_trigger_is_absolute_and_requires_strict_lead(top, other, launch):
    groups = {"4/ea": {"attempts": 900, "split_noise_gates": {"only_failed": {"top_noise": top, "empty": other}}}}
    assert smb.constraint_trigger(groups)["launch"] == launch
