# Live lab

## Choose an experiment

The sidebar lists five fixed cases from the report. Only the search seed in Case 1 or 2 is editable.

| Case | What it shows |
| --- | --- |
| 1. Maze EA vs. Random | Runs both methods for Figure 1 in 8×8 Maze. The default seed is 25. |
| 2. Zelda EA vs. Random | Runs both methods for Figure 1 in 16×16 Zelda. The default seed is 7. |
| 3. Maze Re-evaluation | Replays Table 1 (E39), from search scores at equal WFC budgets to maps on held-out seeds. |
| 4. Zelda Placement | Replays Table 2 (E38), from random or EA-selected inputs through WFC and entity placement. |
| 5. Search Representation | Replays Table 3 (E24) for four algorithms and three representations in both domains. |

**Cases 1–2.** The two methods share one search seed and the fixed [E17 settings](../../doc/EXPERIMENTS.md#e17-main-reproduction-with-symmetry-8).
Each method evaluates 10 candidates once per generation for 100 generations, using WFC symmetry 8 with periodic input
and non-periodic output. Click **Play** to start. The chart distinguishes this run from the saved 30-run reference
statistics and the original paper's traces. **Final check** shows performance on held-out seeds 30–59.

**Pause** freezes the displayed generation while the search and held-out evaluation continue. **Play** resumes the
display without starting another search. Once a run finishes, change the seed and click **Play** for a new search.
Space plays or pauses, arrow keys step, and Home and End jump to the first and last generation.

**Cases 3–5.** Click **Play** to see the recorded search checkpoints and sampled maps from the first fixed seed in each
condition. The results below then accumulate from all 30 seed runs per condition. Pause, single-step or drag the timeline
at any time. Switching cases pauses replay and preserves the cursor until you reload. These cases fetch JSON only.
Table 2's time per distinct solvable level is labeled separately as the measurement from the original report machine.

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

Share a case with `#case=maze`, `#case=zelda`, `#case=e39`, `#case=e38`, or `#case=e24`. For live cases, a link can also
set the seed and the generation, such as `#case=maze&seed=25&gen=99`. Click **Play** to reproduce the search and jump to
the linked generation. The interface counts from 1, while `gen=99` is the zero-based index of the 100th generation.
Legacy links are accepted only when their settings match one of the fixed live comparisons.

## Reference data and engine

The comparison chart uses curves from the checked-in `web/reference.js`. To
regenerate it, first produce the eight E34 search groups and four Maze enumerations on generation seeds 30 to 59 in
`runs/` using the commands for [E34](../../doc/EXPERIMENTS.md#e34-non-periodic-input-and-symmetry-8) and
[E08 and E09](../../doc/EXPERIMENTS.md#e08-and-e09-maze-enumeration). Then run
`uv run --locked python -m Python.EA.demo_reference` from the repository root.

To record all report-table replays locally, run from the repository root:

```sh
go -C Go run ./cmd/demoreplay -output demo/web/replays
```

The command reruns 90 E39 searches, 60 E38 seed groups (30 EA searches and 30 random inputs), and 720 E24 searches.
It writes one versioned recording per case in fixed seed order. Optionally pass `-case e39`, `-case e38`, or `-case e24`
to regenerate one case, or `-workers N` to set the native worker count. No new WASM build is needed for these cases.
The older `web/case-data.json` snapshot is a reference for checking the recording against the historical tables, not a
playback source. Regenerate it with `python Python/EA/demo_case_data.py` from the repository root.

A program calling `ewfcRun(paramsJSON[, onGeneration])` can pass `symmetry` (default 8), `input_periodic` (default true),
`evaluation: "single" | "repeat" | "racing"` and `repeats` (2 to 20 for repeat; racing makes 20 calls per generation),
`pipeline: "standard" | "repair" | "placement"` (the last two for Zelda only). When `onGeneration` is passed, each
generation's record is passed to it as a JSON string as the generation completes, and the returned run does not repeat
those generations. The final result's `final.qualifications` gives `connected` and `path_32` for Maze or `solvable` for
Zelda.

## Tests

`go test ./demo` checks that the demo's per-generation records and final elites are identical to `ea.Run`, and uses the
per-seed archives of E34 and E27 to check the endpoints and held-out quality under the four WFC settings, as well as the
mean-of-10 and racing results. The E39 test compares the new held-out counts against the reported experiment.

From the repository root, `node Go/demo/test_lab.cjs` checks case navigation, saved links, live runs, and replay behavior.
