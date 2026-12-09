"""Search domains: tileset, chromosome shape and an evaluation callback."""
from dataclasses import asdict, dataclass
from time import perf_counter
from typing import Callable

from pcg_benchmark.probs.zelda.problem import ZeldaProblem

from Python.WFC import generate
from Python.evaluation import evaluate_maze
from Python.evaluation.maze import MAZE_SIZE, maze_domain_name, maze_path_target, maze_problem
from Python.evaluation.zelda import ENEMY_RANGE, PATH_TARGET as ZELDA_PATH_TARGET, SIZE, TILES, \
    _score_zelda, benchmark_level, evaluate_zelda, validate_scoring
from Python.globalfix import PLACEMENT_TILES, place, repair


@dataclass(frozen=True)
class Domain:
    """Evaluate once and return status, fitness and metadata; WFC domains generate, direct domains score."""
    name: str
    tiles: tuple
    evaluate: Callable
    render: Callable | None = None
    shape: tuple = (4, 4)
    representation: str = "wfc"


def maze_domain(path_target=None, *, size=MAZE_SIZE, genotype_shape=(4, 4)):
    """Square Maze scored by Python.evaluation.evaluate_maze with a configurable path target.

    Default 32: every step in the paper's Fig. 2 equals (1 + path/32) / 2, and with 16 (BinaryProblem's
    native 8x8 target) random search saturates at 1.0 (see doc/EXPERIMENTS.md, D1).
    """
    target = maze_path_target(path_target, size)

    def evaluate(genotype, seed, config):
        return evaluate_maze(genotype, seed=seed, config=config, path_target=target, size=size)
    return Domain(maze_domain_name(target, size), (0, 1), evaluate, maze_problem().render, genotype_shape)


def zelda_domain(tiles=TILES, enemy_range=ENEMY_RANGE, path_target=ZELDA_PATH_TARGET, *, genotype_shape=(4, 4)):
    """16x16 Zelda scored by Python.evaluation.evaluate_zelda (0.7 * Rentity + 0.3 * Rplay).

    Default tiles are the paper's eight (three enemy types, see doc/EXPERIMENTS.md, D2); BENCHMARK_TILES
    uses the Benchmark's single enemy type. Rendering draws every enemy as the Benchmark's bat.
    """
    enemy_range = tuple(enemy_range)
    problem = ZeldaProblem(width=SIZE, height=SIZE, enemies=enemy_range[1])

    def evaluate(genotype, seed, config):
        return evaluate_zelda(genotype, seed=seed, config=config, tiles=tiles, enemy_range=enemy_range,
                              path_target=path_target)
    name = f"zelda-{len(tiles)}tiles-enemies{enemy_range[0]}to{enemy_range[1]}-path{path_target}"
    return Domain(name, tiles, evaluate, lambda grid: problem.render(benchmark_level(grid)), genotype_shape)


@dataclass
class ProcessedEvaluation:
    """One generation followed by global processing (placement or repair) and scoring of the final level."""
    status: str                 # the WFC generation's status
    fitness: float
    score: object               # ZeldaScore of the scored level, None when generation failed
    wfc: object                 # the raw WFC Result
    level: object               # the scored level (processed, or raw when repair was over budget)
    process: dict | None        # PlaceResult / RepairResult metadata
    elapsed_seconds: float
    tiles: tuple
    scoring: dict

    @property
    def grid(self):
        return self.level

    def metadata(self):
        return {"status": self.status, "fitness": self.fitness,
                "score": asdict(self.score) if self.score is not None else None,
                "elapsed_seconds": self.elapsed_seconds, "wfc": self.wfc.metadata(), "output_shape": [SIZE, SIZE],
                "tiles": list(self.tiles), "scoring": self.scoring, "process": self.process}


def _processed_domain(name, tiles, scoring, process, enemy_range):
    problem = ZeldaProblem(width=SIZE, height=SIZE, enemies=enemy_range[1])

    def evaluate(genotype, seed, config):
        start = perf_counter()
        wfc = generate(genotype, output_shape=(SIZE, SIZE), seed=seed, config=config)
        if wfc.status != "success":
            return ProcessedEvaluation(wfc.status, 0.0, None, wfc, None, None, perf_counter() - start, tiles, scoring)
        fitness, score, level, meta = process(wfc.grid)
        return ProcessedEvaluation(wfc.status, fitness, score, wfc, level, meta, perf_counter() - start, tiles,
                                   scoring)
    return Domain(name, tiles, evaluate, lambda grid: problem.render(benchmark_level(grid)))


def zelda_placement_domain(enemy_range=ENEMY_RANGE, path_target=ZELDA_PATH_TARGET):
    """Zelda with entities placed after generation: genotypes use walls, floor and the three enemy types; one
    player, key and door are then put on the generated layout (Python.globalfix.place, 3 cells) and the paper's
    score is computed on the result. A layout without room for them is scored as generated."""
    enemy_range = tuple(enemy_range)
    validate_scoring(enemy_range, path_target)

    def process(grid):
        placed = place(grid)
        score = _score_zelda(placed.level, enemy_range, path_target)
        return score.fitness, score, placed.level, placed.metadata()
    scoring = {"name": "0.7 * Rentity + 0.3 * Rplay after placement", "enemy_range": list(enemy_range),
               "path_target": path_target, "failure_fitness": 0.0}
    return _processed_domain(f"zelda-placement-enemies{enemy_range[0]}to{enemy_range[1]}-path{path_target}",
                             PLACEMENT_TILES, scoring, process, enemy_range)


def zelda_repair_domain(enemy_range=ENEMY_RANGE, path_target=ZELDA_PATH_TARGET, cap=32, penalty=0.01):
    """Zelda searched with repair in the loop: each generated level is repaired (Python.globalfix.repair, at most
    `cap` changed cells) and scored as score(repaired) - penalty * cost; a level that needs more than `cap`
    changes scores score(raw) - penalty * (cap + 1)."""
    enemy_range = tuple(enemy_range)
    validate_scoring(enemy_range, path_target)
    if type(cap) is not int or cap < 0 or not 0 <= penalty < 1:
        raise ValueError("cap must be a nonnegative integer and 0 <= penalty < 1")

    def process(grid):
        fixed = repair(grid, cap)
        if fixed.status == "ok":
            score = _score_zelda(fixed.level, enemy_range, path_target)
            return score.fitness - penalty * fixed.cost, score, fixed.level, fixed.metadata()
        score = _score_zelda(grid, enemy_range, path_target)
        return score.fitness - penalty * (cap + 1), score, grid, fixed.metadata()
    scoring = {"name": "0.7 * Rentity + 0.3 * Rplay after repair - penalty * changed cells",
               "enemy_range": list(enemy_range), "path_target": path_target, "repair_cap": cap, "penalty": penalty,
               "failure_fitness": 0.0}
    return _processed_domain(f"zelda-repair-cap{cap}-penalty{penalty:g}-enemies{enemy_range[0]}to{enemy_range[1]}"
                             f"-path{path_target}", TILES, scoring, process, enemy_range)


MAZE = maze_domain()
ZELDA = zelda_domain()
