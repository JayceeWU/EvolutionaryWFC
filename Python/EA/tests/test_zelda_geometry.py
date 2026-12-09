import numpy as np
import pytest

from Python.EA.zelda_geometry import METRICS, geometry


def test_room_patch_and_straight_corridor_share_are_rotation_invariant():
    # The non-wall entity in the room should not break its walkable footprint.
    level = np.array([[1, 1, 1, 0, 0, 0],
                      [1, 2, 1, 1, 1, 1],
                      [1, 1, 1, 0, 0, 0]])
    expected = {"walkable_density": 12 / 18, "open_patch_share": 9 / 12,
                "straight_corridor_share": 2 / 12, "largest_component_share": 1.0}
    assert geometry(level) == pytest.approx(expected)
    assert geometry(np.rot90(level)) == pytest.approx(expected)


def test_diagonals_and_corner_tiles_do_not_form_straight_corridors():
    level = np.array([[1, 1, 0], [1, 0, 0], [0, 0, 1]])
    result = geometry(level)
    assert result["largest_component_share"] == 0.75
    assert result["straight_corridor_share"] == result["open_patch_share"] == 0.0
    assert geometry(np.zeros((3, 3), dtype=int)) == dict.fromkeys(METRICS, 0.0)
