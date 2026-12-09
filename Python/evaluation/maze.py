"""BinaryProblem scoring for square Maze levels with explicit EWFC assumptions."""
from dataclasses import asdict, dataclass
from time import perf_counter

from pcg_benchmark.probs.binary.problem import BinaryProblem
from pcg_benchmark.probs.utils import get_range_reward

from Python.WFC import Config, Result, generate
from ._grid import game_grid

# Every step in the paper's Fig. 2 equals (1 + path/32) / 2; see Python/EA/EXPERIMENTS.md, D1.
PATH_TARGET = 32
MAZE_SIZE = 8


def maze_path_target(path_target, size):
    """Default path target: half the level area (32 for 8x8)."""
    if type(size) is not int or size < 2:
        raise ValueError("Maze size must be an integer of at least 2")
    area = size * size
    if path_target is None:
        return area // 2
    if type(path_target) is not int or not 1 <= path_target <= area:
        raise ValueError(f"path_target must be an integer in [1, {area}]")
    return path_target


def maze_domain_name(path_target, size):
    return f"maze-path{path_target}" if size == MAZE_SIZE else f"maze-{size}x{size}-path{path_target}"


def maze_problem():
    """Benchmark info and render use the supplied grid's dimensions, independent of the control space."""
    return BinaryProblem(width=8, height=8)


def maze_quality(info, path_target, size=MAZE_SIZE):
    """BinaryProblem.quality with a configurable path target.

    The constructor rejects 32 for 8x8 (its control space needs target * 1.25 < 32), so the
    formula is applied with the Benchmark's own reward helper. path_target=16 equals native quality.
    """
    area = size * size
    regions = get_range_reward(info["regions"], 0, 1, 1, area / 10)
    return (regions + get_range_reward(info["path"], 0, path_target, area)) / 2


@dataclass(frozen=True)
class MazeScore:
    fitness: float
    regions: int
    path: int


@dataclass
class MazeEvaluation:
    status: str
    fitness: float
    regions: int | None
    path: int | None
    wfc: Result
    elapsed_seconds: float
    path_target: int = PATH_TARGET
    size: int = MAZE_SIZE

    @property
    def grid(self):
        return self.wfc.grid

    def metadata(self):
        return {"status": self.status, "fitness": self.fitness, "regions": self.regions,
                "path": self.path, "elapsed_seconds": self.elapsed_seconds,
                "wfc": self.wfc.metadata(), "output_shape": [self.size, self.size],
                "scoring": {"name": "BinaryProblem.quality formula", "width": self.size, "height": self.size,
                            "path_target": self.path_target, "failure_fitness": 0.0}}


def score_maze(level, *, path_target=None, size=MAZE_SIZE):
    """Score a square binary level of the requested size, with a default target of half its area."""
    target = maze_path_target(path_target, size)
    return _score_maze(game_grid(level, 1, (size, size)), target, size)


def _score_maze(level, target, size):
    info = maze_problem().info(level)
    return MazeScore(float(maze_quality(info, target, size)),
                     int(info["regions"]), int(info["path"]))


def evaluate_maze(sample, *, seed, config=Config(), path_target=None, size=MAZE_SIZE):
    """Generate exactly once; failed generations get fitness 0 and absent metrics."""
    start = perf_counter()
    target = maze_path_target(path_target, size)
    wfc = generate(game_grid(sample, 1), output_shape=(size, size), seed=seed, config=config)
    score = asdict(_score_maze(wfc.grid, target, size)) if wfc.status == "success" else {
        "fitness": 0.0, "regions": None, "path": None}
    return MazeEvaluation(status=wfc.status, **score, wfc=wfc, elapsed_seconds=perf_counter() - start,
                          path_target=target, size=size)
