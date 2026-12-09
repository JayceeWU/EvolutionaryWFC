# Maze and Zelda evaluation

Evaluates a WFC input with one generation attempt, or scores an existing Maze or Zelda level. A failed generation
scores 0. Coordinates are `[y, x]`.

## Maze

```python
from Python.WFC import Config
from Python.evaluation import evaluate_maze, score_maze

sample = [[0, 0, 0, 0], [0, 1, 1, 0], [0, 1, 0, 0], [0, 1, 1, 1]]
result = evaluate_maze(sample, seed=0, config=Config())
print(result.status, result.fitness, result.regions, result.path)
if result.status == "success":
    assert score_maze(result.wfc.grid).fitness == result.fitness
```

- `score_maze(level, *, path_target=None, size=8)` returns fitness, regions and path for a square level. The default path
  target is half the level area.
- `evaluate_maze(sample, *, seed, config=Config(), path_target=None, size=8)` generates once and scores the result. It
  returns status, fitness, regions, path, the WFC result and timing. The encoding is `0=wall, 1=walkable`.
- On a failed generation (`contradiction`, `step_limit`) fitness is 0 and regions and path are None. A successful
  generation can also score 0; status tells the two apart.

Scoring computes regions and path with `BinaryProblem(width=8, height=8)` from the pinned Benchmark version, then applies
its quality formula:

```
fitness = (R(regions; 1 is best, 0 above 6.4) + min(path / path_target, 1)) / 2
```

Both rewards use the Benchmark's `get_range_reward`. The default path target is **32 for 8×8 levels**, compared with 16
in the Benchmark. The sustained plateaus in the paper's Figure 2 fit `(1 + path/32)/2`. With target 16, both searches
quickly reach a perfect score. The `BinaryProblem` constructor rejects target 32 at 8×8, so we apply its scoring formula
directly. See [Inferred settings](../../doc/EXPERIMENTS.md#inferred-settings).

`path` follows the Benchmark's `get_longest_path` (two shortest-path searches within each connected component), not the
exact longest simple path. Scoring always uses non-periodic 4-adjacency, even when WFC output is periodic.

```powershell
uv run --locked python -m Python.evaluation --seed-range 0 30 --output runs/maze_evaluation_path32
uv run --locked python -m Python.evaluation --seed-range 0 30 --path-target 16 --output runs/maze_path16
```

`--sample` accepts integer JSON/NPY (default `Python/WFC/examples/maze.json`), the WFC parameters are the same as for
`Python.WFC`, and the output directory must not exist.

### Enumeration check

The Maze enumeration is done in Go (`Go/cmd/enumerate`), and `check_enumeration` re-checks it in Python:

```powershell
uv run --locked python -m Python.evaluation.check_enumeration --go runs/maze_enumeration_path32_seeds_0_29 --output runs/maze_enumeration_path32_check
```

It checks the ID, mean, standard deviation, total, success rate, rank and translation-equivalence class on every row of
`scores.csv`, rebuilds the summary from the raw scores, and then uses `evaluate_maze` to regenerate all seeds of the top
input, the top K and `--sample` random IDs (default 200), requiring identical values. The result is written to
`report.json`, and it returns 1 if anything differs.

## Zelda

```python
from Python.evaluation import evaluate_zelda, score_zelda

sample = [[0, 0, 0, 0], [0, 1, 2, 0], [0, 3, 1, 4], [0, 1, 5, 1]]
result = evaluate_zelda(sample, seed=0)
print(result.status, result.fitness, result.score)
```

- `score_zelda(level, *, enemy_range=(1, 25), path_target=128)`: scores a 16×16 level and returns fitness, entity
  (Rentity) and play (Rplay), plus regions, players, keys, doors, enemies, player_key and key_door (-1 when unreachable).
- `evaluate_zelda(sample, *, seed, config=Config(), tiles=TILES, enemy_range=(1, 25), path_target=128)`: generates once,
  then scores.

### Encoding

| ID | Meaning | Source |
|---|---|---|
| 0 | Wall | Benchmark `ZeldaProblem` |
| 1 | Empty | Same |
| 2 | Player | Same |
| 3 | Key | Same |
| 4 | Door | Same |
| 5 | Bat | Same (the Benchmark's only enemy) |
| 6 | Scorpion | The paper's Figure 1(d) |
| 7 | Spider | The paper's Figure 1(c) |

The reproduction uses eight tile types because the paper's Figure 1 shows three kinds of enemies. The six-tile baseline
uses IDs 0 to 5. Before scoring, IDs 5 to 7 are merged into one enemy type.

### Scoring

Like the Benchmark's `ZeldaProblem.info`, the metrics count entities and measure the shortest player→key and key→door
paths. Enemies are passable; the door cannot be crossed on the way to the key.

```
Rentity = (R(players) + R(keys) + R(doors) + R(enemies)) / 4
Rplay   = 0 unless there is exactly 1 player, 1 key and 1 door; otherwise
        = (reach + bonus) / 2
          reach = (player→key reachable + key→door reachable) / 2
          bonus = min(total length of both paths / 128, 1), computed only when both are reachable
fitness = 0.7 × Rentity + 0.3 × Rplay
```

Every R uses the Benchmark's `get_range_reward`, with the area 256 as the upper bound: exactly 1 player, key or door scores
1, none scores 0, and more decline linearly (2 score 254/255); 1 to 25 enemies score 1, none scores 0, and more than 25
decline as (256 − n) / 231.

The paper describes these only in words; the following are reproduction assumptions:

- **Enemy range 1 to 25**: the paper says "up to 25 enemies". E05 uses the Benchmark-style 15 to 25 for comparison.
- **Bonus target 128 = 16×16 / 2**: the paper says "near half the level area", the same rule as Maze's 32 = 8×8 / 2.
- **Rplay divided by 2** averages reachability and the path bonus to keep the score between 0 and 1. The aggregate scores
  in Figure 3 do not identify how the playability term was computed.
- **No regions term**: the Benchmark's native quality has a connected-region term, which the paper's formula does not
  mention.
