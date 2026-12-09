"""Maze requirement (one connected floor region) and two repairs: open walls, or fill stray floor.

Tiles: 0 wall, 1 floor. Regions use the Benchmark's 4-neighbour flood fill.
"""
from dataclasses import dataclass

import numpy as np

from .grid import carve_search, components, flat, neighbour_lists, path_to


@dataclass
class MazeRepair:
    regions: int
    carve_cost: int | None   # walls opened to join every region to the largest (None without floor)
    carve_level: np.ndarray
    fill_cost: int | None    # floor cells outside the largest region turned into walls
    fill_level: np.ndarray

    def metadata(self):
        return {"regions": self.regions, "carve_cost": self.carve_cost, "fill_cost": self.fill_cost}


def repair_maze(level):
    """Both repairs of a binary level; a level that already has one region costs 0."""
    h, w, cells = flat(level)
    nbrs = neighbour_lists(h, w)
    labels, sizes = components([c == 1 for c in cells], nbrs)
    regions = len(sizes)
    if not regions:
        original = np.asarray(level).copy()
        return MazeRepair(0, None, original, None, original)

    main = sizes.index(max(sizes))
    fill = [0 if (c == 1 and labels[i] != main) else c for i, c in enumerate(cells)]
    fill_cost = sum(sizes) - sizes[main]
    out, carved = list(cells), 0
    while len(sizes) > 1:
        # Multi-source search from the whole main region: a virtual start joined to every main cell.
        starts = [i for i, label in enumerate(labels) if label == main]
        passable = [c == 1 for c in out]
        wall = [c == 0 for c in out]
        best = None
        for s in starts:  # equivalent to one multi-source search; cheapest (cost, steps, target, start)
            cost, steps, parent = carve_search(passable, wall, s, nbrs)
            for t, label in enumerate(labels):
                if label >= 0 and label != main and cost[t] < (1 << 30):
                    key = (cost[t], steps[t], t, s)
                    if best is None or key < best[0]:
                        best = (key, parent)
        (_, _, target, start), parent = best
        for c in path_to(parent, start, target):
            if out[c] == 0:
                out[c], carved = 1, carved + 1
        labels, sizes = components([c == 1 for c in out], nbrs)
        main = sizes.index(max(sizes))
    return MazeRepair(regions, carved, np.array(out).reshape(h, w), fill_cost, np.array(fill).reshape(h, w))
