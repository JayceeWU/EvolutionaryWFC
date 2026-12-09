"""Paper Zelda scoring (0.7 * Rentity + 0.3 * Rplay) on the pinned Benchmark's Zelda metrics."""
from dataclasses import asdict, dataclass
from time import perf_counter

import numpy as np
from pcg_benchmark.probs.utils import get_distance_length, get_num_tiles, get_number_regions, get_range_reward

from Python.WFC import Config, Result, generate
from ._grid import game_grid

# Benchmark ZeldaProblem IDs 0-5; the paper's Fig. 1 also draws scorpions and spiders, kept as 6 and 7
# and scored as the Benchmark's single enemy tile.
WALL, EMPTY, PLAYER, KEY, DOOR, BAT, SCORPION, SPIDER = range(8)
TILES = tuple(range(8))
BENCHMARK_TILES = tuple(range(6))
SIZE = 16
AREA = SIZE * SIZE
ENEMY_RANGE = (1, 25)
PATH_TARGET = AREA // 2


def validate_scoring(enemy_range, path_target):
    low, high = enemy_range
    if not all(type(v) is int for v in (low, high, path_target)) or not 0 <= low <= high < AREA \
            or not 1 <= path_target <= 2 * AREA:
        raise ValueError("enemy_range must be integers 0 <= low <= high < 256 and path_target in [1, 512]")


def benchmark_level(level):
    """Merge every enemy type into the Benchmark's enemy tile 5."""
    return np.where(level >= BAT, BAT, level)


def zelda_info(level):
    """The Benchmark's ZeldaProblem.info metrics, without the paths it only needs for diversity."""
    level = benchmark_level(level)
    return {"regions": get_number_regions(level, [1, 2, 3, 4, 5]),
            "players": get_num_tiles(level, [2]), "keys": get_num_tiles(level, [3]),
            "doors": get_num_tiles(level, [4]), "enemies": get_num_tiles(level, [5]),
            "player_key": int(get_distance_length(level, [2], [3], [1, 2, 3, 5])),
            "key_door": int(get_distance_length(level, [3], [4], [1, 2, 3, 4, 5]))}


def entity_reward(info, enemy_range):
    """Rentity: one player, one key, one door and enemies within enemy_range, as in ZeldaProblem.quality."""
    rewards = [get_range_reward(info[k], 0, 1, 1, AREA) for k in ("players", "keys", "doors")]
    rewards.append(get_range_reward(info["enemies"], 0, *enemy_range, AREA))
    return sum(rewards) / 4


def play_reward(info, path_target):
    """Rplay: 0 unless exactly one player, key and door; then mean of reachability and the length bonus."""
    if not info["players"] == info["keys"] == info["doors"] == 1:
        return 0.0
    reach = ((info["player_key"] > 0) + (info["key_door"] > 0)) / 2
    bonus = get_range_reward(info["player_key"] + info["key_door"], 0, path_target, 2 * AREA) if reach == 1 else 0.0
    return (reach + bonus) / 2


@dataclass(frozen=True)
class ZeldaScore:
    fitness: float
    entity: float
    play: float
    regions: int
    players: int
    keys: int
    doors: int
    enemies: int
    player_key: int
    key_door: int


@dataclass
class ZeldaEvaluation:
    status: str
    fitness: float
    score: ZeldaScore | None
    wfc: Result
    elapsed_seconds: float
    tiles: tuple = TILES
    enemy_range: tuple = ENEMY_RANGE
    path_target: int = PATH_TARGET

    @property
    def grid(self):
        return self.wfc.grid

    def metadata(self):
        return {"status": self.status, "fitness": self.fitness,
                "score": asdict(self.score) if self.score is not None else None,
                "elapsed_seconds": self.elapsed_seconds, "wfc": self.wfc.metadata(),
                "output_shape": [SIZE, SIZE], "tiles": list(self.tiles),
                "scoring": {"name": "0.7 * Rentity + 0.3 * Rplay", "enemy_range": list(self.enemy_range),
                            "path_target": self.path_target, "failure_fitness": 0.0}}


def score_zelda(level, *, enemy_range=ENEMY_RANGE, path_target=PATH_TARGET):
    """Score a 16x16 level; enemies may use any of the tile IDs 5-7."""
    validate_scoring(enemy_range, path_target)
    return _score_zelda(game_grid(level, SPIDER, (SIZE, SIZE)), enemy_range, path_target)


def _score_zelda(level, enemy_range, path_target):
    info = zelda_info(level)
    entity, play = entity_reward(info, enemy_range), play_reward(info, path_target)
    return ZeldaScore(float(0.7 * entity + 0.3 * play), float(entity), float(play), **info)


def evaluate_zelda(sample, *, seed, config=Config(), tiles=TILES, enemy_range=ENEMY_RANGE, path_target=PATH_TARGET):
    """Generate exactly once; failed generations get fitness 0 and no score."""
    start = perf_counter()
    validate_scoring(enemy_range, path_target)
    if tuple(tiles) not in (TILES, BENCHMARK_TILES):
        raise ValueError("tiles must be the six or eight Zelda tile IDs")
    wfc = generate(game_grid(sample, tiles[-1]), output_shape=(SIZE, SIZE), seed=seed, config=config)
    score = _score_zelda(wfc.grid, enemy_range, path_target) if wfc.status == "success" else None
    return ZeldaEvaluation(wfc.status, score.fitness if score else 0.0, score, wfc, perf_counter() - start,
                           tiles, tuple(enemy_range), path_target)
