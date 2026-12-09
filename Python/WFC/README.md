# Python Overlapping WFC

Turns integer tile inputs into WFC outputs for the EA and the scoring modules. The implementation follows Maxim Gumin's
[WaveFunctionCollapse](https://github.com/mxgmn/WaveFunctionCollapse) (`Model.cs`, `OverlappingModel.cs`), and the
LICENSE in this directory keeps its MIT license and copyright notice.

## Running

From the repository root:

```powershell
uv run --locked python -m Python.WFC --preset maze --seed 0 --output runs/maze_single
uv run --locked python -m Python.WFC --preset zelda --seed-range 0 30 --output runs/zelda_batch
uv run --locked python -m Python.WFC --sample Python/WFC/examples/maze.json --height 5 --width 9 --seed 42 --symmetry 8 --output runs/custom
```

`--seed-range START STOP` excludes STOP, the output directory must not exist, and `--help` lists all parameters.
Inputs can be 2D integer JSON, NPY or PNG. A PNG's RGB colors are numbered as tile IDs in order of first appearance,
scanning row by row, and `palette.json` is saved; integer inputs keep their original IDs. The example JSON files are
local test inputs.

Output: a shared `input.npy/png` and `palette.json`; each `seed_N/result.json` stores the status and parameters, plus
`output.npy/json/png` on success; `summary.json` summarizes the success rate and timing.

## Python API

```python
from Python.WFC import Config, generate

sample = [[0, 0, 0, 0], [0, 1, 1, 0], [0, 1, 0, 0], [0, 1, 1, 1]]
result = generate(sample, output_shape=(8, 8), seed=42, config=Config(symmetry=8))
if result.status == "success":
    level = result.grid  # NumPy integer array, level[y, x]
print(result.metadata())
```

| Setting | Default | Meaning |
|---|---|---|
| pattern_size | 2 | N×N overlapping window |
| input_periodic | True | Periodic input when extracting patterns |
| output_periodic | False | Non-periodic output borders |
| symmetry | 1 | 1 to 8, adds rotations and reflections in the original's order; our main reproduction uses 8 (decision D4 in the EA experiment log) |
| max_steps | None | Maximum number of collapses |

The status is `success`, `contradiction` or `step_limit`; on failure `grid` is None. Each call uses its own NumPy
Generator, so the same input, configuration and seed give the same result. There is no backtracking, implicit retry or
patching; `output_mask` can restrict the allowed tiles of given output cells (E47).

## Algorithm

- Scan the input row by row, deduplicate exactly to get the patterns, accumulate weights by occurrence count, and compute
  the four-direction compatibility from the overlapping content.
- Pick cells by the original's weighted Shannon entropy `log(sum(w)) - sum(w*log(w))/sum(w)`, with a little random noise
  to break ties; sample a pattern by the weights of the remaining patterns.
- Propagate with a ban stack and four-direction support counts; initialization excludes patterns that lack required
  neighbor support.
- For non-periodic output, solve only the `(H-N+1)×(W-N+1)` valid origins, then fill the H×W output with the edge
  patterns.

See the [reproduction settings](../../doc/EXPERIMENTS.md#inferred-settings) and [evaluation
module](../evaluation/README.md) for tile IDs and failure scoring.
