"""Direct level-search domains: score full maps without calling WFC or repairing tiles."""
from dataclasses import asdict, dataclass
from time import perf_counter

import numpy as np

from Python.evaluation.maze import MAZE_SIZE, maze_path_target, score_maze
from Python.evaluation.zelda import ENEMY_RANGE, PATH_TARGET as ZELDA_PATH_TARGET, TILES, score_zelda
from .domains import Domain, maze_domain, zelda_domain


@dataclass
class DirectEvaluation:
    fitness: float
    score: object
    grid: np.ndarray
    tiles: tuple
    scoring: dict
    elapsed_seconds: float
    status: str = "success"

    def metadata(self):
        return {"status": self.status, "fitness": self.fitness, "score": asdict(self.score),
                "elapsed_seconds": self.elapsed_seconds, "representation": "direct",
                "output_shape": list(self.grid.shape), "tiles": list(self.tiles), "scoring": self.scoring}


def direct_maze_domain(path_target=None, *, size=MAZE_SIZE):
    target = maze_path_target(path_target, size)
    reference = maze_domain(target, size=size)

    def evaluate(level, seed, config):
        start = perf_counter()
        score = score_maze(level, path_target=target, size=size)
        return DirectEvaluation(score.fitness, score, np.array(level, copy=True), (0, 1),
                                {"name": "BinaryProblem.quality formula", "width": size, "height": size,
                                 "path_target": target, "failure_fitness": 0.0}, perf_counter() - start)
    return Domain("direct-" + reference.name, (0, 1), evaluate, reference.render, (size, size), "direct")


def direct_zelda_domain(tiles=TILES, enemy_range=ENEMY_RANGE, path_target=ZELDA_PATH_TARGET):
    tiles, enemy_range = tuple(tiles), tuple(enemy_range)
    reference = zelda_domain(tiles, enemy_range, path_target)

    def evaluate(level, seed, config):
        start = perf_counter()
        score = score_zelda(level, enemy_range=enemy_range, path_target=path_target)
        return DirectEvaluation(score.fitness, score, np.array(level, copy=True), tiles,
                                {"name": "0.7 * Rentity + 0.3 * Rplay", "enemy_range": list(enemy_range),
                                 "path_target": path_target, "failure_fitness": 0.0}, perf_counter() - start)
    return Domain("direct-" + reference.name, tiles, evaluate, reference.render, (16, 16), "direct")
