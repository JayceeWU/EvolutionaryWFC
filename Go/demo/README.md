# Live lab

## Run a search

Choose Maze or Zelda and click **Run**. You can use a preset or choose your own settings, then play or step through
the generations as they finish. **Final check** jumps to the last generation and shows how the selected input performs
on seeds 30 to 59. Runs with matching settings also show reference curves and, for Maze, the input's exhaustive rank.

The defaults follow E17: symmetry 8, periodic input, non-periodic output. Evaluating once per input for 100 generations,
the mean of 10 per input for 10 generations and racing for 50 generations each use 1,000 WFC calls.
Both re-evaluation modes use the standard pipeline. Racing runs only with EA and without locks.
The tiles available for locking vary with the domain and pipeline. The repair pipeline subtracts 0.01 per edited cell;
when the repair needs more than 32 cells or fails, the score is the original level's score minus 0.33.

Space plays or pauses. Arrow keys step, and Home and End jump to the first and last generation. **Cancel** stops the
search and keeps completed generations viewable. **Copy run link** shares the displayed run's settings and generation.
An existing matching run reopens without recomputing. In a new tab, click **Run** to reproduce the search and jump to the
linked generation. With reduced motion on, playback is manual by default.

## Build and run locally

Requires Go 1.24 or later. The build outputs `ewfc.wasm` and `wasm_exec.js` are not tracked by Git; rebuild them on first
use and after changing Go code.

PowerShell (in `EWFC/Go`):

```powershell
$env:GOOS="js"; $env:GOARCH="wasm"; go build -o demo/web/ewfc.wasm ./cmd/demo; Remove-Item Env:GOOS, Env:GOARCH
Copy-Item "$(go env GOROOT)/lib/wasm/wasm_exec.js" demo/web/
python -m http.server 8000 --bind 127.0.0.1 --directory demo/web
```

Bash (in `EWFC/Go`):

```bash
GOOS=js GOARCH=wasm go build -o demo/web/ewfc.wasm ./cmd/demo
cp "$(go env GOROOT)/lib/wasm/wasm_exec.js" demo/web/
python -m http.server 8000 --bind 127.0.0.1 --directory demo/web
```

Open http://127.0.0.1:8000/ in a browser. `wasm_exec.js` must come from the same Go version that built `ewfc.wasm`. For
example, `http://127.0.0.1:8000/#domain=zelda&method=both&setting=1/wrap&seed=2&gens=100&gen=99` prepares the Zelda
comparison under symmetry 1 and seeks to generation 99 after the run starts.

## Reference data and engine

The checked-in `web/reference.js` supplies the lab's comparison curves, held-out distributions and Maze ranks. To
regenerate it, first produce the eight E34 search groups and four Maze enumerations on generation seeds 30 to 59 in
`runs/` using the commands for [E34](../../Python/EA/EXPERIMENTS.md#e34-non-periodic-input-and-symmetry-8) and
[E08 and E09](../../Python/EA/EXPERIMENTS.md#e08-and-e09-maze-enumeration). Then run
`uv run --locked python -m Python.EA.demo_reference` from the repository root.

A program calling `ewfcRun(paramsJSON[, onGeneration])` can pass `symmetry` (default 8), `input_periodic` (default true),
`evaluation: "single" | "repeat" | "racing"` and `repeats` (2 to 20 for repeat; racing makes 20 calls per generation),
`pipeline: "standard" | "repair" | "placement"` (the last two for Zelda only) and
`locked_tiles: [{"row": 0, "col": 1, "tile": 1}]`. Rows and columns count from 0. When `onGeneration` is passed, each
generation's record is passed to it as a JSON string as the generation completes, and the returned run does not repeat
those generations. The final result's `final.qualifications` gives `connected` and `path_32` for Maze or `solvable` for
Zelda.

## Tests

`go test ./demo` checks that the demo's per-generation records and final elites are identical to `ea.Run`, and uses the
per-seed archives of E34 and E27 to check the endpoints and held-out quality under the four WFC settings, as well as the
mean-of-10 and racing results.

From the repository root, `node Go/demo/test_lab.cjs` checks draft settings, saved links, explicit runs and cancellation.
