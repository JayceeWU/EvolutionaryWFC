"""Global processing after WFC: requirement checks, constructive placement and bounded repair.

Zelda requirements follow the Benchmark's own path semantics (see zelda.py); Maze requires one connected
floor region (maze.py); structure.py measures how many 2x2 windows a modification breaks.
"""
from .maze import MazeRepair, repair_maze
from .structure import pattern_set, violations
from .zelda import PLACEMENT_TILES, PlaceResult, RepairResult, check, place, repair

__all__ = ["MazeRepair", "PLACEMENT_TILES", "PlaceResult", "RepairResult", "check", "pattern_set", "place",
           "repair", "repair_maze", "violations"]
