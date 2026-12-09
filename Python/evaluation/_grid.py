"""Checks for externally supplied game grids."""
import numpy as np


def game_grid(level, max_tile, shape=None):
    grid = np.asarray(level)
    if grid.ndim != 2 or not grid.size or grid.dtype.kind not in "iu":
        raise ValueError("expected a nonempty 2D integer grid")
    if shape is not None and grid.shape != shape:
        raise ValueError(f"expected grid shape {shape}, got {grid.shape}")
    if grid.min() < 0 or grid.max() > max_tile:
        raise ValueError(f"tile IDs must be in [0, {max_tile}]")
    return grid
