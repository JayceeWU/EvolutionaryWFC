import numpy as np
from PIL import Image

from Python.EA import symmetry_evidence as se


def test_windows_and_canonical_forms():
    grid = np.array([[0, 1, 0], [2, 3, 2]])
    assert se.windows(grid) == {(0, 1, 2, 3), (1, 0, 3, 2)}
    # A window and its mirror image share one canonical form; rotations do too.
    assert se.canonical((0, 1, 2, 3)) == se.canonical((1, 0, 3, 2)) == se.canonical((2, 0, 3, 1))
    assert se.canonical((0, 0, 0, 1)) != se.canonical((0, 0, 1, 1))


def test_tile_classes_groups_identical_blocks(tmp_path):
    colors = [(200, 40, 40), (90, 90, 90), (250, 220, 0)]
    layout = np.array([[0, 1, 2, 1], [1, 0, 1, 2]])
    img = np.zeros((2 * se.TILE_PX, 4 * se.TILE_PX, 3), np.uint8)
    for (y, x), k in np.ndenumerate(layout):
        img[y * se.TILE_PX:(y + 1) * se.TILE_PX, x * se.TILE_PX:(x + 1) * se.TILE_PX] = colors[k]
    img[3, 3] = (0, 0, 0)  # a stray pixel must not create a new class
    Image.fromarray(img).save(tmp_path / "map.png")
    grid = se.tile_classes(tmp_path / "map.png")
    assert grid.shape == (2, 4) and grid.max() == 2
    assert (grid == grid[0, 0]).tolist() == (layout == 0).tolist()


def test_tiling_detection_and_scores():
    sample = np.arange(16).reshape(4, 4) % 8
    tiled = np.tile(sample, (5, 5))[1:17, 2:18]
    assert se.is_tiling(tiled, sample)
    broken = tiled.copy()
    broken[5, 5] = (broken[5, 5] + 1) % 8
    assert not se.is_tiling(broken, sample)
    scores = se.tiling_scores()
    # One player, key, door and enemy in the input gives 16 of each and Rplay = 0.
    one_each = np.tile(np.array([2, 3, 4, 5] + [1] * 12).reshape(4, 4), (4, 4))
    assert np.min(np.abs(scores - se.score_zelda(one_each).fitness)) == 0
    assert scores.max() < 0.7  # a tiling never earns the playability bonus


def test_tiling_fraction_small_sample():
    assert se.tiling_fraction(8, 3)["exact_tilings"] == 0
    assert se.tiling_fraction(1, 3)["succeeded"] == 3


def test_plateaus():
    assert se.plateaus([0.1, 0.1, 0.2, 0.2, 0.3]) == [(1, 0.1), (3, 0.2), (5, 0.3)]
