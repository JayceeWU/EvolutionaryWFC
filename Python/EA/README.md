# EA and random search

Implements the paper's evolutionary algorithm (Section III-D) and random search baseline (Section III-E). The default
WFC search evaluates one generated level per input; direct mode searches complete levels with the same scoring function.
See the [experiment log](../../doc/EXPERIMENTS.md) for protocols, rerun commands and archived results.

## Algorithm

| Parameter | Default | Source |
|---|---|---|
| population | 10 | Paper |
| generations | 100 | Paper |
| tournament | 3 (selects N/2 = 5 parents) | Paper |
| Offspring per parent | One unchanged copy and one mutant | Paper |
| mutations | 1 to 5 positions, set by the standard deviation of population fitness | Paper gives the range; the mapping is assumed |
| initial_p | 0.5, adapted by whether the score improves | Paper gives the initial value; the update rule is assumed |
| Elitism | The generation's best individual enters the next generation | Paper |

Each generation: evaluate all individuals → select parents by tournament → produce copies and mutated offspring → elitism.
By default, every WFC evaluation uses a new seed, including evaluations of copies and elites. Random search draws 10 new
individuals per generation. Both methods record each generation's scores and keep the best individual of the run.

The paper leaves the following implementation choices open.

- **Mutation count**: `mutations = 5 - round(4 × min(std / 0.25, 1))`. The more converged the population (the smaller the
  standard deviation), the more mutations; at std ≥ 0.25 it is 1.
- **Mutation operator**: pick candidate positions without replacement. At each position, replace the tile with
  probability p using a uniform draw that can return the original tile.
- **Adapting p**: when the generation's best score exceeds the previous best_so_far, `p ×= 0.9`, otherwise `p /= 0.9`,
  clamped to [0.1, 1.0]. Generation 0 makes no adjustment.
- **Elite placement**: if the generation's best individual already enters the next generation as a copy, nothing is done;
  otherwise it replaces the last mutated offspring.
- **Tournament**: draw 3 individuals without replacement; ties go to the one drawn first.
- A failed generation gets fitness 0, and the individual still takes part in selection.

These thresholds are all fields of `SearchConfig`. The whole run uses a single `np.random.default_rng(seed)`, from which
the WFC seed of every evaluation is drawn, so under the same seed EA and random search have identical generation-0
populations and evaluation seeds. `repeats=k` (E13 to E15) evaluates each individual with k seeds per generation and takes
the mean.

See the [scoring formulas](../evaluation/README.md) and [inferred settings](../../doc/EXPERIMENTS.md#inferred-settings).

## Python API

```python
from Python.EA import SearchConfig, maze_domain, direct_maze_domain, run_ea, run_random

maze = maze_domain()                                   # path target 32
ea = run_ea(maze, seed=0, config=SearchConfig())       # 10 × 100 = 1,000 evaluations
rs = run_random(maze, seed=0, config=SearchConfig())
print(ea.best.fitness, ea.best.genotype, ea.history[-1])
direct = run_ea(direct_maze_domain(), seed=0)          # search 8×8 levels directly
```

- `run(method, domain, *, seed, config)`, where method is `"ea"` or `"random"`. It returns a `SearchResult`: `history`
  holds the per-generation records (best, mean, std, best_so_far, success_rate; EA also has mutation_p and mutations),
  `best` is the best individual of the whole run, and `metadata()` can be written directly as JSON.
- `Domain(name, tiles, evaluate, render, shape=(4,4), representation="wfc")`: `evaluate(genotype, seed, config)` returns
  an object with status, fitness and metadata(). `maze_domain`, `zelda_domain`, `direct_maze_domain` and
  `direct_zelda_domain` are ready-made domains.
- Direct mode reuses the same selection and probability updates. Mutation targets 1 to 5 candidate cells in the full
  level. The search draws evaluation seeds to keep the random streams aligned but does not use them to score levels.

## Command line

```powershell
uv run --locked python -m Python.EA --seed-range 0 30 --output runs/maze_example
uv run --locked python -m Python.EA --domain zelda --symmetry 8 --seed-range 0 30 --output runs/zelda_example
```

The CLI runs both search methods by default. `--seed-range START STOP` excludes STOP. Symmetry defaults to 1;
the main reproduction uses 8 ([decision D4](../../doc/EXPERIMENTS.md#inferred-settings)). See `--help` for other options.

Each run writes to a new directory.

- `runs/<output-dir>/` (not tracked by Git): for each seed, `run.json` (configuration, per-generation records, best
  individual), `best_genotype.npy` and `best_output.npy/png`, plus `summary.json` and `curves.png`.
- `summary.json` and `curves.png` are copied to a new experiment subdirectory of `--record-dir` only when that flag is
  passed explicitly. `--name` defaults to the output directory name.

The left panel of `curves.png` shows the mean best score so far across seeds and the interquartile band. The right panel
shows the first seed's run.

## Tests

```powershell
uv run --locked python -m pytest -q
```
