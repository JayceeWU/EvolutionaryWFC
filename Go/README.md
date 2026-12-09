# Go implementation

A port of the Python implementation for large experiment batches, Maze enumeration and the browser demo. Golden tests
check that Go and Python produce the same levels, scores and search records for the same inputs, settings and seeds.
The WFC port keeps the original [MIT license](wfc/LICENSE).

## Running

Requires Go 1.24 or later and no third-party dependencies. In `Go/`:

```powershell
go test ./...
go run ./cmd/ea -domain zelda -symmetry 8 -seed-range 0:30 -output ../runs/go_zelda_example
go run ./cmd/enumerate -seed-range 30:60 -output ../runs/go_maze_enumeration_example
```

Use a new output directory for each run. The Go flags use `-seed-range START:STOP` (STOP excluded),
`-input-periodic=false` to disable wrapping, a negative `-max-steps` for no limit, and `-enemy-range LOW:HIGH`.
See each command's `-help` for other options. The EA writes `<method>/seed_N/run.json` in the Python format,
`best_output.json` when generation succeeds, and a `summary.json` with method-level results.

| Command | Purpose |
|---|---|
| `cmd/ea` | EA and random search on Maze and Zelda, with WFC input or direct levels |
| `cmd/enumerate` | Enumerates all 65,536 4×4 Maze inputs (E08, E09, E16, E19, E25, E29, E32); `-metrics` also saves region counts and paths, and `-checkpoint-dir` allows resuming |
| `cmd/finalquality` | Batch re-evaluation of frozen elites on fixed generation seeds; the Python analysis scripts compute held-out quality through it |
| `cmd/adaptive` | Cumulative-mean and racing adaptive re-evaluation (E27) |
| `cmd/baselines` | The Benchmark authors' ES and GA (E24) |
| `cmd/globalcheck` | Replay of Zelda repair and placement and of Maze wall removal and wall filling (E20 to E22) |
| `cmd/maze-panel` | Cross-size Maze panel evaluation (E25) |
| `cmd/cost` | Same-machine timing (E26) |
| `cmd/placementpanel`, `cmd/e46search` | Zelda placer deployment and racing search (E38, E46) |
| `cmd/mazequalification` | Maze search with three objectives (E45) |
| `cmd/wfc` | Batch WFC generator in `-stream` mode, reading requests line by line from stdin (E31 to E33, E37) |
| `cmd/demo` | WebAssembly entry point of the browser demo, see [demo/README.md](demo/README.md) |

Except for `cmd/ea` and `cmd/enumerate`, these commands are usually built and called by the Python experiment scripts;
the full commands are in the [experiment log](../Python/EA/EXPERIMENTS.md).

`cmd/enumerate` writes three files. `scores.csv` has one row per input: ID, 16-bit string, rank, translation-equivalence
class, `mean` (`np.mean`), `std` (ddof=0), `total`, success rate, failed seeds and the raw score of each seed, with floats
in their shortest round-trip form. `summary.json` records the configuration, the inputs tied for first, the top K, the
distribution and the timing. `best_outputs.json` stores the levels of the inputs tied for first under each seed. The most
significant bit of the ID is cell (0,0), that is, `format(id, "016b")` read row by row.
Inputs are ranked by `total` (the exact sum of the 30 scores, equal to Python's `math.fsum`) from high to low, and exactly
equal totals tie; see [E08 and E09](../Python/EA/EXPERIMENTS.md#e08-and-e09-maze-enumeration).

## Go API

```go
sample := [][]int{{0, 0, 0, 0}, {0, 1, 1, 0}, {0, 1, 0, 0}, {0, 1, 1, 1}}
res, err := wfc.Generate(sample, 8, 8, 42, wfc.DefaultConfig())                                   // generate once
maze, err := evaluation.EvaluateMaze(sample, 0, wfc.DefaultConfig(), evaluation.PathTarget, evaluation.MazeSize)
zelda, err := evaluation.EvaluateZelda(zeldaSample, 0, wfc.DefaultConfig(), evaluation.ZeldaTiles,
	evaluation.EnemyRange, evaluation.ZeldaPathTarget)
domain, err := ea.MazeDomain(32)
run, err := ea.Run("ea", domain, 0, ea.DefaultConfig())                                          // or "random"
```

| Package | Contents |
|---|---|
| `numpy` | NumPy-compatible SeedSequence, PCG64, `random`, `integers`, `choice` and pairwise sum/mean/std |
| `wfc` | `Generate(sample, height, width, seed, cfg)` generates exactly once; `DefaultConfig()` equals Python's `Config()` |
| `evaluation` | The Benchmark's region, path and distance metrics and `RangeReward`; `EvaluateMaze`, `ScoreMaze`, `EvaluateZelda`, `ScoreZelda` |
| `ea` | EA and random search with the same rules as Python: WFC input, direct level, rectangular input, multiple evaluations, adaptive re-evaluation, ES/GA, global post-processing domains |
| `enumerate` | Enumeration IDs, translation-equivalence classes, parallel evaluation (results independent of the thread count) and ranking |
| `globalfix` | Zelda repair and entity placement, Maze wall removal and wall filling |
| `demo` | Per-generation records for the browser demo |
| `internal/cli` | Shared command-line JSON output, seed-range parsing and `np.quantile` |

## Consistency with Python

Golden tests use reference data and generators in `testdata/`. After changing the corresponding Python code,
regenerate the data from the repository root, for example with `uv run --locked python Go/ea/testdata/make_golden.py`,
then update the Go code to match.

Complete run directories are compared with a Python tool:

```powershell
uv run --locked python -m Python.EA.compare_runs --python runs/e04_zelda --go runs/go_e04_zelda --output runs/e04_parity
```

It requires the configuration, per-generation records, best input, WFC seeds, scoring metrics and levels of both sides to
match exactly (ignoring timing fields), allows summary floats to differ by up to `1e-12`, and exits with a nonzero code
when anything differs.

To be bit-exact, Go replicates these NumPy details:

- A PCG64 32-bit draw takes the low half of a 64-bit output and caches the high half for the next 32-bit draw; `random()`
  and 64-bit draws leave this cache alone.
- `integers` uses Lemire's method, with 32-bit draws when the range fits in 32 bits (such as `choice(tiles)`) and 64-bit
  draws otherwise (such as `integers(2**63)`).
- `choice` without replacement first samples with Floyd's algorithm, then shuffles with Fisher-Yates. `choice(p=...)` uses
  cumsum, division by the last element and `searchsorted(side="right")`.
- `sum`, `mean` and `std` use the pairwise summation order of `add.reduce` (8 accumulators).
- Explicit type conversions stop the compiler from fusing operations into FMA (Go fuses them by default on arm64).

`log` is computed by each language's math library. The reference data match value for value on Windows and Linux; on a
new platform, running `go test ./...` reveals any last-digit differences.

See [E26](../Python/EA/EXPERIMENTS.md#e26-generation-cost-and-amortization) for the timing protocol, results and rerun
command.
