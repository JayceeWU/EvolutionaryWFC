# Live lab

The [GitHub Pages demo](https://jayceewu.github.io/EvolutionaryWFC/) runs entirely in the browser. The **Deploy Live
Lab** workflow tests the UI, builds the WebAssembly files and publishes the static site. For a new Pages setup,
select **GitHub Actions** under the repository's **Settings → Pages → Source**.

## Choose an experiment

The sidebar lists five fixed cases from the report. Cases 1–4 run live searches, and their search seed is editable.

| Case | What it shows |
| --- | --- |
| 1. Maze EA vs. Random | Runs both methods for Figure 1 in 8×8 Maze. The default seed is 25. |
| 2. Zelda EA vs. Random | Runs both methods for Figure 1 in 16×16 Zelda. The default seed is 7. |
| 3. Maze Re-evaluation | Reruns one Table 1 (E39) search seed: three EA scoring strategies at 1,000 WFC calls each. |
| 4. Zelda Placement | Reruns one Table 2 (E38) search seed: EA and random search with player, key and door placement. |
| 5. Search Representation | Replays Table 3 (E24) for four algorithms and three representations in both domains. |

**Cases 1–2.** The two methods share one search seed and the fixed [E17 settings](../../doc/EXPERIMENTS.md#e17-main-reproduction-with-symmetry-8).
Each method evaluates 10 candidates once per generation for 100 generations, using WFC symmetry 8 with periodic input
and non-periodic output. Click **Play** to start. The chart distinguishes this run from the saved 30-run reference
statistics and the original paper's traces. **Final check** shows performance on held-out seeds 30–59.

**Pause** freezes the displayed generation while the search and held-out evaluation continue. **Play** resumes the
display without starting another search. Once a run finishes, change the seed and click **Play** for a new search.
Space plays or pauses, arrow keys step, and Home and End jump to the first and last generation.

**Cases 3–4.** These run like Cases 1–2 on one of the report's 30 search seeds (4000–4029 for Case 3, 4100–4129 for
Case 4). Case 3 plays its three searches on one axis of WFC calls: single evaluation runs 100 generations, fixed five
scores each input five times for 20 generations, and racing re-scores the leading inputs for 50 generations. Case 4
runs the EA and random search as in Case 2, placing a player, key and door in every level before scoring it.

When playback reaches the end, **Final check** shows the 100 levels each best input generates on the report's held-out
seeds, marking the levels that count toward the selected table row. The table below lists that row for all 30 search
seeds from `replays/e39.json` or `replays/e38.json`; its last column is the report's number. A tick marks the cells
of this seed that the live run reproduced. Click a seed in the table header to open it. Case 4's table adds the
recorded No search arm, one random input per seed, and labels random search as outside Table 2. Table 2's time per
distinct solvable level is quoted from the report machine.

**Case 5.** Pick Maze or Zelda and one representation to see four algorithms' best maps side by side. The gallery opens
at 100 evaluations on search seed 0. **Final maps** jumps to 1,000, and WFC replays also show the 30 matched held-out
generation seeds. Click a map to pause and enlarge it. The Table 3 mean under each card covers 30 search seeds, not just
the example shown above. The gallery only reads the recording and never starts a live search.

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

Open http://127.0.0.1:8000/ in a browser. `wasm_exec.js` must come from the same Go version that built `ewfc.wasm`.
All five cases work from the static files and do not require an API server.

Share a case with `#case=maze`, `#case=zelda`, `#case=e39`, `#case=e38`, or `#case=e24`. For Cases 1–4, a link can also
set the seed and the playback position, such as `#case=maze&seed=25&gen=99` or `#case=e39&seed=4007`. Click **Play** to
reproduce the search and jump to the linked position. The interface counts from 1, while `gen=99` is the zero-based index
of the last of the 100 playback steps.
Legacy links are accepted only when their settings match one of the fixed live comparisons.

## Reference data and engine

The comparison chart uses curves from the checked-in `web/reference.js`. To
regenerate it, first produce the eight E34 search groups and four Maze enumerations on generation seeds 30 to 59 in
`runs/` using the commands for [E34](../../doc/EXPERIMENTS.md#e34-non-periodic-input-and-symmetry-8) and
[E08 and E09](../../doc/EXPERIMENTS.md#e08-and-e09-maze-enumeration). Then run
`uv run --locked python -m Python.EA.demo_reference` from the repository root.

To record the report-table data of Cases 3–5 locally, run from the repository root:

```sh
go -C Go run ./cmd/demoreplay -output demo/web/replays
```

The command reruns 90 E39 searches, 90 E38 seed groups (30 random inputs, 30 random searches and 30 EA searches), and
720 E24 searches.
It writes one versioned recording per case in fixed seed order. Optionally pass `-case e39`, `-case e38`, or `-case e24`
to regenerate one case, or `-workers N` to set the native worker count. No new WASM build is needed for these cases.
With an existing E24 recording, add `-case e24 -refresh-e24-details` to record just the 24 seed-0 examples while
preserving all archived summary scores.
The older `web/case-data.json` snapshot is a reference for checking the recording against the historical tables, not a
playback source. Regenerate it with `python Python/EA/demo_case_data.py` from the repository root.

A program calling `ewfcRun(paramsJSON[, onGeneration])` can pass `symmetry` (default 8), `input_periodic` (default true),
`evaluation: "single" | "repeat" | "racing"` and `repeats` (2 to 20 for repeat; racing makes 20 calls per generation),
`pipeline: "standard" | "repair" | "placement"` (the last two for Zelda only), and `holdout_start` with `holdout` (up to
200) to move the final check from seeds 30–59. When `onGeneration` is passed, each generation's record is passed to it
as a JSON string as the generation completes, and the returned run does not repeat those generations. The final result's
`final.levels` lists every held-out level with its seed and score, plus `connected` and `path` for Maze or `solvable` for
Zelda; `final.qualifications` counts `connected`, `path_16` and `path_32` for Maze or `solvable` for Zelda.

## Tests

`go test ./demo` checks that the demo's per-generation records and final elites are identical to `ea.Run`, and uses the
per-seed archives of E34 and E27 to check the endpoints and held-out quality under the four WFC settings, as well as the
mean-of-10 and racing results. The E39 test compares the new held-out counts against the reported experiment, and a
live-case test checks that the Case 3 and 4 searches reproduce the recorded elites and held-out counts.

From the repository root, `node Go/demo/test_lab.cjs` checks case navigation, saved links, live runs, the
Case 3–4 final check and tables, and the Case 5 replay.
