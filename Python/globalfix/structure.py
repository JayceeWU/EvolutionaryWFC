"""Local-structure damage: 2x2 windows of a level that are not patterns of the WFC input that generated it."""
import numpy as np

from Python.WFC import Config
from Python.WFC.core import build_catalog


def pattern_set(sample, config=Config()):
    """The input's patterns (with the run's symmetry and wrapping), as tuples of tile IDs."""
    return {tuple(int(v) for v in p.flat) for p in build_catalog(np.asarray(sample), config).patterns}


def violations(level, patterns, size=2):
    """(windows not in `patterns`, all windows) over the level without wrapping."""
    level = np.asarray(level)
    h, w = level.shape
    bad = sum(tuple(int(v) for v in level[y:y + size, x:x + size].flat) not in patterns
              for y in range(h - size + 1) for x in range(w - size + 1))
    return bad, (h - size + 1) * (w - size + 1)
