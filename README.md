# EWFC

**[Read the final report (PDF)](doc/Reproducing%20and%20Extending%20Evolutionary%20WFC.pdf) · [Open the online demo](https://jayceewu.github.io/EvolutionaryWFC/)**

A reproduction of Rajesh, Khalifa and Togelius's [*Evolutionary Wave Function Collapse*](doc/EWFC.pdf). It compares the WFC inputs found by an EA and by random search, and uses independent seeds to test whether those inputs repeatedly generate high-quality, qualified Maze and Zelda levels.

Read the [experiment log](doc/EXPERIMENTS.md) for protocols, data and rerun commands.

## Installation and tests

Requires Python 3.13, uv, Go 1.24 or later, and Git. The first installation needs network access to fetch the locked dependencies. Run the commands below from the repository root.

```powershell
uv sync --locked --python 3.13
uv run --locked python -m pytest -q
go -C Go test ./...
```

## Reproducing the paper

```powershell
uv run --locked python -m Python.EA.reproduce_paper --output runs/paper_e17
```

The main comparison runs 30 searches per method and domain, then tests each selected input on 30 independent generation seeds. Choose a new output directory in the checkout for `per_seed.csv`, `summary.json`, `paper_comparison.png` and `representative_levels.png`.

## Reproducing E01 to E47 from scratch

The full study writes to `runs/full_study` by default and leaves `runs/paper_e17` and other outputs in place.

```powershell
uv run --locked python -m Python.EA.reproduce_all
```

Allow several hours and about 6 GiB. The batch writes `reproduction.json` and `reproduction_audit.json` inside its output directory. The command exits with a nonzero status if the archive comparison finds differences.

Use `--resume` with the original output directory, a clean checkout of the same commit, and the same `uv.lock` and task plan. Resume also checks that completed outputs still exist. For an older batch without this provenance or a fresh run, choose a new directory with `--output`, such as `runs/full_study_2`.

## Implementation and license

[Python WFC](Python/WFC/README.md) handles generation, [evaluation](Python/evaluation/README.md) calls a locked version of the PCG Benchmark, [EA](Python/EA/README.md) handles search and experiments, and [Go](Go/README.md) is used for batch runs. In the [browser-based Live lab](Go/demo/README.md), you can run a Maze or Zelda search, step through its generations and check the final result on new seeds.

This project uses the [MIT license](LICENSE). The Python and Go WFC ports keep the MIT license and Maxim Gumin's copyright notice of the original WaveFunctionCollapse.

## AI assistance

Claude (Anthropic) and Codex (OpenAI) helped write code, mainly the Go port, check code and results, and write documentation.
