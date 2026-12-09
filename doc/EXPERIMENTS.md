# Experiment log

Protocols, results and rerun commands for E01 to E47, grouped by research question. See the
[README](../README.md#reproducing-e01-to-e47-from-scratch) to rerun the full study.

| Part | Question | Experiments |
|---|---|---|
| [1 Reproducing the paper](#1-reproducing-the-paper) | How to fix the settings the paper leaves unstated, and how far the reproduction goes | E01 to E07, E17, E18, E34, E35 |
| [2 Remaining differences](#2-remaining-differences) | Can the two differences between the main setting and the paper's curves be explained | E28, E36, E40, E42, E43 |
| [3 Selection bias from single evaluations](#3-selection-bias-from-single-evaluations) | How far a high search score is from the input's true quality | E08, E09, E16, E19 |
| [4 Re-evaluation under equal budgets](#4-re-evaluation-under-equal-budgets) | Should budget go to trying new inputs or to re-evaluating existing ones | E13 to E15, E23, E27, E39, E45 |
| [5 Global post-processing](#5-global-post-processing) | Can repair or placement after generation satisfy global conditions | E20 to E22, E38, E46 |
| [6 Representation, algorithm and scale](#6-representation-algorithm-and-scale) | Does the advantage of the WFC input representation hold with other algorithms and sizes | E10 to E12, E24 to E26, E29, E30 |
| [7 Other domains](#7-other-domains) | In other Benchmark domains, at which step does failure occur | E31 to E33, E44, E47 |
| [8 Paper claims summary](#8-paper-claims-summary) | Do the paper's claims hold across settings | E37, E41 |

## Experiments behind the report

| Report paragraph (Section 3) | Experiments |
|---|---|
| Reproducing the paper: settings and curves | E01 to E07, E17, E18, E35 |
| Reproducing the paper: remaining differences | E28, E36, E40, E42, E43 |
| Selection bias | E08, E09, E16, E17, E19, E41 |
| Re-evaluation | E13 to E15, E23, E27, E39, E45 |
| Post-processing | E20, E38 |
| Representation and cost | E10 to E12, E24, E26 |
| Generality | E25, E29 to E33, E44, E47 |
| Quantifying the paper's Zelda claims | E34, E37, E41 |

## Conventions

- **Search.** The default is 10 candidates, 100 generations, tournament size 3 and 1,000 WFC calls per search.
  EA and random search start with the same candidates and evaluation seeds for a given search seed. See the
  [algorithm](../Python/EA/README.md#algorithm).
- **WFC.** The default is a 4×4 input, a 2×2 pattern, periodic input and non-periodic output, with no step limit.
  Failed generations score 0. Early WFC runs use symmetry 1. The main reproduction uses symmetry 8 (E17), and
  several extensions compare both settings.
- **Three metrics.**
  - Search endpoint: the best candidate score recorded during a search. In the default search this is the maximum
    of 1,000 single evaluations.
  - Held-out quality (the report's scores on unseen seeds): the mean score of new levels from a fixed search elite.
    Each experiment lists its generation seeds.
  - Qualification rate: Maze requires a single connected region, and strict qualification additionally requires a path
    of at least 32; Zelda requires static solvability, i.e. exactly 1 player, 1 key and 1 door, with a path from the
    player to the key and from the key to the door. The denominator includes generation failures.
- **Input sources** (from E19 on): U is a uniform random input, R a random-search elite, E an EA elite, T the top 100 of
  the Maze enumeration. The report calls an input (or exemplar) an example, and an elite a selected example.
- **Percentile** is the mid-rank percentile of a paper readout among our runs. The paper counts generations from 1; the
  paper's generation 1 corresponds to our generation 0.
- **Intervals** are 95% percentile bootstrap intervals (10,000 resamples, RNG 2026). The resampling unit is a search run
  or a frozen elite; each experiment states its pairing rule.
  Intervals are nominal unless stated otherwise.
- **Python and Go.** Small experiments use Python; large-batch search, enumeration and held-out scoring use Go.
  See [Python and Go parity checks](../Go/README.md#consistency-with-python).
- **Preregistration.** Protocols are in [doc/](./). E44 reanalyzes data from E31, E32 and E33.
- **Data.** The commands below write individual experiments under `runs/`. The full rerun writes to `runs/full_study`
  by default and leaves other outputs in place. [`Python/EA/experiments/`](../Python/EA/experiments/) holds the archives.
  Use `--record-dir` to copy a result to a new archive directory.
- **Commands.** Examples run in PowerShell from the repository root. Input directories are produced by the
  corresponding upstream experiments. Historical timings come from one machine (Windows 11, Intel Core Ultra 5 225H,
  Go 1.26.5). The `.cache/*.exe` files used by the per-experiment commands are built as follows:

```powershell
New-Item -ItemType Directory -Force .cache | Out-Null
Push-Location Go
foreach ($tool in 'ea', 'finalquality', 'enumerate', 'adaptive', 'baselines', 'globalcheck', 'maze-panel', 'cost',
                  'placementpanel', 'e46search', 'mazequalification', 'wfc') {
    go build -o "../.cache/$tool.exe" "./cmd/$tool"
}
Pop-Location
```

## 1 Reproducing the paper

### Reproduction targets

The paper's Figures 2 and 3 draw only one best-so-far curve per method, with no error bands and no statement of the
number of runs or the seeds.
`python -m Python.EA.paper_figures` reads the step values pixel by pixel from the original PDF figures kept in the
repository (precision about 0.0003 in the later part of the curves), and `paper_comparison` then reads each whole curve
generation by generation and plots it together with the distribution of our runs.

![Paper Figure 2](../Python/EA/experiments/paper_fig2_maze.png)

- **Figure 2 (Maze).** EA starts near 0.720, reaches 0.766 at generation 3 and stays at 0.875 from generation 22.
  Random search starts near 0.766, reaches 0.797 at generation 12 and 0.859 at generation 53. The five sustained
  plateau readings fit `(1 + k/32)/2` to within about 0.00023, consistent with a single region and a path target of 32.

![Paper Figure 3](../Python/EA/experiments/paper_fig3_zelda.png)

- **Figure 3 (Zelda).** EA: 0.610 → 0.616 → 0.619 → 0.644 → 0.685 → 0.690 → 0.695 (almost flat from about generation
  27); random search: about 0.60 initially, reaching 0.662 at generation 94.
  Both curves stay below 0.7. The total score alone does not identify the playability contribution.

```powershell
uv run --locked python -m Python.EA.paper_figures
uv run --locked python -m Python.EA.paper_comparison --preset symmetry8 --output runs/paper_comparison
```

Archived: [symmetry 1 comparison](../Python/EA/experiments/paper_comparison/paper_comparison_default.png) (E02, E04),
[symmetry 8 comparison](../Python/EA/experiments/paper_comparison/paper_comparison_symmetry8.png) (E17) and the JSON files of the
same names.

### Inferred settings

**D1 Maze path target 32.** The sustained plateaus in Figure 2 fit `(1 + path/32)/2`, unlike targets 16 and 28.
With target 16, every search reaches 1.0 by generation 10, so the endpoints cannot distinguish the methods (E01).
See the [Maze scoring formula](../Python/evaluation/README.md#maze) for how target 32 is implemented.

**D2 Zelda uses 8 tile types.** The paper's Figure 1 shows three enemy sprites recurring in WFC patterns. We give each
its own tile and merge them for scoring. With eight tiles, the mean initial best score is 0.605, closer to the paper's
initial scores than the six-tile setting's 0.625 (E04 and E06).

**D3 Zelda scoring.** We implement `0.7 × Rentity + 0.3 × Rplay` using the assumptions below. See the
[scoring formula](../Python/evaluation/README.md#zelda).

- The entity reward reuses the `get_range_reward` of `ZeldaProblem.quality`, with an upper bound of the area, 256.
  Random levels usually have dozens of entities, and with a smaller bound the generation-0 scores fall far below the
  paper's.
- Enemy range 1 to 25 (the paper's "up to 25 enemies"). A Benchmark-style 15 to 25 makes the EA endpoint too low (E05).
- Rplay = (reachability + path reward) / 2, with path target 128 = 16×16/2 (the paper's "near half the level area", the
  same rule as Maze's 32 = 8×8/2).
  Figure 3 shows total scores, not the playability terms.
- The connected-region term of the Benchmark's native quality is left out; the paper's formula does not mention it.

**D4 Symmetry 8 for the main reproduction.** Evidence: the kinds of 2×2 windows in the Zelda levels of the
paper's Figure 1 (E18), the Zelda random-search endpoint (E17), the endpoint compatibility of both figures (E34, E35),
and the default of mxgmn/WaveFunctionCollapse, which the paper cites. The main reproduction (`reproduce_paper`) uses
symmetry 8, periodic input and non-periodic output. General commands such as `python -m Python.EA` and
`go run ./cmd/ea` still default to symmetry 1, so the E01 to E16 commands reproduce unchanged; pass `--symmetry 8`
explicitly when needed (`-symmetry 8` for Go).

**WFC boundaries.** Under symmetry 1, Zelda with non-periodic input mostly fails to generate (E07), and the Maze windows
in the paper's Figure 1 also rule out symmetry 1 with non-periodic input (E43);
under symmetry 8 both input boundaries are compatible with the curves (E34, E35), so we take the cited implementation's
default, periodic input. Non-periodic output is also that implementation's default; E28 tests periodic output.

### E01 to E07 Early setting comparisons

Each group uses symmetry 1, periodic input unless noted, and 30 search seeds per method.
The paper endpoints are 0.875 / 0.859 for Maze and 0.695 / 0.662 for Zelda (EA / random search).

| ID | Setting | EA endpoint median (IQR) | Random endpoint median (IQR) | Generation-0 mean | Generation success rate (EA / random) |
|---|---|---|---|---|---|
| E01 | Maze, path target 16 | 1.000 (1.000 to 1.000) | 1.000 (1.000 to 1.000) | 0.887 | 100% / 100% |
| E02 | Maze, path target 32 | 0.922 (0.906 to 0.937) | 0.891 (0.875 to 0.922) | 0.680 | 100% / 100% |
| E03 | Maze, path target 32, non-periodic input | 0.906 (0.875 to 0.906) | 0.875 (0.844 to 0.902) | 0.732 | 98.0% / 95.2% |
| E04 | Zelda, 8 tiles, enemies 1 to 25 | 0.693 (0.684 to 0.699) | 0.641 (0.636 to 0.651) | 0.605 | 99.5% / 100% |
| E05 | E04, enemies 15 to 25 | 0.680 (0.672 to 0.683) | 0.641 (0.636 to 0.651) | 0.605 | 99.8% / 100% |
| E06 | E04, the Benchmark's 6 tiles | 0.698 (0.692 to 0.699) | 0.660 (0.653 to 0.668) | 0.625 | 99.2% / 99.8% |
| E07 | E04, non-periodic input | 0.614 (0.542 to 0.717) | 0.481 (0.358 to 0.525) | 0.026 | 58.7% / 2.3% |

- **E01** All 30 searches per method reach 1.0 by generation 10. The EA still has a higher population mean over
  generations 90 to 99 (0.844 vs 0.404).
- **E02** EA and random search start tied. EA leads from generation 1 and rises fastest in the first 20
  generations. Scores are generally 0.03 to 0.05 higher than in the paper.
- **E03** Endpoints are closer to the paper, and 2 to 5% of attempts fail. With symmetry 8, the failures disappear and
  changing the input boundary has little effect on the Maze endpoints (E34).
- **E04** The start and the EA endpoint match the paper; the random endpoint is low (the paper's 0.662 is above the
  maximum of 0.658 over 30 seeds), which E17 and E18 explain.
  The best EA levels have a median of 4 players, 4 keys and 4 doors. Two of the 30 best levels have one of each and at
  least one reachable leg. Only one has both reachable legs.
- **E05** The EA has to push down the numbers of players, keys and doors while keeping 15 or more enemies, and the
  endpoint drops to 0.680 (the paper at the 93rd percentile). Not adopted.
- **E06** The endpoints match, the start is high; in 5 EA seeds the best level has Rplay > 0, while the paper's curve
  never exceeds 0.7. Serves as the control for D2.
- **E07** A non-periodic 8-tile input has only 9 windows, and many patterns lack a neighbor in some direction; random
  search's generation success rate is only 2.3%, inconsistent with the paper's generation 0 of 0.610 / 0.597. This
  conclusion holds only under symmetry 1 (E34).

Records: `experiments/e01_maze_path16/` through `experiments/e07_zelda_nonperiodic_input/`, each with `summary.json` and
`curves.png` (left: mean and interquartile band over the 30 seeds; right: the single run of the first seed).

```powershell
uv run --locked python -m Python.EA --seed-range 0 30 --path-target 16 --output runs/e01_maze_path16
uv run --locked python -m Python.EA --seed-range 0 30 --output runs/e02_maze_path32
uv run --locked python -m Python.EA --seed-range 0 30 --no-input-periodic --output runs/e03_maze_path32_nonperiodic_input
uv run --locked python -m Python.EA --domain zelda --seed-range 0 30 --output runs/e04_zelda
uv run --locked python -m Python.EA --domain zelda --enemy-range 15 25 --seed-range 0 30 --output runs/e05_zelda_enemies15to25
uv run --locked python -m Python.EA --domain zelda --tiles 6 --seed-range 0 30 --output runs/e06_zelda_6tiles
uv run --locked python -m Python.EA --domain zelda --no-input-periodic --seed-range 0 30 --output runs/e07_zelda_nonperiodic_input
```

### E17 Main reproduction with symmetry 8

mxgmn/WaveFunctionCollapse, which the paper cites, defaults to symmetry 8 in the overlapping model (43 of the 65
overlapping samples in `samples.xml` use the default), and ikarth/wfc_2019f also defaults to `rotations=8`, whereas
E01 to E16 used symmetry 1. This experiment changes only the symmetry, to 8; everything else is as in E02 and E04.
This is the setting that `reproduce_paper` reruns.

| Condition | Generation-0 median | EA endpoint median (IQR) | Random endpoint median (IQR) | Paper percentile (EA / random) |
|---|---:|---:|---:|---:|
| Maze, symmetry 1 (E02) | 0.711 | 0.922 (0.906 to 0.937) | 0.891 (0.875 to 0.922) | 2 / 5 |
| Maze, symmetry 8 | 0.719 | 0.906 (0.906 to 0.922) | 0.883 (0.863 to 0.906) | 7 / 20 |
| Zelda, symmetry 1 (E04) | 0.606 | 0.693 (0.684 to 0.699) | 0.641 (0.636 to 0.651) | 62 / 100 |
| Zelda, symmetry 8 | 0.615 | 0.689 (0.686 to 0.690) | **0.662** (0.655 to 0.667) | 87 / 50 |

Held-out set (generation seeds 30 to 59; data from the [E34 per-seed table](../Python/EA/experiments/e34_input_periodic/per_seed.csv),
identical to the output of `reproduce_paper`):

| Domain | EA / random mean | EA − random [95% interval] | Qualified (EA / random, 900 each) |
|---|---:|---:|---|
| Maze | 0.630 / 0.560 | +0.070 [+0.019, +0.118] | single connected 420, 257 |
| Zelda | 0.661 / 0.628 | +0.032 [+0.021, +0.044] | statically solvable 0, 0 |

- The Zelda random endpoint 0.662 equals the paper's value (50th percentile), which explains the only difference in E04
  (the reason is in E18); the cost is a slightly lower EA endpoint, with the paper at the 87th percentile.
  The paper percentiles for Maze rise from 2/5 to 7/20.
- In E18, most uniform inputs produced exact tilings under symmetry 1, while none of the 300 sampled outputs did under
  symmetry 8. Zelda's held-out EA advantage is +0.032 with symmetry 8, compared with +0.017 with symmetry 1. E23 repeats
  the fixed evaluation comparison under symmetry 8.

Records: [Maze summary](../Python/EA/experiments/e17_maze_symmetry8/summary.json),
[Zelda summary](../Python/EA/experiments/e17_zelda_symmetry8/go_summary.json)
(Zelda with symmetry 8 takes about 4 hours in Python, so it runs in Go), and an earlier
[held-out check](../Python/EA/experiments/e17_symmetry_final_quality/summary.json) on generation seeds 0 to 29, separate from the table
above.

```powershell
uv run --locked python -m Python.EA.reproduce_paper --output runs/paper_e17
```

### E18 Zelda random endpoints and symmetry

The paper's Zelda random endpoint exceeds all 30 E04 runs. E05 to E07 test enemy range, tile count and input wrapping.
The following evidence points to a symmetry greater than 1.

1. **Window kinds** (independent of any scoring assumption). Cut into 16-pixel blocks, the Zelda levels in the paper's
   Figure 1(c)(d) have 49 and 48 kinds of 2×2 windows.
   Every window must be some pattern, and a periodic 4×4 input has at most 16 patterns under symmetry 1 and at most 32
   under symmetry 2, so the paper used at least 3 rotation or reflection variants. Counting rotations and reflections
   as one kind leaves 14 and 15 kinds. The Maze counts do not distinguish symmetries when input is periodic.
2. **Score grid.** With symmetry 1, 85% of sampled uniform inputs produced exact tilings, compared with 0% under
   symmetry 8. No tiled-level score is within 0.0005 of the paper's random-search scores at 0.6263, 0.6356, 0.6388
   or 0.662.
3. **Full runs** (E17). Under symmetry 8 the paper's random endpoint is at the 50th percentile; under symmetry 1 it is
   above all 30 seeds.

Records: [evidence.json](../Python/EA/experiments/e18_zelda_random_gap/evidence.json).

```powershell
uv run --locked python -m Python.EA.symmetry_evidence --output runs/e18_zelda_random_gap
```

### E34 Non-periodic input and symmetry 8

In E03, Maze with non-periodic input is closer to Figure 2; in E17, Zelda with symmetry 8 is closer to Figure 3; in E07,
Zelda with symmetry 1 and non-periodic input mostly fails to generate.
This experiment adds symmetry 8 with non-periodic input, to check whether one WFC setting is compatible with both
figures. Each domain gets 30 new runs each of EA and random search, which together with E02 to E04, E07 and E17 make
four WFC settings. The cited implementation defaults to symmetry 8, periodic input, non-periodic output and N=3; the
paper states N=2, so it changed at least N.

Compatibility criterion (fixed before seeing the Zelda results): in each domain, all 4 paper readouts (the
initial-population best and the endpoint of each method) lie within the 5th to 95th percentiles of our 30 runs.

| WFC setting | Maze EA endpoint | Maze random endpoint | Maze initial (EA / random) | Zelda EA endpoint | Zelda random endpoint | Zelda initial (EA / random) | Compatible with both figures |
|---|---:|---:|---:|---:|---:|---:|---|
| symmetry 1, periodic input (E02, E04) | 2 | 5 | 63 / 83 | 62 | 100 | 73 / 27 | No |
| symmetry 1, non-periodic input (E03, E07) | 23 | 37 | 57 / 73 | 60 | 97 | 97 / 97 | No |
| symmetry 8, periodic input (E17) | 7 | 20 | 60 / 83 | 87 | 50 | 40 / 13 | Yes |
| symmetry 8, non-periodic input (this experiment) | 7 | 22 | 67 / 92 | 63 | 30 | 45 / 30 | Yes |

| New condition | Initial median | EA endpoint median (IQR) | Random endpoint median (IQR) | Search generation success (EA / random) | Reached 0.69 by generation 27 |
|---|---:|---:|---:|---:|---:|
| Maze, symmetry 8, non-periodic input | 0.711 | 0.906 (0.891 to 0.922) | 0.891 (0.863 to 0.906) | 100% / 100% | n/a |
| Zelda, symmetry 8, non-periodic input | 0.611 | 0.693 (0.689 to 0.697) | 0.668 (0.659 to 0.675) | 99.9% / 99.9% | 2 / 30 |

- **symmetry 8 is the key.** Under symmetry 8, both input boundaries put all 8 readouts within the 5th to 95th
  percentiles; under symmetry 1 neither boundary does:
  with periodic input the Maze EA endpoint is at the 2nd percentile and the Zelda random endpoint is above all runs,
  and with non-periodic input Zelda mostly fails to generate. The curves cannot tell whether the input is periodic.
- **E03 is closer to Figure 2, but comes with more generation failures.** Under symmetry 8, non-periodic input brings
  the generation success rate back to 100%, and the paper percentiles for Maze back to the 7th and 22nd.
- **Held-out set.** With symmetry 8 and non-periodic input, EA minus random is Maze +0.095 [+0.034, +0.157] and Zelda
  +0.053 [+0.031, +0.077].
  Switching the input to non-periodic under symmetry 8 changes the EA by Maze +0.007 [−0.044, +0.057] and Zelda
  −0.011 [−0.024, +0.001].
- **The paper says "the EA advantage on Zelda is smaller than on Maze".** By the difference of median search
  endpoints, the Zelda gap is no smaller than the Maze gap in all three comparable settings
  (symmetry 1 periodic input 0.052 vs 0.031, symmetry 8 periodic input 0.027 vs 0.023, symmetry 8 non-periodic input
  0.025 vs 0.016), and the paper's own curves give 0.033 vs 0.016 as well. On the held-out set, the point estimate of
  the Maze advantage is larger, but "Maze advantage minus Zelda advantage" is +0.038 [−0.007, +0.085] in E17 and
  +0.043 [−0.017, +0.103] with non-periodic input; both intervals contain zero (`paper_analysis`, paired by search seed
  within each domain).

Records: [summary](../Python/EA/experiments/e34_input_periodic/summary.json),
[per-seed table](../Python/EA/experiments/e34_input_periodic/per_seed.csv),
[comparison with the paper's curves](../Python/EA/experiments/e34_input_periodic/paper_open_input.png),
[per-generation and cross-domain analysis](../Python/EA/experiments/paper_analysis/paper_analysis.json).

![E34](../Python/EA/experiments/e34_input_periodic/paper_open_input.png)

**Rebuilding the eight source search groups.** First generate E02, E03, E04, E07 and E17. E34 reuses these six search
groups and then computes the two symmetry 8 groups with non-periodic input.

```powershell
foreach ($domain in 'maze', 'zelda') {
    .\.cache\ea.exe -domain $domain -symmetry 8 -input-periodic=false -seed-range 0:30 -output "runs/e34_${domain}_sym8_go"
}
uv run --locked python -m Python.EA.input_periodic --go-scorer .cache/finalquality.exe --workers 4 --output runs/e34_input_periodic
uv run --locked python -m Python.EA.paper_analysis --heldout runs/e34_input_periodic/per_seed.csv --output runs/paper_analysis
```

### E35 Preregistered confirmation of curve compatibility

E35 fixes the E34 criterion in advance and retests the four WFC settings in both domains on new search seeds 60 to 89.
There are 480 searches in total. See the [protocol](E35-preregistration.md) (`c74377f`).

| WFC setting | Maze EA endpoint | Maze random endpoint | Maze initial (EA / random) | Zelda EA endpoint | Zelda random endpoint | Zelda initial (EA / random) | Compatible with both figures |
|---|---:|---:|---:|---:|---:|---:|---|
| symmetry 1, periodic input | **2** | 5 (boundary) | 55 / 73 | 68 | 95 (boundary) | 77 / 50 | No |
| symmetry 1, non-periodic input | 18 | 15 | 53 / 72 | 60 | **100** | **100 / 100** | No |
| symmetry 8, periodic input | 5 (boundary) | 8 | 53 / 80 | 93 | 52 | 52 / 30 | Yes |
| symmetry 8, non-periodic input | 12 | 18 | 60 / 82 | 52 | 17 | 47 / 20 | Yes |

Bold marks out-of-range readouts; "boundary" means exactly on an endpoint of the closed interval (the two Maze cases are
related to ties at score steps).

- **All predictions hold.** Both symmetry 8 input boundaries are compatible in both domains, and each of the two
  symmetry 1 boundaries is incompatible in one domain.
  Pooling the old and new runs (60 in total) leaves the conclusion unchanged: with symmetry 1 and periodic input, the
  Maze EA endpoint is at the 2nd percentile and the Zelda random endpoint at the 98th.
- **The remaining differences reproduce.** Under the two symmetry 8 settings, the paper's Maze EA endpoint is at the 5th
  and 12th percentiles; Zelda EA reaches 0.69 by generation 27 in 1/30 and 2/30 runs, as in E34.
- **The paper's curves are consistent with single runs.** Using the new runs with symmetry 8 and periodic input, we count
  steps, i.e. adjacent generations whose best-so-far differs by more than 0.001.
  Each averaged curve averages n runs drawn without replacement from the 30, 10,000 times (RNG 2035).

  | Curve | Paper steps | Single run 5% / 50% / 95% | Paper percentile among single runs | 2-run average 10% / 50% / 90% | 3-run average 10% / 50% / 90% |
  |---|---:|---:|---:|---:|---:|
  | Maze EA | 3 | 1.5 / 4 / 6.5 | 27 | 5 / 7 / 10 | 7 / 10 / 13 |
  | Maze random | 2 | 1 / 3 / 5 | 22 | 4 / 6 / 8 | 6 / 8 / 11 |
  | Zelda EA | 9 | 4.5 / 10.5 / 16 | 30 | 12 / 16 / 20 | 15 / 18 / 23 |
  | Zelda random (descriptive only) | 6 | 2.5 / 5 / 7 | 85 | 5 / 8 / 11 | 7 / 10 / 12 |

  On the three discriminating curves, 97.7 to 98.1% of 2-run averaged curves have more steps than the paper's, and
  99.88 to 100% of 3-run averaged curves. All five plateau values of the paper's Maze curves lie on the single-evaluation
  value grid `(1 + k/32)/2`, within 0.00023. Using the distribution of single runs as the reference for the paper's
  curves is therefore appropriate.

Records: [summary and prediction verdicts](../Python/EA/experiments/e35_fit_confirmation/summary.json),
[per-seed table](../Python/EA/experiments/e35_fit_confirmation/per_seed.csv).
First rebuild the eight source groups as in E34 (the analysis pools the old and new seeds):

```powershell
foreach ($domain in 'maze', 'zelda') { foreach ($symmetry in 1, 8) { foreach ($wrap in 'periodic', 'open') {
    $flag = if ($wrap -eq 'open') { '-input-periodic=false' } else { '-input-periodic=true' }
    .\.cache\ea.exe -domain $domain -symmetry $symmetry $flag -seed-range 60:90 -output "runs/e35_${domain}_sym${symmetry}_${wrap}_go"
} } }
uv run --locked python -m Python.EA.fit_confirmation --output runs/e35_fit_confirmation
```

## 2 Remaining differences

Under the main setting, two differences appear in every batch of runs: the paper's Maze EA endpoint sits around
percentiles 4 to 7 of our distribution; the paper's Zelda EA reaches 0.695 at about generation 27, while our runs rarely
reach even 0.690 by generation 27. This section tests possible causes.

### E28 Periodic output

For Maze and Zelda under both symmetries, run EA and random search with 30 search seeds per group, changing only the WFC
output to periodic, and compare with the non-periodic results of E02, E04 and E17.

| Zelda EA condition | Endpoint median | Reaches 0.69 by generation 27 | Endpoint reaches 0.69 | Paper endpoint percentile |
|---|---:|---:|---:|---:|
| symmetry 1, non-periodic | 0.693 | 1 / 30 | 19 / 30 | 62 |
| symmetry 1, periodic output | 0.683 | 0 / 30 | 6 / 30 | 93 |
| symmetry 8, non-periodic | 0.689 | 1 / 30 | 11 / 30 | 87 |
| symmetry 8, periodic output | 0.692 | 4 / 30 | 20 / 30 | 85 |

- Under symmetry 8, periodic output makes the Zelda EA reach 0.69 more often, but the paper's generation-27 performance is
  still rare, and the paper endpoint is still at the 85th percentile. The output boundary affects the curves, but it
  cannot be determined from a single curve.
- Held-out set: the Zelda symmetry 8 EA changes by −0.0015 [−0.0128, +0.0092]; random search changes by −0.0261
  [−0.0431, −0.0092], and its generation success rate drops from 100% to 95.2%. For the four Maze groups, all held-out
  difference intervals contain zero.

Records: [summary](../Python/EA/experiments/e28_output_periodic/summary.json), [per-seed table](../Python/EA/experiments/e28_output_periodic/per_seed.csv),
[paper curve comparison](../Python/EA/experiments/e28_output_periodic/paper_wrapped.png).

```powershell
foreach ($domain in 'maze', 'zelda') { foreach ($sym in 1, 8) {
    .\.cache\ea.exe -domain $domain -symmetry $sym -output-periodic -seed-range 0:30 -output "runs/e28_${domain}_sym${sym}_go"
} }
uv run --locked python -m Python.EA.output_periodic --go-scorer .cache/finalquality.exe --output runs/e28_output_periodic
```

### E36 Mutation-rule sweep

The paper gives only the range of the number of mutated cells (1 to 5) and the initial mutation probability (0.5). In the
E17 archive, the default rule proposes 4 to 5 candidate positions in 697 of the 780 Zelda populations of the first 26
reproduction steps; estimated as "candidate cells × p × (1 − 1/number of tile types)", each mutant actually changes 2.30
cells on average (Maze: 1.05 cells). E36 keeps the rest of the E17 setting fixed and compares 5 cell-count rules with 6
probability-update rules ([protocol](E36-preregistration.md), `e641bd0`). The Zelda primary metric is reaching
0.6942 by generation 27; for Maze, we check the percentile of the paper endpoint and the curve area error over the first
27 generations.

**Screening** (search seeds 1000 to 1029, 1,800 EA runs). Number of Zelda runs per rule that reach 0.6942 by generation 27
(denominator 30 per cell). "Cumulative" means comparing with the all-time best; the default is "decreasing, reference
0.25" plus "cumulative 0.90".

| Cell-count rule | Cumulative 0.80 | Cumulative 0.90 | Cumulative 0.97 | Previous generation 0.90 | Inverse 0.90 | Fixed 0.50 |
|---|---:|---:|---:|---:|---:|---:|
| Decreasing, reference 0.10 | 0 | 0 | 1 | 1 | 1 | 1 |
| Decreasing, reference 0.25 | 1 | 1 | 0 | 0 | 1 | 1 |
| Decreasing, reference 0.50 | 0 | 0 | 0 | 0 | 1 | 0 |
| Increasing, reference 0.25 | 2 | 0 | 0 | 0 | 0 | 0 |
| Fixed 3 cells | 0 | 1 | 0 | 0 | 1 | 0 |

The highest is only 2/30, below the prespecified 10% threshold. Following the fallback rule, "increasing cell count +
cumulative 0.80" was selected, and the frozen record was committed before confirmation (`3891754`).

**Confirmation** (search seeds 2000 to 2099; 600 runs in total across the default rule, the frozen candidate and random
search; the held-out set is generation seeds 3000 to 3029).

| Metric | Default EA | Frozen candidate EA |
|---|---:|---:|
| Zelda reaches 0.6942 by generation 27 | 0 / 100 | 0 / 100 |
| Zelda reaches 0.690 by generation 27 | 4 / 100 | 0 / 100 |
| Maze percentile of the paper endpoint | 5.0 | 7.5 |
| Maze area error over the first 27 generations | 0.06134 | 0.05793 |
| Maze held-out mean score / single-connected-region rate | 0.634 / 48.7% | 0.620 / 43.6% |
| Zelda held-out mean score | 0.659 | 0.664 |

The candidate passes the Maze criterion, but the Zelda gain from screening does not replicate, so the joint two-domain
criterion fails. Within the swept range, no set of mutation rules reproduces the early Zelda rise while keeping Maze
compatibility.

Records: [screening summary](../Python/EA/experiments/e36_mutation_sweep/screen_summary.json), [frozen record](../Python/EA/experiments/e36_mutation_sweep/selection.json),
[confirmation summary](../Python/EA/experiments/e36_mutation_sweep/confirm_summary.json), [held-out per-elite table](../Python/EA/experiments/e36_mutation_sweep/heldout_per_seed.csv).

```powershell
uv run --locked python -m Python.EA.mutation_sweep screen --go-ea .cache/ea.exe --output runs/e36_mutation_sweep --workers 8
uv run --locked python -m Python.EA.mutation_sweep confirm --go-ea .cache/ea.exe --go-scorer .cache/finalquality.exe --output runs/e36_mutation_sweep --workers 8 --frozen runs/e36_mutation_sweep/selection.json
```

### E40 Curve-level consistency with the paper

E40 compares the shape of each paper curve with individual runs, beyond the start and end points checked in E35.
See the [protocol](E40-E43-preregistration.md).

For each curve, E40 computes per generation the percentile u(g) of the paper readout within the run pool; the discrepancy
D is the mean of |u(g) − 50| / 50 over the 100 generations. The null distribution uses leave-one-out, with each run in the
pool taking a turn as the "paper"; summing D over the four curves gives the total discrepancy (200,000 Monte Carlo draws).
The pool for symmetry 8 with periodic input merges the default runs of E17, E35 and the E36 confirmation stage (160 runs
per curve); each other setting has 60.

| Setting | Maze EA D (p) | Maze random D (p) | Zelda EA D (p) | Zelda random D (p) | Four-curve total p |
|---|---:|---:|---:|---:|---:|
| symmetry 8, periodic input | 0.678 (0.19) | 0.683 (0.19) | 0.886 (0.019) | 0.786 (0.081) | **0.0034** |
| symmetry 8, non-periodic input | 0.612 (0.33) | 0.609 (0.36) | 0.639 (0.18) | 0.914 (0.016) | 0.016 |
| symmetry 1, periodic input | 0.735 (0.098) | 0.765 (0.15) | 0.625 (0.28) | 0.353 (0.74) | 0.101 |
| symmetry 1, non-periodic input | 0.379 (0.75) | 0.534 (0.46) | 0.522 (0.43) | 0.967 (0.033) | 0.140 |

- **Both predictions failed.** Neither symmetry 1 setting had a total p below 0.05, and the largest total p was for
  symmetry 1 with non-periodic input. The curve profiles are descriptive.
- **Why.** Single runs vary widely: the median D of the leave-one-out null distribution is 0.45 to 0.51. D averages over 100
  generations, and the symmetry 1 mismatch is concentrated at the endpoint, so the intermediate generations dilute it:
  for example, with symmetry 1 and periodic input the paper's Zelda random endpoint is above every run, yet that curve's D
  is only 0.353. The endpoint percentile (E35) is more sensitive to this kind of mismatch.
- **Curve profiles.** Under the main setting, Maze random search is at the 0th percentile from paper generation 43
  through 52. Zelda EA is below the median through generation 14 and above the 90th percentile from generation 16.

![E40](../Python/EA/experiments/e40_curve_consistency/profiles.png)

Records: [summary](../Python/EA/experiments/e40_curve_consistency/summary.json), [per-curve table](../Python/EA/experiments/e40_curve_consistency/per_curve.csv).

```powershell
uv run --locked python -m Python.EA.curve_consistency --output runs/e40_curve_consistency
```

### E42 Search implementation details

E36 swept the mutation rules; E42 tests three other search details that the paper does not specify (implemented in both
Python and Go, defaults unchanged):

| Candidate | Description | Actual WFC generations per search (Maze / Zelda) |
|---|---|---:|
| A | An offspring identical to its parent reuses the parent's score | about 340 / 500 |
| C | Tournament sampling with replacement (default: without replacement) | 1,000 / 1,000 |
| AC | A and C together | about 340 / 500 |
| D1 | Random search carries over the best input so far and reuses its score | 901 / 901 |
| D2 | Same as D1, but the carried-over input is regenerated every generation | 1,000 / 1,000 |

Screening (search seeds 9000 to 9029) uses the E40 D as the metric: the sum of D over the two EA curves is 1.549 for the
default, 1.256 for A, 1.561 for C and 1.306 for AC; for random search it is 1.425 for the default, 1.371 for D1 and 1.698
for D2. Per the preregistration, A and D1 were frozen (`2b1c0aa`) and confirmed on search seeds 10000 to 10099 (100 runs per
group):

| Metric | Default EA | A | Default random | D1 |
|---|---:|---:|---:|---:|
| Maze curve D (p) | 0.667 (0.16) | 0.298 (0.87) | 0.612 (0.29) | 0.571 (0.37) |
| Zelda curve D (p) | 0.904 (0.020) | 0.944 (0.0099) | 0.845 (0.040) | 0.828 (0.059) |
| Percentile of the paper Maze endpoint | 4.0 | 38.5 | 17.5 | 19.0 |
| Maze area error over the first 27 generations | 0.054 | 0.008 | 0.018 | 0.015 |
| Percentile of the paper Zelda endpoint | 94.0 | 99.0 | 53.0 | 57.0 |
| Zelda reaches 0.690 by generation 27 | 4 / 100 | 2 / 100 | 0 / 100 | 0 / 100 |
| Held-out quality Maze / Zelda | 0.638 / 0.658 | 0.572 / 0.650 | 0.526 / 0.633 | 0.526 / 0.634 |
| Maze single-connected-region rate | 52.5% | 31.3% | 25.0% | 24.7% |

- **A brings the Maze curve close to the paper** (ΔS = −0.329, one-sided 95% upper bound −0.238): the early area error
  drops from 0.054 to 0.008, and the paper endpoint moves to the 38.5th percentile.
  But the Zelda discrepancy grows instead, so the joint criterion fails; elite quality is also worse (Maze held-out
  −0.066, single-connected-region rate −21 percentage points): when the cached score is reused, a lucky score is never
  resampled, so selection bias is larger.
- **D1 reduces the discrepancy slightly** (ΔS = −0.059). Held-out metrics change little.

Records: [screening and freeze](../Python/EA/experiments/e42_implementation_sweep/selection.json), [confirmation summary](../Python/EA/experiments/e42_implementation_sweep/confirm_summary.json),
[held-out per-seed table](../Python/EA/experiments/e42_implementation_sweep/confirm_heldout_per_seed.csv).

```powershell
uv run --locked python -m Python.EA.implementation_sweep screen --output runs/e42_implementation_sweep
uv run --locked python -m Python.EA.implementation_sweep confirm --output runs/e42_implementation_sweep --frozen runs/e42_implementation_sweep/selection.json
```

### E43 Paper Figure 1 forensics

The Maze levels in the paper's Figure 1(a)(b) come from the arXiv source files (`binary_ea.png`, `binary_random.png`); the
Zelda levels in Figure 1(c)(d) are extracted from the PDF, split by appearance into 7 and 6 tile classes, and each class
is identified by eye ([mapping](../Python/EA/experiments/e43_figure1_tiles.json)).

**Under our scoring, none of the four examples equals the endpoint of its curve.**

| Figure | Reproduced score | Paper endpoint | Score components |
|---|---:|---:|---|
| (a) Maze EA | 0.673 | 0.875 | 2 regions (one is a single cell walled in), path 17 |
| (b) Maze random | 0.502 | 0.859 | 3 regions, path 12 |
| (c) Zelda EA | 0.669 | 0.695 | 9 players, 8 keys, 12 doors, 43 enemies; Rentity 0.955, Rplay 0 |
| (d) Zelda random | 0.673 | 0.662 | 6 players, 17 keys, 8 doors, 35 enemies; Rentity 0.962, Rplay 0 |

**Recovering the inputs.** Assuming 2×2 patterns and non-periodic output, a candidate input's window catalog must contain
every 2×2 window of the example level.

- **Maze.** Both levels use the same 13 windows. The number of inputs whose pattern sets contain all 13 is 96 with
  symmetry 1 and periodic input, **0** with symmetry 1 and non-periodic input, and 28,128 and 14,492 with symmetry 8.
  A non-periodic 4×4 input has only 9 windows, which cannot cover 13 kinds without rotations and reflections, so the
  paper's own figure rules out the E03 setting. Under symmetry 8 there are too many candidates, so the filtering power is
  limited.
- **Zelda.** Each level has 128 candidates, all of them the 16 translations and 8 rotations/reflections of one input. The
  inputs matching the EA example have held-out quality 0.657 to 0.666 on generation seeds 30 to 59 (median of our EA elites:
  0.666); those matching the random example have 0.625 to 0.655 (median of our random elites: 0.629).
- **Exploratory addition.** Each of the two recovered inputs is generated 1,000 times (seeds 0 to 999): the EA input has mean
  0.662 and max 0.685, never reaching the paper's EA endpoint 0.6947; allowing a figure-reading tolerance of 0.0005, 14.2%
  of the random input's generations reach the paper's random endpoint 0.662.

How the Figure 1 examples were chosen, their inputs and the authors' scoring setting still need confirmation from the
authors. Records: [summary](../Python/EA/experiments/e43_figure1/summary.json),
[1,000 generations of the recovered inputs](../Python/EA/experiments/e43_figure1/recovered_inputs.json). Requires the four Maze
enumerations on generation seeds 30 to 59 (see E08 and E09):

```powershell
uv run --locked python -m Python.EA.figure1_forensics --elites-csv runs/e34_input_periodic/per_seed.csv --output runs/e43_figure1 --go-scorer .cache/finalquality.exe
```

## 3 Selection bias from single evaluations

WFC is stochastic: each generation from the same input gives a different level and score. A search records the highest of
1,000 single evaluations, so it necessarily favors inputs that happened to generate a good level.
Maze has only 65,536 binary 4×4 inputs, so all of them can be enumerated and this bias seen exactly.

### E08 and E09 Maze enumeration

For each input boundary, generate an 8×8 level for every combination of the 65,536 inputs and 30 generation seeds
(0 to 29), with path target 32 and symmetry 1. Rank inputs by the exact total score, with equal totals tied. The input ID
is the 16-bit grid in row order. Each boundary uses 1,966,080 generation attempts. With 14 Go workers, E08 took about
21 seconds and E09 took about 12 seconds. Enumeration is a reference, separate from the search budgets.

| Metric | E08 periodic input | E09 non-periodic input |
|---|---|---|
| Best input on seeds 0 to 29 | 22357, `0101/0111/0101/0101` | 44590, `1010/1110/0010/1110` |
| Mean score of the best input (standard deviation) | 0.7643 (0.112) | 0.7860 (0.034) |
| 50 / 90 / 99 / 99.9% quantiles of the mean scores of all inputs | 0.173 / 0.662 / 0.723 / 0.738 | 0.256 / 0.699 / 0.729 / 0.758 |
| Inputs with mean score ≥ 0.75 / ≥ 0.70 | 7 / 3,540 | 140 / 6,455 |
| Generation success rate | 99.9997% | 95.33% (84 inputs fail every time) |

- With periodic input, cyclically shifted inputs get the same patterns, weights and adjacencies, only in a different index
  order, and generally generate different levels under the same seed.
  This splits the 65,536 inputs into 4,156 classes; the median range of mean scores within a class is 0.051, larger than
  the spread among the top 20 (0.746 to 0.764), so the differences at the top are within seed noise.
- Across the two input boundary conditions, the rank correlation over all inputs is 0.70, but the top 100 do not overlap:
  the best input depends strongly on WFC settings that the paper does not state.
- The "best" here applies only to seeds 0 to 29; see E16 for performance on another set of seeds.

Records: [E08](../Python/EA/experiments/e08_maze_enumeration/summary.json), [E09](../Python/EA/experiments/e09_maze_enumeration_nonperiodic_input/summary.json)
(including the levels tied for first and the Python check report). The full score file `scores.csv` (45 MB) is not in Git;
rebuild it with the commands below. `check_enumeration` regenerates in Python every seed of the first place, the top 20 and
200 random IDs, and requires the values to match Go exactly.

```powershell
.\.cache\enumerate.exe -output runs/maze_enumeration_path32_seeds_0_29
.\.cache\enumerate.exe -input-periodic=false -output runs/maze_enumeration_path32_nonperiodic_seeds_0_29
uv run --locked python -m Python.evaluation.check_enumeration --go runs/maze_enumeration_path32_seeds_0_29 --output runs/maze_enumeration_path32_seeds_0_29_check
uv run --locked python -m Python.evaluation.check_enumeration --go runs/maze_enumeration_path32_nonperiodic_seeds_0_29 --output runs/maze_enumeration_path32_nonperiodic_seeds_0_29_check
```

Later experiments (E16, E19, E43, the demo) also use four enumerations on generation seeds 30 to 59:

```powershell
foreach ($s in @(@(1, 'true', ''), @(1, 'false', 'nonperiodic_'), @(8, 'true', 'symmetry8_'), @(8, 'false', 'symmetry8_nonperiodic_'))) {
    $symmetry, $wrap, $tag = $s
    .\.cache\enumerate.exe -symmetry $symmetry "-input-periodic=$wrap" -seed-range 30:60 -output "runs/maze_enumeration_path32_${tag}seeds_30_59"
}
```

### E16 A different set of generation seeds

The enumerations and held-out quality of E08 to E15 all use generation seeds 0 to 29 (set A). E16 redoes every comparison with
the never-used seeds 30 to 59 (set B): the elites are not reselected, only the evaluation seeds change;
the Maze enumeration is fully rerun on set B.

| Metric | Periodic input | Non-periodic input |
|---|---|---|
| Rank correlation of all inputs' mean scores between sets A and B | 0.988 | 0.992 |
| Overlap of the top 10 / 20 / 100 / 1,000 | 0 / 0 / 29 / 470 | 4 / 6 / 47 / 576 |
| Set A's first place on set B | 22357: 0.764 → **0.685, rank 5,189** | 44590: 0.786 → 0.766, rank 38 |
| Mean score of set A's top 10 | 0.754 → 0.711 | 0.779 → 0.768 |
| First place over all 60 seeds | 20303 (`0100/1111/0100/1111`), 0.748 | 36821 (`1000/1111/1101/0101`), 0.778 |

![Two sets of generation seeds](../Python/EA/experiments/e16_heldout_seeds/heldout.png)

- **Overall ranks are stable, but the highest ranks shift.** On set B, set A's top 10 lose an average of 0.044 with
  periodic input and 0.011 with non-periodic input.
- **The fixed elites change little on average.** Every group's mean shifts by less than 0.01. For example, Maze EA with
  periodic input changes by +0.004 [−0.003, +0.012]. The main patterns from E12 and E15 hold on set B. In Zelda, the
  gap between EA and random search narrows on unseen seeds. In Maze with non-periodic input, the interval for that gap
  includes zero on both sets.

| Conclusion (difference in EA held-out mean score) | Set A (seeds 0 to 29) | Set B (seeds 30 to 59) |
|---|---|---|
| Maze periodic: WFC EA − WFC random | +0.063 [+0.012, +0.117] | +0.075 [+0.020, +0.134] |
| Maze non-periodic: WFC EA − WFC random | +0.023 [−0.013, +0.059] | +0.024 [−0.012, +0.060] |
| Zelda: WFC EA − WFC random | +0.008 [−0.006, +0.020] | +0.017 [+0.004, +0.028] |
| Maze periodic: direct EA − WFC EA | +0.290 [+0.264, +0.323] | +0.285 [+0.260, +0.318] |
| Zelda: direct EA − WFC EA | −0.028 [−0.039, −0.014] | −0.034 [−0.043, −0.022] |
| Maze: re-evaluation k=10 − k=1 (EA) | +0.046 [+0.021, +0.078] | +0.037 [+0.013, +0.070] |
| Zelda: re-evaluation k=10 − k=1 (EA) | −0.011 [−0.023, +0.003] | −0.021 [−0.032, −0.009] |

Records: [summary](../Python/EA/experiments/e16_heldout_seeds/summary.json), [per-elite table](../Python/EA/experiments/e16_heldout_seeds/per_elite.csv).
Requires the E08 and E09 enumerations (seeds 0 to 29 and 30 to 59) and the source directories of E12 and E15:

```powershell
uv run --locked python -m Python.EA.heldout --e12-csv runs/e12_representation_comparison/per_seed.csv --output runs/e16_heldout_seeds
```

### E19 Maze fitness landscape

This experiment uses the enumeration tables to study why the EA does not find better inputs. Fitness is each input's mean
over seeds 0 to 29 (f30) or over seeds 0 to 59 (f60, less noisy).
Neighbors are inputs that differ in exactly one cell; a local optimum is strictly higher than all 16 of its neighbors; hill
climbing is steepest ascent. The distance to the optimum is the minimum Hamming distance to "all inputs with the same
pattern set as the best input" (including cyclic shifts with periodic input, and also rotations and reflections with
symmetry 8).

| Metric (f60) | symmetry 1 | symmetry 8 |
|---|---|---|
| Best input | 20303, 0.748 (8 equivalent inputs) | 30039 (`0111/0101/0101/0111`), 0.745 (32 equivalent inputs) |
| Strict local optima | 345 (0.5%), median 0.723 | 259 (0.4%), median 0.718 |
| Hill climbing from every input: reaches the best equivalence class / ends within 0.02 of the best | 3.3% / 59% | 21% / 61% |
| Fitness-distance correlation (FDC) | −0.39 | −0.44 |
| Fitness correlation of inputs differing in 1 / 2 / 4 / 8 cells | 0.77 / 0.60 / 0.35 / −0.01 | 0.78 / 0.61 / 0.35 / −0.01 |
| EA elites: f60 median, top x%, number that are local optima | 0.686, top 7.7%, 0/30 | 0.664, top 5.0%, 2/30 |
| EA elites: further gain from hill climbing | +0.049 | +0.064 |
| Random search elites: f60 median, further gain from hill climbing | 0.644, +0.090 | 0.580, +0.154 |

![E19](../Python/EA/experiments/e19_maze_landscape/landscape.png)

- **The landscape is smooth.** Neighboring scores correlate at about 0.77. Only 0.4 to 0.5% of inputs are strict local
  optima, and hill climbing ends within 0.02 of the best input from about 60% of starting points.
- **Most EA elites still have better neighbors.** Hill climbing on the 60-seed estimate improves their scores by about
  0.05 to 0.06. This is consistent with single evaluations making it harder to identify better neighbors.
- Using only 30 seeds distorts the landscape: under f30 the symmetry 1 "best" is 22357, picked by noise, and the FDC
  centered on it is only −0.09.
- Hill climbing uses the same 60-seed estimate at each input. The search itself only sees single evaluations.

Records: [summary](../Python/EA/experiments/e19_maze_landscape/summary.json), [elite table](../Python/EA/experiments/e19_maze_landscape/elites.csv).
Requires the symmetry 8 enumeration on seeds 0 to 29:

```powershell
.\.cache\enumerate.exe -symmetry 8 -seed-range 0:30 -output runs/maze_enumeration_path32_symmetry8_seeds_0_29
uv run --locked python -m Python.EA.landscape --output runs/e19_maze_landscape
```

## 4 Re-evaluation under equal budgets

The paper's discussion suggests that evaluating each input a few more times may improve stability. This section fixes
the total budget at 1,000 WFC runs and compares spending it on new inputs with spending it on re-evaluation.

### E13 to E15 Fixed-count re-evaluation

In every generation each individual is generated once with each of k independent seeds, and the mean is its fitness;
k = 1, 2, 5, 10 correspond to 100, 50, 20, 10 generations. Everything else is as in E02 (Maze) and E04 (Zelda), with
symmetry 1. E13 and E14 are the searches; E15 computes held-out quality on generation seeds 0 to 29. "Overestimate" is the
elite's search score minus its held-out quality. k = 1 is E02 and E04.

| Domain | k | EA held-out median (IQR) | EA median overestimate | EA mean difference vs k=1 [95% interval] | Random held-out median | Random mean difference vs k=1 |
|---|---|---|---|---|---|---|
| Maze | 1 | 0.682 (0.665 to 0.694) | 0.240 | n/a | 0.644 | n/a |
| Maze | 2 | 0.703 (0.686 to 0.716) | 0.147 | +0.029 [+0.002, +0.062] | 0.696 | +0.071 [+0.018, +0.125] |
| Maze | 5 | 0.702 (0.675 to 0.714) | 0.076 | +0.033 [+0.009, +0.065] | 0.704 | +0.091 [+0.048, +0.141] |
| Maze | 10 | **0.713** (0.698 to 0.730) | 0.037 | **+0.046** [+0.021, +0.078] | **0.714** | **+0.107** [+0.066, +0.155] |
| Zelda | 1 | 0.661 (0.635 to 0.671) | 0.036 | n/a | 0.641 | n/a |
| Zelda | 2 | **0.664** (0.653 to 0.671) | 0.014 | +0.011 [−0.001, +0.026] | 0.631 | −0.008 [−0.015, −0.002] |
| Zelda | 5 | 0.647 (0.641 to 0.659) | 0.000 | −0.005 [−0.020, +0.010] | 0.630 | −0.010 [−0.015, −0.004] |
| Zelda | 10 | 0.634 (0.629 to 0.642) | 0.000 | −0.011 [−0.023, +0.003] | 0.628 | −0.012 [−0.017, −0.007] |

![E15](../Python/EA/experiments/e15_repeated_evaluation/final_quality.png)

- **Maze improves with re-evaluation.** The median EA score gap falls from 0.240 at k = 1 to 0.037 at k = 10. Mean
  held-out quality rises for both methods. Random search gains more and is close to EA at k = 5 and k = 10.
- **Zelda: no gain under symmetry 1.** Zelda's scoring noise is much smaller, so re-evaluation just means seeing fewer
  inputs. This conclusion depends on symmetry 1: tiled outputs make the score nearly deterministic (E17);
  for symmetry 8, see E23.

Records: `experiments/e13_maze_repeats{1,2,5,10}/`, `experiments/e14_zelda_repeats{1,2,5,10}/`, [E15 summary](../Python/EA/experiments/e15_repeated_evaluation/summary.json).

```powershell
foreach ($k in 1, 2, 5, 10) {
    .\.cache\ea.exe -domain maze -repeats $k -generations (100 / $k) -seed-range 0:30 -output "runs/go_e13_maze_repeats$k"
    .\.cache\ea.exe -domain zelda -repeats $k -generations (100 / $k) -seed-range 0:30 -output "runs/go_e14_zelda_repeats$k"
}
uv run --locked python -m Python.EA.compare_repeats --maze-prefix runs/go_e13_maze_repeats --zelda-prefix runs/go_e14_zelda_repeats --output runs/e15_repeated_evaluation
```

### E23 Fixed-count re-evaluation with symmetry 8

The equal-budget protocol of E13 to E15, switched to symmetry 8; elites are re-evaluated on generation seeds 0 to 29 and on
30 to 59 separately.

| Held-out median on seeds 30 to 59 | k=1 | k=2 | k=5 | k=10 |
|---|---:|---:|---:|---:|
| Maze EA | 0.663 | 0.668 | 0.695 | 0.696 |
| Maze random | 0.575 | 0.647 | 0.701 | 0.707 |
| Zelda EA | 0.666 | 0.671 | 0.656 | 0.641 |
| Zelda random | 0.629 | 0.642 | 0.637 | 0.629 |

- The Maze EA held-out mean difference relative to k=1 is about +0.057 at both k=5 and k=10, with intervals
  [0.021, 0.098] and [0.019, 0.098]; the two seed sets agree.
- Zelda EA at k=2 is 0.008 [0.001, 0.015] higher than at k=1 (on seeds 0 to 29 the interval contains zero); k=10 drops, as
  expected when the budget is fixed and the number of search generations shrinks with k.

Records: [Maze 0 to 29](../Python/EA/experiments/e23_maze_seeds_0_29/summary.json), [Maze 30 to 59](../Python/EA/experiments/e23_maze_seeds_30_59/summary.json),
[Zelda 0 to 29](../Python/EA/experiments/e23_zelda_seeds_0_29/summary.json), [Zelda 30 to 59](../Python/EA/experiments/e23_zelda_seeds_30_59/summary.json).

```powershell
foreach ($domain in 'maze', 'zelda') {
    foreach ($k in 1, 2, 5, 10) {
        .\.cache\ea.exe -domain $domain -symmetry 8 -repeats $k -generations (100 / $k) -seed-range 0:30 -output "runs/go_e23_${domain}_symmetry8_repeats$k"
    }
    uv run --locked python -m Python.EA.repeat_symmetry --domain $domain --output runs/e23_final_quality --go-scorer .cache/finalquality.exe --workers 2
}
```

### E27 Adaptive re-evaluation with racing

Fixed-count re-evaluation spends the same budget on every candidate. Both adaptive schemes use 50 generations, each
with 10 initial evaluations plus 10 extra evaluations:

- **Cumulative mean**: accumulates all scores per input; the extra evaluations go to the previous generation's elite
  (in the first generation, to the top candidate of the initial evaluations).
- **Racing**: each generation keeps the elite and up to two distinct high-scoring candidates and evaluates each once
  more, then allocates the remaining budget by `mean + sqrt(ln(20)/(2n))`, and finally selects the elite by sample mean.

720 elites (240 of them from the adaptive schemes) are re-evaluated on generation seeds 30 to 59.

| Domain | symmetry | Racing vs the fixed k with the highest mean | Mean difference | 95% interval |
|---|---:|---|---:|---:|
| Maze | 1 | k=10 | +0.0104 | [+0.0005, +0.0211] |
| Maze | 8 | k=5 | +0.0345 | [+0.0193, +0.0530] |
| Zelda | 1 | k=2 | +0.0090 | [−0.0008, +0.0190] |
| Zelda | 8 | k=2 | +0.0011 | [−0.0062, +0.0067] |

Maze racing has held-out medians of 0.721 and 0.723; the median gap between search score and held-out quality falls
from 0.242 and 0.276 at fixed k=1 to 0.009 and 0.006.
Both Zelda intervals in the table include zero. Each comparison uses the fixed scheme with the highest observed mean.

Records: [summary](../Python/EA/experiments/e27_adaptive_reevaluation/summary.json), [per-seed table](../Python/EA/experiments/e27_adaptive_reevaluation/per_seed.csv),
[quality distribution](../Python/EA/experiments/e27_adaptive_reevaluation/final_quality.png).

```powershell
foreach ($domain in 'maze', 'zelda') { foreach ($symmetry in 1, 8) {
    .\.cache\adaptive.exe -domain $domain -symmetry $symmetry -workers 3 -output "runs/e27_adaptive_${domain}_sym$symmetry"
} }
uv run --locked python -m Python.EA.compare_adaptive --output runs/e27_adaptive_reevaluation --workers 2 --go-scorer .cache/finalquality.exe
```

### E39 Re-evaluation and strict qualification rate

E27 raised the Maze mean score; E39 checks whether this turns into truly qualified levels. With the Maze settings of
E17, it compares single evaluation (100 generations), fixed five evaluations (20 generations) and racing
(50 generations) on new search seeds 4000 to 4029; each elite is re-evaluated 100 times on generation seeds 5000 to 5099. The
preregistered primary comparison is racing minus single evaluation, and the primary metric is an unrepaired level that
is a single connected region with a path of at least 32
([protocol](E38-E39-preregistration.md#e39-equal-budget-re-evaluation-for-maze)).

| Held-out (3,000 each) | Single-evaluation EA | Fixed five | Racing |
|---|---:|---:|---:|
| Single connected region | 1,700 (56.7%) | 2,304 (76.8%) | 2,544 (84.8%) |
| Single connected region and path ≥ 16 | 688 | 716 | 665 |
| Single connected region and path ≥ 24 | 20 | 12 | 14 |
| Single connected region and path ≥ 32 | 0 | 0 | 0 |
| Held-out mean score | 0.667 | 0.704 | 0.712 |

Racing raises the single-connected-region rate by 28.1 percentage points [17.0, 39.5] and the mean score by 0.045
[0.021, 0.071] relative to single evaluation. None of the 3,000 attempts per method met the strict rule, leaving all
30 paired differences of the primary comparison at zero.

Records: [summary](../Python/EA/experiments/e39_maze_reevaluation/summary.json), [per-elite table](../Python/EA/experiments/e39_maze_reevaluation/per_seed.csv).

```powershell
uv run --locked python -m Python.EA.maze_reevaluation --output runs/e39_maze_reevaluation --workers 4
```

### E45 Directly optimizing the Maze strict qualification rate

No E39 level met the strict rule. E45 compares the paper score, `I(qualified)` and
`0.9 × I(qualified) + 0.1 × paper score`. It averages five evaluations per candidate over 20 generations, for 1,000 WFC
calls per search. Each objective gets 60 new search seeds (13000 to 13059), and
each elite is re-evaluated on 200 independent generation seeds
([protocol](E44-E47-preregistration.md#e45-maze-qualification-rate-fitness)).

| Training objective | Single connected region | Single connected region and path ≥ 24 | Single connected region and path ≥ 32 | Held-out mean paper score |
|---|---:|---:|---:|---:|
| Paper score | 9,137 / 12,000 | 76 / 12,000 | 1 / 12,000 | 0.702 |
| Pure qualification rate | 724 / 12,000 | 13 / 12,000 | 0 / 12,000 | 0.212 |
| Mixed objective | 8,536 / 12,000 | 97 / 12,000 | 0 / 12,000 | 0.692 |

The two qualification-rate objectives never hit during training either: the pure qualification rate has a constant
fitness of zero, so the search has no direction; the mixed objective degenerates into the paper score times 0.1 (this
scaling also changes the number of mutated cells, which is set by the score standard deviation).
The primary comparison (mixed minus paper score) is −0.008 percentage points, Holm p=1.0, below the +1 percentage
point practical threshold. None of the 60 elites per qualification-based objective produces a strict pass. The one-sided
95% upper bound for an elite producing at least one strict pass in 200 attempts is 4.87%.

Records: [summary](../Python/EA/experiments/e45_maze_qualification/summary.json), [per-elite table](../Python/EA/experiments/e45_maze_qualification/per_seed.csv),
[E45 and E46 primary tests](../Python/EA/experiments/e45_e46_confirmation/comparisons.csv).

```powershell
uv run --locked python -m Python.EA.maze_qualification --output runs/e45_maze_qualification --workers 8
```

## 5 Global post-processing

WFC only guarantees valid local windows, while Zelda's "exactly one player, key and door, all reachable" and Maze's
"single connected region with a long enough path" are both global conditions.
This section processes the generated levels directly and compares how much value search keeps once post-processing is
added. All metrics are computed on generation seeds 30 to 59, for both symmetries.

### E20 Zelda repair and placement

- **Repairer** removes extra entities, adds missing ones and opens walls when needed. It chooses the fewest edits among
  the repairs it considers.
- **Repair in the score** (`zelda-repair` domain): a repair within 32 edits scores the repaired level minus 0.01 per
  edit. If the repair fails or exceeds that budget, the score is the original level's score minus 0.33.
- **Placement pipeline** (`zelda-placement` domain): WFC generates walls, floor and enemies. The placer adds one player,
  key and door in the same connected region. Successful placement changes three cells.

| Exemplar and pipeline | symmetry 1 | symmetry 8 |
|---|---:|---:|
| Standard-pipeline EA, statically solvable after at most 8 edited cells | 2.7% | 1.3% |
| Standard-pipeline EA, unlimited edited cells | 98.7% | 99.8% |
| Repair-in-score EA, at most 8 edited cells | 85.3% | 87.2% |
| Repair-in-score random search, at most 8 edited cells | 42.1% | 39.8% |
| Placement-pipeline EA | 97.9% | 99.9% |
| Placement pipeline, uniform random input | 94.2% | 95.1% |

![E20](../Python/EA/experiments/e20_zelda_global_processing/pass_rate.png)

- With unlimited edits, successful samples from the standard-pipeline EA need 41 and 34 edited cells (median); the 30
  elites from direct search all need more than 32 cells, median 79.
- The standard-pipeline EA levels hold a median of 14, 14 and 14.5 players, keys and doors with symmetry 1, and 12,
  11 and 12 with symmetry 8. Removing the extra entities is almost the whole repair: only 46 of 888 (symmetry 1) and
  36 of 898 (symmetry 8) successful repairs also add an entity or open a wall.
- With an 8-cell budget, the held-out mean score is about 0.664 for the standard-pipeline EA, 0.800 and 0.816 for the
  repair-in-score EA, and 0.892 and 0.901 for the placement-pipeline EA.
- In the EA groups with repair in the score or with post-generation placement, the median share of 2×2 windows outside
  the input pattern set is 2.7% with symmetry 1 and 3.6% with symmetry 8.

Records: [summary](../Python/EA/experiments/e20_zelda_global_processing/summary.json), [unlimited edits and each budget level](../Python/EA/experiments/e20_zelda_unlimited/summary.json).

```powershell
foreach ($s in 1, 8) {
    .\.cache\ea.exe -domain zelda-placement -symmetry $s -seed-range 0:30 -output "runs/go_e20_placement_symmetry$s"
    .\.cache\ea.exe -domain zelda-repair -symmetry $s -seed-range 0:30 -repair-cap 32 -repair-penalty 0.01 -output "runs/go_e20_repair_symmetry$s"
}
uv run --locked python -m Python.EA.global_processing zelda --output runs/e20_zelda_global_processing --workers 12
```

### E21 Maze connectivity repair

Share of raw levels that are a single connected region: uniform inputs 7.4 to 9.5%, random-search elites 28.6 to 34.6%, EA
elites 46.7 to 52.7%, enumeration top 100 about 87%, direct-search EA elites 100%.
The share that becomes connected by removing at most two walls is 85 to 94% for EA elites and 22 to 23% for uniform inputs.

Repair cannot make up the path, though: after wall removal the median path of EA elites is 16, and after wall filling
it is 14 to 15; when a path of at least 32 is required, the pass rate after repair is below 0.4% for every WFC group,
versus 16.7% for the direct-search EA elites.

Records: [summary](../Python/EA/experiments/e21_maze_repair/summary.json), [repair-budget curve](../Python/EA/experiments/e21_maze_repair/pass_rate.png),
[paths after repair](../Python/EA/experiments/e21_maze_repair_paths/summary.json).

```powershell
uv run --locked python -m Python.EA.global_processing maze --output runs/e21_maze_repair --workers 8
```

### E22 Generator reliability

Using the same per-level results as E20 and E21, each fixed input is treated as a generator: `p` is the fraction of 30
generations that pass, so one passing level takes `1/p` attempts on average.

- For Maze with only connectivity required, the median attempts of EA elites are 2.0 and 2.14, while 67 to 69% of uniform
  inputs fail all 30 generations; allowing two walls to be removed brings EA elites down to 1.0 and 1.07.
  With connectivity and a path of at least 32 required, every Maze EA elite has zero passes.
- For Zelda, 60% and 77% of standard EA elites have zero passes under an 8-cell repair budget; with repair in the
  score, every EA elite succeeds at least once, with median attempts of 1.03 and 1.0;
  the placement-pipeline EA is at 1.0, while 4 to 5% of uniform inputs still have zero passes.

Records: [summary](../Python/EA/experiments/e22_reliability/summary.json), [per-input pass rates](../Python/EA/experiments/e22_reliability/per_exemplar.csv). Run E20 and E21 first, then the replay:

```powershell
uv run --locked python -m Python.EA.global_replay --go .cache/globalcheck.exe --output runs/e20_e22_replay --workers 4
```

### E38 Zelda placer with four input sources

In E20, uniform random inputs with the placer are already 94 to 95% solvable, so the question becomes what extra search
adds. All four groups use the same placer and the same static-solvability check:
uniform input (each group fixes one random 4×4 terrain input), random search and EA (each selects one input with
1,000 WFC runs), and direct construction (each run randomly generates four rooms plus corridors, then places enemies).
Each method uses 30 groups, with 100 generation seeds per group shared across methods. Within each group we deduplicate
passing levels under rotation and reflection. We divide the sum of the group counts by total search and generation time
([protocol](E38-E39-preregistration.md#e38-zelda-evolutionary-search-and-entity-placement)).

| Method | Statically solvable / 3,000 | Distinct passing levels/s (with search) | Without search | Held-out mean score | Wall-layout diversity |
|---|---:|---:|---:|---:|---:|
| Uniform input | 2,884 (96.1%) | 435.8 | 435.8 | 0.768 | 0.306 |
| Random search | 2,998 (99.9%) | 40.1 | 496.1 | 0.877 | 0.451 |
| EA | 3,000 (100%) | 52.4 | 787.6 | 0.904 | 0.450 |
| Direct construction | 3,000 (100%) | 11,659 | 11,659 | 0.897 | 0.238 |

- Counting search, EA produces 12.3 [10.8, 13.8] more levels per second than random search and 383 fewer than uniform
  input, so it misses the preregistered joint superiority criterion.
- Given an already selected input, EA has the highest output rate and mean score of the three WFC groups. Direct
  construction is also 100% solvable and much faster, but its wall-layout diversity is only about half that of the WFC
  groups.
- Wall diversity: the mean pairwise Hamming distance ratio between the wall grids of passing levels after normalizing
  for rotation and mirroring. Static solvability checks only the player, key, door and the two path segments between
  them.

Records: [summary and paired intervals](../Python/EA/experiments/e38_zelda_placement_increment/summary.json), [per-group records](../Python/EA/experiments/e38_zelda_placement_increment/per_group.csv).

```powershell
uv run --locked python -m Python.EA.placement_increment --go-ea .cache/ea.exe --go-panel .cache/placementpanel.exe --output runs/e38_zelda_placement_increment
```

### E46 Zelda placement and racing

E46 applies the racing of E27 to the placement pipeline of E38 to see whether it raises the output rate under the same
budget. Single evaluation, fixed five evaluations and racing each search on 60 new search seeds (1,000 WFC runs each),
and each elite is deployed 100 times on paired held-out seeds; uniform input and direct construction serve as
descriptive references ([protocol](E44-E47-preregistration.md#e46-zelda-placement-and-racing)).

| Method | Statically solvable | Search / generation seconds | Distinct passing levels/s (with search) | Given the input | Wall-layout diversity | Median of the two path segments |
|---|---:|---:|---:|---:|---:|---:|
| Single evaluation + placement | 5,998 / 6,000 | 121.67 / 8.24 | 46.17 | 727.76 | 0.453 | 26 / 25 |
| Fixed five + placement | 5,999 / 6,000 | 129.88 / 9.34 | 43.09 | 642.20 | 0.454 | 26 / 25 |
| Racing + placement | 6,000 / 6,000 | 109.55 / 7.87 | 51.10 | 762.19 | 0.452 | 27 / 25 |
| Uniform input + placement | 5,756 / 6,000 | <0.01 / 13.94 | 412.81 | 412.81 | 0.300 | 19 / 17 |
| Direct construction | 6,000 / 6,000 | 0 / 0.47 | 12,709.59 | 12,709.59 | 0.239 | 23 / 17 |

In the full rerun, racing produces 6.39 more levels per second than single evaluation (59.98 against 53.59), an 11.9%
increase, which meets the prespecified 10% practical threshold; the one-sided test for a positive gain has
Holm-corrected p=0.00002. The archived run in the table gives 4.93 [2.59, 7.36], a 10.68% increase.
The gain comes mainly from shorter search time. Direct construction has the highest throughput, but all three EA groups
have larger wall diversity and path lengths.

Records: [summary](../Python/EA/experiments/e46_zelda_placement_racing/summary.json), [paired per-group data](../Python/EA/experiments/e46_zelda_placement_racing/per_group.csv),
[E45 and E46 primary tests](../Python/EA/experiments/e45_e46_confirmation/comparisons.csv), [full-rerun receipt](../Python/EA/experiments/full_rerun_receipt.json).

```powershell
uv run --locked python -m Python.EA.placement_racing --go-search .cache/e46search.exe --go-panel .cache/placementpanel.exe --output runs/e46_zelda_placement_racing
uv run --locked python -m Python.EA.study_inference confirmation --maze runs/e45_maze_qualification/per_seed.csv --zelda runs/e46_zelda_placement_racing/per_group.csv --output runs/e45_e46_confirmation
```

## 6 Representation, algorithm and scale

The paper's representation is "4×4 input + WFC". This section tests whether the EA's advantage comes from this
representation, and whether it holds with a different algorithm, input size and output size.

### E10 to E12 Direct level search and representation comparison

E10 and E11 search whole levels directly with the same scoring (Maze 8×8 binary, Zelda 16×16 with eight tile types), with no
WFC and no repair.
They use the same tournament, elitism and probability updates. Mutations target 1 to 5 candidate positions, regardless
of level size. The direct search score is deterministic, so no generation seeds are needed to rescore its elite.
E12 first introduced held-out quality: WFC elites are re-evaluated on generation seeds 0 to 29, and Maze elites are looked up
directly in the E08 and E09 enumeration tables.

| Condition | WFC EA held-out median | WFC random | Direct EA | Direct random | Best WFC input at fixed seeds |
|---|---:|---:|---:|---:|---:|
| Maze, periodic input | 0.682 | 0.644 | 0.953 | 0.805 | 0.764 (E08) |
| Maze, non-periodic input | 0.698 | 0.676 | 0.953 | 0.805 | 0.786 (E09) |
| Zelda | 0.661 | 0.641 | 0.619 | 0.599 | not enumerated |

- On Maze, direct search is clearly better, and it is not bounded by the ceiling of the 4×4 input space; on Zelda, WFC inputs
  are better. In both representations the EA beats its own random search.
- Search endpoints differ greatly from held-out quality: the median EA endpoint of E02 is 0.922 and 0.682 after
  re-evaluation; E04 goes from 0.693 to 0.661 (selection bias, see Section 3).
- Mean EA time for 1,000 evaluations: Maze WFC 95 ms, direct 13 ms; Zelda WFC 328 ms, direct 61 ms (Go).
- E16 re-checks this on generation seeds 30 to 59 with the same conclusion.

Records: [E10](../Python/EA/experiments/e10_direct_maze/summary.json), [E11](../Python/EA/experiments/e11_direct_zelda/summary.json),
[E12 summary](../Python/EA/experiments/e12_representation_comparison/summary.json), [per-seed table](../Python/EA/experiments/e12_representation_comparison/per_seed.csv),
[representative levels](../Python/EA/experiments/e12_representation_comparison/representative_levels.png).

E12 reads the E02 to E04 source directories rebuilt by E34, the E10/E11 outputs and the E08 and E09 enumeration tables;
`--go-root` holds Go versions of the same five searches, used only for the timings in the cost table.

```powershell
uv run --locked python -m Python.EA --representation direct --domain maze --seed-range 0 30 --output runs/e10_direct_maze
uv run --locked python -m Python.EA --representation direct --domain zelda --seed-range 0 30 --output runs/e11_direct_zelda
$go = 'runs/e12_go_timing'
.\.cache\ea.exe -seed-range 0:30 -output "$go/e02_maze_path32"
.\.cache\ea.exe -input-periodic=false -seed-range 0:30 -output "$go/e03_maze_path32_nonperiodic_input"
.\.cache\ea.exe -domain zelda -seed-range 0:30 -output "$go/e04_zelda"
.\.cache\ea.exe -representation direct -seed-range 0:30 -output "$go/e10_direct_maze"
.\.cache\ea.exe -representation direct -domain zelda -seed-range 0:30 -output "$go/e11_direct_zelda"
uv run --locked python -m Python.EA.compare_representations --go-root $go --output runs/e12_representation_comparison
```

### E24 Equal-budget algorithm comparison

Compares the paper's EA, random search, and the Benchmark authors' ES and GA on three representations of Maze and Zelda
(direct level, WFC symmetry 1, WFC symmetry 8).
ES uses μ+λ selection with 5% per-cell mutation; GA uses size-7 tournaments, uniform crossover (crossover rate 0.5), 5%
per-cell mutation and 10% elites.
Budgets are 1,000 evaluations with population 10 and 100, plus 10,000 with population 100, charged by actual scoring calls.
72 conditions and 2,160 searches in total; WFC elites are re-evaluated on generation seeds 30 to 59.

| Held-out mean of the best algorithm within each representation | Maze direct | Maze best WFC | Zelda direct | Zelda WFC symmetry 1 | Zelda WFC symmetry 8 |
|---|---:|---:|---:|---:|---:|
| Population 10, 1,000 evaluations | 0.973 | 0.677 | 0.648 | 0.654 | 0.661 |
| Population 100, 1,000 evaluations | 0.948 | 0.664 | 0.626 | 0.654 | 0.658 |
| Population 100, 10,000 evaluations | 1.000 | 0.693 | 0.685 | 0.650 | 0.666 |

- All 24 same-algorithm comparisons on Maze favor direct levels.
- On Zelda, WFC is better at the 1,000-evaluation budget (in 15 of 16 same-algorithm comparisons the interval favors WFC); at
  10,000, direct GA is highest (0.685), 0.056 and 0.033 above WFC GA at the same budget. But none of Zelda's 360 direct-level
  elites is statically solvable, including the high-scoring elites of direct GA.

Records: [summary](../Python/EA/experiments/e24_algorithm_comparison/summary.json), [search curves](../Python/EA/experiments/e24_algorithm_comparison/curves.png),
[held-out quality](../Python/EA/experiments/e24_algorithm_comparison/algorithms.png), [per-search table](../Python/EA/experiments/e24_algorithm_comparison/per_run.csv).

```powershell
uv run --locked python -m Python.EA.run_algorithms --workers 4
uv run --locked python -m Python.EA.compare_algorithms --output runs/e24_algorithm_comparison --go-scorer .cache/finalquality.exe --workers 4
```

### E25 Maze generation across sizes

Applies the E21 Maze inputs (uniform, random-search elites, EA elites, top 100 of the 8×8 enumeration) to 16×16 and 32×32
outputs with path targets 128 and 512 (half the area), on generation seeds 30 to 59. Direct EA runs 1,000 evaluations at each
target size, and is also compared with nearest-neighbor upscaling of the 8×8 direct elites.

| Held-out median | 8×8 | 16×16 | 32×32 |
|---|---:|---:|---:|
| WFC EA, symmetry 1 | 0.690 | 0.613 | 0.559 |
| WFC EA, symmetry 8 | 0.663 | 0.585 | 0.543 |
| WFC 8×8 enumeration top 100, symmetry 1 | 0.728 | 0.620 | 0.560 |
| WFC 8×8 enumeration top 100, symmetry 8 | 0.724 | 0.619 | 0.560 |
| Direct EA at target size | 0.953 | 0.746 | 0.520 |
| Nearest-neighbor upscaling of 8×8 direct elites | n/a | 0.715 | 0.604 |

- Full enumeration at 16×16: the rank correlation with 8×8 is 0.988 (symmetry 1) and 0.985 (symmetry 8); the top 100 share
  only 3 and 41 inputs.
- At 32×32, about 94 to 98% of the outputs from the 8×8 top 100 remain connected. The median input averages a longest path
  of only 61 to 62 steps across successful generations, against a target of 512. Neither WFC nor direct search produces
  a connected level meeting the path target at 16×16 or 32×32 in this test.
- Full enumeration at 32×32 is in E29.

Records: [summary](../Python/EA/experiments/e25_maze_cross_size/summary.json), [cross-size figure](../Python/EA/experiments/e25_maze_cross_size/cross_size.png),
[per-input table](../Python/EA/experiments/e25_maze_cross_size/per_exemplar.csv).

```powershell
foreach ($size in 16, 32) {
    .\.cache\ea.exe -domain maze -representation direct -size $size -method ea -seed-range 0:30 -output "runs/e25_direct_maze_size$size"
}
foreach ($symmetry in 1, 8) {
    .\.cache\enumerate.exe -size 16 -symmetry $symmetry -seed-range 30:60 -output "runs/e25_maze_size16_sym${symmetry}_seeds_30_59"
    foreach ($start in 15616, 32256, 48900, 60160) {
        .\.cache\enumerate.exe -size 32 -symmetry $symmetry -seed-range 30:35 -workers 2 -id-range "${start}:$($start + 256)" -output "runs/e25_runtime_size32_sym${symmetry}_${start}"
    }
}
uv run --locked python -m Python.EA.cross_size --go .cache/maze-panel.exe --output runs/e25_maze_cross_size --workers 4
```

If E29's 16×16 tables with the same configuration already exist, skip the 16×16 enumeration above and pass
`--size16-tables runs/e29_exhaustive`. The 32×32 ranking still uses the samples prespecified by E25.

### E29 Full enumeration at three sizes

For each symmetry, enumerates the 32×32 outputs of all 65,536 inputs on generation seeds 0 to 29 and 30 to 59 (7,864,320
generations across the four tables), and additionally records region counts and paths for 8×8 and 16×16 on seeds 30 to 59. The
transfer experiment selects all tied optima on the training seeds and measures them at the original and target sizes on the
held-out seeds.

- **Overall rankings transfer better than the top inputs.** On held-out seeds, the 8×8 and 32×32 rankings correlate at
  0.983 with symmetry 1 and 0.980 with symmetry 8. The top 100 share 0 and 6 inputs, respectively, and the top 10 share none.
  The two 8×8 training optima (22357, 56661) rank 13th and 29th on the 32×32 held-out set; the 32×32 training optima rank
  1,438th and 1,133rd when moved to 8×8.
- **Larger sizes are harder to connect.** On held-out seeds, the single connected region rate for symmetry 1 falls from 9.62% at 8×8 to 7.52% at 16×16
  and 6.77% at 32×32; symmetry 8 falls from 8.10% to 3.64% and 2.11%.
- **No qualified 32×32 long path appears on the tested seed panels.** The longest path in the four full tables is 186, short
  of a quarter of the area (256); at 16×16 no level reaches half the area either. At 8×8, only 24 and 1 levels are connected
  and reach the target under the two symmetries.

Records: [summary](../Python/EA/experiments/e29_maze_exhaustive_cross_size/summary.json), [optimal-input transfer](../Python/EA/experiments/e29_maze_exhaustive_cross_size/optimum_transfer.csv),
[pass-rate figure](../Python/EA/experiments/e29_maze_exhaustive_cross_size/qualification.png). A checkpoint is written every 4,096 inputs;
after an interruption, rerun with the same arguments to resume.

```powershell
foreach ($size in 32, 8, 16) {
    $starts = if ($size -eq 32) { @(0, 30) } else { @(30) }
    foreach ($sym in 1, 8) { foreach ($start in $starts) {
        $name = "size${size}_sym${sym}_seeds${start}_$($start + 29)"
        .\.cache\enumerate.exe -size $size -symmetry $sym -seed-range "${start}:$($start + 30)" -metrics -workers 10 -checkpoint-dir "runs/e29_exhaustive/checkpoints/$name" -output "runs/e29_exhaustive/$name"
    } }
}
uv run --locked python -m Python.EA.exhaustive_size --tables runs/e29_exhaustive --output runs/e29_maze_cross_size
```

### E30 Input size and pattern ablation

Maze and Zelda compare 4×4 and 6×6 inputs, patterns of size 2 and 3, and both symmetries. Each setting uses 30 EA and
30 random searches of 100 generations and 1,000 evaluations each. The 4×4 settings with N=2 reuse E02, E04 and E17.
For 6×6 inputs, EA also tests 2 to 11 candidate mutation positions. Evaluation uses generation seeds 30 to 59.

- **Maze.** All four EA held-out means with 6×6 inputs are below the corresponding 4×4 means. Under symmetry 1, the
  decreases are 0.065 for N=2 and 0.043 for N=3, with both intervals below zero.
  At 6×6 with symmetry 1, N=3 raises the mean by 0.035, but the connectivity rate falls from 35.7% to 18.7%.
- **Zelda.** N=3 raises the EA mean in all four comparisons at the same input size. For 6×6, the N=3 means are 0.676 and
  0.673. No N=3 group produces a statically solvable raw level. For 6×6 with symmetry 1, the pass rate after repair with
  at most eight edits falls from 9.2% with N=2 to zero with N=3.
- **Mutation size.** For 6×6 Zelda, the interval for using 2 to 11 mutation positions is below zero in three of the four
  comparisons with the default range.

Records: [summary](../Python/EA/experiments/e30_genotype_ablation/summary.json), [per-run table](../Python/EA/experiments/e30_genotype_ablation/per_run.csv),
[quality figure](../Python/EA/experiments/e30_genotype_ablation/quality.png).

```powershell
uv run --locked python -m Python.EA.genotype_ablation run --go-ea .cache/ea.exe --workers 2
uv run --locked python -m Python.EA.genotype_ablation compare --output runs/e30_genotype_ablation --go-scorer .cache/finalquality.exe --workers 2
```

### E26 Generation cost and amortization

After all batch experiments finished, timings were taken with a single Go process on the same machine (one warm-up, five
repetitions, file I/O excluded). For each fixed WFC input, the pass rate `p` over 30 generations and the per-attempt time `c`
give the per-level cost `S/N + c/p` of generating `N` qualified levels, where `S` is the cost of one search; every direct
level needs a new search.

- When Maze only requires connectivity, direct EA costs about 10.1 ms per level; the median break-even points of WFC EA
  elites are 9 and 10 levels (symmetry 1, 8), and 11 levels for symmetry 8 with wall removal.
  When a path of at least 32 is also required, the symmetry 8 wall-removal group has zero passes and no finite cost.
- For 100 statically solvable Zelda levels, EA with placement costs about 3.9 ms per level with symmetry 1 and 20.5 ms
  with symmetry 8. Direct search produces no qualifying level in this comparison.

Records: [summary](../Python/EA/experiments/e26_cost_amortization/summary.json), [cost table](../Python/EA/experiments/e26_cost_amortization/summary.csv),
[amortization curves](../Python/EA/experiments/e26_cost_amortization/amortization.png), [raw timings](../Python/EA/experiments/e26_cost_amortization/timings.jsonl).

```powershell
uv run --locked python -m Python.EA.cost --go .cache/cost.exe --go-scorer .cache/finalquality.exe --output runs/e26_cost_amortization --workers 4
```

## 7 Other domains

The paper uses Maze and Zelda to contrast "local structure" and "global constraints". This section applies the same search
to other Benchmark domains, with each domain's native scoring and pass criteria, to see at which step failures occur.

### E31 Four native Benchmark domains

EA, random search and direct EA each use 1,000 evaluations per run on search seeds 0 to 29. Binary and Sokoban use both WFC
symmetries. Lode Runner uses symmetry 1, and SMB compares two input sizes. WFC elites are re-evaluated on seeds 30 to 59
([protocol](E31-preregistration.md), `009570c`).
WFC generation uses Go; native scoring uses the Benchmark.

| Domain and condition | Native quality mean difference (EA − random) | Native pass-rate difference (percentage points) |
|---|---:|---:|
| Binary, symmetry 1 | +0.0019 [−0.0024, 0.0065] | −4.67 [−15.33, 5.89] |
| Binary, symmetry 8 | −0.0015 [−0.0049, 0.0022] | −0.67 [−3.33, 1.89] |
| Sokoban, symmetry 1 | +0.0058 [−0.0082, 0.0205] | +0.44 [−1.33, 2.33] |
| Sokoban, symmetry 8 | +0.0080 [−0.0017, 0.0182] | 0 [0, 0] |
| Lode Runner, 4×4 | −0.0023 [−0.0102, 0.0035] | 0 [0, 0] |
| SMB, 4×4 | +0.0625 [0.0294, 0.0964] | +0.44 [0, 1.33] |
| SMB, 6×6 supplementary | +0.0790 [0.0442, 0.1142] | 0 [0, 0] |

- **Binary**: the quality difference is below the prespecified 0.02 threshold; the EA has no advantage (see E32 for why).
- **Sokoban.** The bounded solver solves 1.89% of WFC EA levels at symmetry 1, 0.22% at symmetry 8 and 10% of direct EA
  levels. The native pass rates of the two WFC EA groups are 1.22% and 0%.
- **Lode Runner.** No level passes the diagnostic check for one player, at least six gold pieces and all gold reachable.
- **SMB.** The estimated 4×4 quality gain exceeds 0.02, but the corrected p value is 0.0504, above the 0.05 cutoff.
  The pass-rate gain is under 1 percentage point.
  Of the EA's 900 held-out levels, 16 enter simulation and 4 are completed; in the trial run 0/160 samples entered
  simulation, so a 6×6 comparison was added as preregistered, in which 2 levels enter simulation and 0 are completed.

Records: [summary](../Python/EA/experiments/e31_benchmark_domains/summary.json), [per-elite table](../Python/EA/experiments/e31_benchmark_domains/per_seed.csv),
[main matrix figure](../Python/EA/experiments/e31_benchmark_domains/native_comparison.png). After an interruption, rerun with the same
arguments to resume.

```powershell
uv run --locked python -m Python.EA.benchmark_domains --output runs/e31_benchmark_domains --go-generator .cache/wfc.exe --workers 2
```

### E32 Binary perfect-score saturation

Native qualification for 28×28 Binary requires exactly one walkable region and a path of at least 56
([protocol](E32-E33-preregistration.md), `648154d`).

**Single evaluations saturate early.** Replaying the 120 searches of E31:

| symmetry / method | Runs reaching a perfect score | Median generation of the first perfect score | Median distinct perfect-score inputs seen per run | Held-out pass rate |
|---|---:|---:|---:|---:|
| 1 / EA | 30 / 30 | 3 | 31 | 19.6% |
| 1 / random | 30 / 30 | 7 | 12.5 | 24.2% |
| 8 / EA | 30 / 30 | 7 | 9 | 5.4% |
| 8 / random | 25 / 30 | 15 | 2 | 6.1% |

Once a perfect score appears, later perfect-score inputs cannot replace the elite under the strict-improvement rule, so the
search effectively freezes selection at the first lucky perfect score.

**The representation contains reliable inputs.** For each symmetry, all 65,536 inputs were enumerated on seeds 0 to 29 and
30 to 59 (7,864,320 generations, about 64 minutes in Go).
Inputs selected by their pass count on the training seeds pass 27/30 (symmetry 1) and 9/30 (symmetry 8) on the held-out
seeds. The mean across all possible inputs is 1.3% and 0.2%, respectively.
The median pass rank of E31's elites in the full tables is about 2,000 to 2,500 and 910.

**Equal-budget re-evaluation.** The 28×28 comparison adds 180 searches at 1,000 evaluations each. The two smaller sizes
add another 300 searches at the same budget.

| symmetry / method | Single-evaluation pass rate | Fixed five | Racing |
|---|---:|---:|---:|
| 1 / EA | 19.6% | 42.1% | 45.6% |
| 1 / random | 24.2% | 39.1% | n/a |
| 8 / EA | 5.4% | 7.8% | 1.7% |
| 8 / random | 6.1% | 4.3% | n/a |

Under symmetry 1, racing is 26.0 percentage points [16.9, 35.2] above single-evaluation EA. Fixed five evaluations widen the
EA-minus-random pass-rate difference by 7.7 and 4.1 percentage points; both intervals contain zero, and neither is
significant after E44 correction. Under symmetry 8, racing raises the mean score, but 822 of 900 levels are connected with
too short a path, so the pass rate drops instead.

**Size.** On 14×14, 14×28 and 28×28 (native path targets 28, 42, 56), the EA-minus-random pass-rate difference does not grow
as size shrinks, contrary to the preregistered prediction; all direct EA failures come from multiple regions.

Records: [baseline replay](../Python/EA/experiments/e32_binary_audit/summary.json), [enumeration summary](../Python/EA/experiments/e32_native_binary_enumeration/summary.json),
[ranks of E31 elites in the full tables](../Python/EA/experiments/e32_native_binary_enumeration/e31_elite_ranks.csv), [re-evaluation and size](../Python/EA/experiments/e32_binary_search/summary.json).

```powershell
uv run --locked python -m Python.EA.binary_experiment audit --go-generator .cache/wfc.exe --workers 2
uv run --locked python -m Python.EA.native_binary run --enumerator .cache/enumerate.exe --workers 10 --output runs/e32_native_binary
uv run --locked python -m Python.EA.binary_experiment run --go-generator .cache/wfc.exe --workers 3
uv run --locked python -m Python.EA.native_binary compare --tables runs/e32_native_binary --output runs/e32_native_binary_analysis
```

### E33 SMB entry and completion diagnostics

Replays the 3,600 generations of E31's frozen elites on seeds 30 to 59 and checks each one against the four gates of the native
qualification criterion (empty-space ratio, pipes, row variation, floating enemies) and the simulator result.

| E31 condition | Levels produced / attempts | Empty-space failures | Pipe failures | Row-variation failures | Floating-enemy failures | Entered simulation | Completed |
|---|---:|---:|---:|---:|---:|---:|---:|
| 4×4 EA | 899 / 900 | 657 | 157 | 879 | 347 | 16 | 4 |
| 4×4 random | 900 / 900 | 894 | 190 | 900 | 490 | 0 | 0 |
| 6×6 EA | 897 / 900 | 803 | 277 | 895 | 501 | 2 | 0 |
| 6×6 random | 900 / 900 | 900 | 285 | 897 | 875 | 0 | 0 |
| Direct EA | 30 / 30 | 30 | 30 | 30 | 30 | 0 | 0 |

Of the 16 4×4 EA levels that entered simulation, 4 were completed (all from the same elite) and 11 fell out of the bottom
about 4 to 5 cells from the left edge of the level.

**Post-generation repair** (added after the preregistration commit): compares, in order, the original level, clearing only
the top four rows, and full repair (clearing the top, then deleting the last cell of each odd pipe run and the floating
enemies).

| E31 condition | Original entry / completion | Top cleared | Full repair | Mean cells changed by full repair |
|---|---:|---:|---:|---:|
| 4×4 EA | 16 / 4 | 40 / 9 | 43 / 9 | 128.9 |
| 4×4 random | 0 / 0 | 0 / 0 | 5 / 0 | 173.9 |
| 6×6 EA | 2 / 0 | 6 / 3 | 11 / 4 | 154.5 |

For 4×4 EA, clearing the top raises simulator entries from 16 to 40 (corrected p=0.0050) and completions from 4 to 9.
Fixing pipes and enemies adds three more entries (corrected p=0.1311) and no completions in that group.
After full repair, 856/899 4×4 EA levels still exceed the row-variation cap; this is the main remaining obstacle.

Records: [original-level summary](../Python/EA/experiments/e33_smb_diagnostic/baseline.json), [repair and paired intervals](../Python/EA/experiments/e33_smb_diagnostic/repair.json),
[per-elite table](../Python/EA/experiments/e33_smb_diagnostic/per_seed.csv), [failure and completion examples](../Python/EA/experiments/e33_smb_diagnostic/map_examples.png),
[before and after repair](../Python/EA/experiments/e33_smb_diagnostic/repair_examples.png).

```powershell
uv run --locked python -m Python.EA.smb_diagnostics --source runs/e31_benchmark_domains --go-generator .cache/wfc.exe --output runs/e33_smb_diagnostic --workers 1
uv run --locked python -m Python.EA.smb_diagnostics --output runs/e33_smb_diagnostic --repair --workers 1
```

### E47 SMB output-mask pilot

E33 repairs levels after generation. E47 constrains generation instead: a WFC output mask requires the top four rows to be
empty and the four cells at each end of the bottom row to be ground.
Each of the first ten 4×4 EA elites from E31 uses 20 new seeds in each arm. Both arms use the full E33 repair after
generation. See the [protocol](E44-E47-preregistration.md#e47-smb-output-mask-pilot).

| Metric | Original WFC + repair | Output mask + repair |
|---|---:|---:|
| WFC contradictions | 0 / 200 | 200 / 200 |
| Simulator entry | 12 / 200 | 0 / 200 |
| Completion | 1 / 200 | 0 / 200 |

All 200 masked generations hit a contradiction before the first collapse: nine elites have no 2×2 pattern whose bottom row
is two ground cells, and the remaining one has such a pattern but it cannot overlap itself horizontally, so none of the ten
inputs can form four consecutive ground cells. The constraint must match patterns already present in the exemplar. The
preregistered condition for a follow-up experiment was not met, so the experiment did not continue.

Records: [summary](../Python/EA/experiments/e47_smb_position_mask/summary.json), [per-generation records](../Python/EA/experiments/e47_smb_position_mask/per_level.csv),
[pattern catalog check](../Python/EA/experiments/e47_smb_position_mask/catalog_audit.json).

```powershell
uv run --locked python -m Python.EA.smb_position_mask --source runs/e31_benchmark_domains --output runs/e47_smb_position_mask
```

### E44 Multiple-comparison correction

E44 applies Holm correction within three families of directional tests on the E31, E32 and E33 data. There are 18 tests
in total, with the elite as the sampling unit. See the [protocol](E44-E47-preregistration.md#e44-historical-data-sensitivity-analysis).

- E31: three Sokoban tests pass the correction, all showing no meaningful EA gain: the EA's bounded solve rate is below
  10% under both symmetries, and its pass-rate gain over random search under symmetry 1 is below 5 percentage points.
  For the SMB quality difference exceeding 0.02, p=0.0504.
- E32: none of the four tests pass; the smallest p=0.1312.
- E33: entry gain of top clearing over the original level, p=0.0050; extra gain of full repair over top clearing, p=0.1311.

Records: [per-test results](../Python/EA/experiments/e44_statistical_audit/comparisons.csv), [summary](../Python/EA/experiments/e44_statistical_audit/summary.json).

```powershell
uv run --locked python -m Python.EA.study_inference historical --e31 runs/e31_benchmark_domains/result/per_seed.csv --e32 runs/e32_binary_search/study/per_run.csv --e33 runs/e33_smb_diagnostic/repair/per_seed.csv --output runs/e44_statistical_audit
```

## 8 Paper claims summary

### E37 Zelda open areas and narrow corridors

From its example levels, the paper describes the EA's Zelda outputs as more structured than random search's, with
recognizable rooms and corridors, but it does not measure this. E17's 30 EA and 30 random-search elites are fixed, each
generates on seeds 30 to 59, and the layout of the successful levels is measured:
the open-area ratio is the share of walkable cells that lie in any fully walkable 3×3 window, the narrow straight corridor
ratio is the share of walkable cells with exactly two opposite walkable neighbors, and comparisons are paired by search seed.

| Metric | EA mean | Random mean | EA − random (percentage points) |
|---|---:|---:|---:|
| Walkable density | 66.11% | 72.55% | −6.44 [−14.52, +1.07] |
| 3×3 open-area ratio | 34.10% | 44.07% | −9.97 [−24.45, +4.53] |
| Narrow straight corridor ratio | 18.42% | 17.31% | +1.10 [−2.58, +4.93] |
| Largest connected region share | 74.59% | 85.61% | −11.02 [−22.01, −0.97] |

The difference intervals for open areas and narrow corridors both contain zero, so the evidence does not support that the EA
produces more rooms or corridors; the largest connected region share of EA levels is in fact lower.

Records: [summary](../Python/EA/experiments/e37_zelda_geometry/summary.json), [per-elite table](../Python/EA/experiments/e37_zelda_geometry/per_seed.csv).

```powershell
uv run --locked python -m Python.EA.zelda_geometry --go-wfc .cache/wfc.exe --output runs/e37_zelda_geometry
```

### E41 Robustness of the claims across settings

Existing records are summarized under the preregistered criteria ([protocol](E40-E43-preregistration.md)) across
8 settings: the four WFC settings of E34, the two periodic-output settings of E28, and the default and frozen rules of the
E36 confirmation stage (100 runs each). ✓ means the criterion is met; the number after the mark is the EA − random held-out
mean difference or the corresponding metric.

| Claim | s1 periodic | s1 non-periodic | s8 periodic | s8 non-periodic | s1 periodic output | s8 periodic output | E36 default | E36 frozen |
|---|---|---|---|---|---|---|---|---|
| Maze EA beats random | ✓ +0.075 | ✗ +0.024 | ✓ +0.070 | ✓ +0.095 | ✗ +0.038 | ✓ +0.055 | ✓ +0.092 | ✓ +0.077 |
| Zelda EA beats random | ✓ +0.017 | ✓ +0.114 | ✓ +0.032 | ✓ +0.053 | ✓ +0.020 | ✓ +0.057 | ✓ +0.025 | ✓ +0.030 |
| Maze advantage larger than Zelda's | ✓ +0.058 | ✗ −0.089 | direction +0.038 | direction +0.043 | direction +0.018 | ✗ −0.002 | ✓ +0.067 | ✓ +0.048 |
| EA single connected region rate above random | ✓ | ✗ | ✓ | ✓ | ✓ | ✗ | ✓ | ✓ |
| EA single connected region rate | 52.7% | 40.8% | 46.7% | 51.4% | 52.7% | 41.2% | 48.7% | 43.6% |
| Maze random-search overestimate | 0.306 | 0.222 | 0.329 | 0.349 | 0.270 | 0.336 | 0.350 | 0.350 |
| Maze EA overestimate | 0.259 | 0.218 | 0.286 | 0.274 | 0.261 | 0.297 | 0.280 | 0.291 |
| Zelda EA statically solvable rate | 0.1% | 9.0% | 0.0% | 0.0% | 0.4% | 0.0% | 0.0% | 0.0% |

"direction" means the point estimate has the right sign but the interval contains zero.

- **Holds in all eight settings.** Zelda EA beats random search on held-out scores. Maze search scores overestimate
  held-out quality by 0.22 to 0.35.
- **Holds partly**: on Maze, the EA beating random search is not significant under symmetry 1 with non-periodic input or
  with periodic output. For "Zelda's advantage is smaller than Maze's", most intervals contain zero with 30 runs per group;
  the 100 runs of E36 give +0.067 [+0.038, +0.097] and +0.048 [+0.021, +0.075]. The scores mean different things in the two
  domains, so this comparison has limited meaning in itself.
- **Does not hold**: the EA's Maze single connected region rate never reaches the 90% that "stable" requires in any setting;
  the highest is 52.7%.
- **Separate tests at two symmetries.** Maze racing beats single evaluation by +0.048 and +0.092 on held-out mean score
  (E27). Zelda placement yields static solve rates of 97.9% and 99.9% for EA inputs (E20).

Records: [summary](../Python/EA/experiments/e41_robustness/summary.json), [per-claim table](../Python/EA/experiments/e41_robustness/claims.csv).

```powershell
uv run --locked python -m Python.EA.robustness --source-dir runs --e36-dir runs/e36_mutation_sweep/confirm --output runs/e41_robustness
```
