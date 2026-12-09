"""Run the EWFC evolutionary algorithm and/or random search and record the experiment."""
import argparse
import json
import platform
import shlex
import sys
from datetime import datetime
from importlib.metadata import version
from pathlib import Path
from statistics import mean, median, pstdev

import numpy as np

from Python.WFC import Config
from Python.evaluation.zelda import BENCHMARK_TILES, ENEMY_RANGE, TILES
from .domains import maze_domain, zelda_domain, zelda_placement_domain, zelda_repair_domain
from .direct import direct_maze_domain, direct_zelda_domain
from .plot import LABELS, plot_curves
from .search import MUTATION_COUNT_RULES, P_ADAPTATION_RULES, RANDOM_KEEP_BEST, SearchConfig, run
from .common import archive_files, git_state, ROOT, write_json


def save_run(result, dest, domain):
    dest.mkdir(parents=True)
    write_json(dest / "run.json", result.metadata())
    np.save(dest / "best_genotype.npy", result.best.genotype)
    grid = result.best.evaluation.grid
    if grid is not None:
        np.save(dest / "best_output.npy", grid)
        if domain.render is not None:
            domain.render(grid).save(dest / "best_output.png")


def method_summary(results):
    bsf = np.array([[h["best_so_far"] for h in r.history] for r in results])
    finals = [r.best.fitness for r in results]
    per_gen = lambda key: np.array([[h[key] for h in r.history] for r in results]).mean(axis=0).tolist()
    return {"runs": len(results),
            "final_best": {"mean": mean(finals), "median": median(finals), "std": pstdev(finals),
                           "min": min(finals), "max": max(finals)},
            "per_seed_final_best": {r.seed: r.best.fitness for r in results},
            "mean_success_rate": mean(h["success_rate"] for r in results for h in r.history),
            "mean_elapsed_seconds": mean(r.elapsed_seconds for r in results),
            "curves": {"best_so_far_mean": bsf.mean(axis=0).tolist(),
                       "best_so_far_median": np.median(bsf, axis=0).tolist(),
                       "best_so_far_q25": np.quantile(bsf, 0.25, axis=0).tolist(),
                       "best_so_far_q75": np.quantile(bsf, 0.75, axis=0).tolist(),
                       "best_so_far_seed0": bsf[0].tolist(),
                       "generation_best_mean": per_gen("best"),
                       "generation_mean_mean": per_gen("mean")}}


def parse_genotype_size(text):
    try:
        shape = tuple(int(part) for part in text.lower().split("x"))
    except ValueError:
        shape = ()
    if len(shape) not in (1, 2) or min(shape) < 1:
        raise argparse.ArgumentTypeError("genotype size must be S or HxW with positive dimensions")
    return shape * 2 if len(shape) == 1 else shape


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--method", choices=("ea", "random", "both"), default="both")
    seeds = parser.add_mutually_exclusive_group()
    seeds.add_argument("--seed", type=int, default=0)
    seeds.add_argument("--seed-range", nargs=2, type=int, metavar=("START", "STOP"))
    parser.add_argument("--domain", choices=("maze", "zelda", "zelda-placement", "zelda-repair"), default="maze",
                        help="zelda-placement: walls/floor/enemies genotype, entities placed after generation; "
                             "zelda-repair: repair in the loop, fitness score - penalty * changed cells")
    parser.add_argument("--repair-cap", type=int, default=32, help="zelda-repair: most changed cells")
    parser.add_argument("--repair-penalty", type=float, default=0.01, help="zelda-repair: fitness per changed cell")
    parser.add_argument("--representation", choices=("wfc", "direct"), default="wfc")
    parser.add_argument("--size", type=int, help="Maze output width and height (default 8)")
    parser.add_argument("--path-target", type=int,
                        help="Maze: default half the level area (32 for 8x8); "
                             "Zelda: solution length for the Rplay bonus, default 128 (half the level area)")
    parser.add_argument("--tiles", type=int, choices=(8, 6), default=8,
                        help="Zelda tileset: 8 = paper's three enemy types, 6 = Benchmark's single enemy type")
    parser.add_argument("--enemy-range", type=int, nargs=2, metavar=("LOW", "HIGH"), default=ENEMY_RANGE,
                        help="Zelda enemy count that earns the full Rentity enemy term")
    parser.add_argument("--population", type=int, default=10)
    parser.add_argument("--generations", type=int, default=100)
    parser.add_argument("--tournament", type=int, default=3)
    parser.add_argument("--min-mutations", type=int, default=1)
    parser.add_argument("--max-mutations", type=int, default=5)
    defaults = SearchConfig()
    parser.add_argument("--std-reference", type=float, default=defaults.std_reference,
                        help="fitness standard deviation at which the candidate mutation count saturates")
    parser.add_argument("--mutation-count-rule", choices=MUTATION_COUNT_RULES, default=defaults.mutation_count_rule,
                        help="direction of the candidate count's response to fitness spread")
    parser.add_argument("--p-decay", type=float, default=defaults.p_decay, help="multiplier for a downward p update")
    parser.add_argument("--p-min", type=float, default=defaults.p_min, help="minimum per-candidate mutation probability")
    parser.add_argument("--p-max", type=float, default=defaults.p_max, help="maximum per-candidate mutation probability")
    parser.add_argument("--p-adaptation-rule", choices=P_ADAPTATION_RULES, default=defaults.p_adaptation_rule,
                        help="fitness comparison and direction for mutation probability updates")
    parser.add_argument("--cache-unchanged", action="store_true",
                        help="E42: children identical to their parent reuse its evaluation instead of a new generation")
    parser.add_argument("--tournament-replacement", action="store_true",
                        help="E42: draw tournament entrants with replacement")
    parser.add_argument("--random-keep-best", choices=RANDOM_KEEP_BEST, default="none",
                        help="E42: random search carries its best input into the next population")
    parser.add_argument("--repeats", type=int, default=1,
                        help="evaluations averaged per individual and generation; budget = population * generations * repeats")
    parser.add_argument("--input-periodic", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--output-periodic", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--genotype-size", type=parse_genotype_size, metavar="S|HxW", help="WFC input shape (default 4x4)")
    parser.add_argument("--pattern-size", type=int, help="square WFC pattern size (default 2)")
    parser.add_argument("--symmetry", type=int, choices=range(1, 9))
    parser.add_argument("--max-steps", type=int, help="WFC collapse limit")
    parser.add_argument("--output", type=Path, default=ROOT / "runs/search")
    parser.add_argument("--name", help="experiment name; defaults to the output directory name")
    parser.add_argument("--note", default="", help="why this experiment was run")
    parser.add_argument("--record-dir", type=Path, help="optionally copy the summary and curves here")
    args = parser.parse_args()
    if args.seed_range is not None and not 0 <= args.seed_range[0] < args.seed_range[1]:
        parser.error("--seed-range requires 0 <= START < STOP")
    if args.seed < 0:
        parser.error("--seed must be nonnegative")
    if args.representation == "direct" and any(value is not None for value in (
            args.genotype_size, args.pattern_size, args.input_periodic, args.output_periodic, args.symmetry, args.max_steps)):
        parser.error("WFC settings do not apply to direct search")
    if args.domain in ("zelda-placement", "zelda-repair") and (
            args.representation == "direct" or args.tiles != 8 or args.genotype_size not in (None, (4, 4))):
        parser.error("Zelda placement and repair use WFC with their own 4x4 genotypes and tilesets")
    if args.size is not None and args.domain != "maze":
        parser.error("--size applies only to Maze")
    genotype_shape = args.genotype_size or (4, 4)
    pattern_size = 2 if args.pattern_size is None else args.pattern_size
    args.input_periodic = True if args.input_periodic is None else args.input_periodic
    args.output_periodic = False if args.output_periodic is None else args.output_periodic
    args.symmetry = 1 if args.symmetry is None else args.symmetry
    output = args.output.resolve()
    name = args.name or output.name
    if output.exists():
        raise FileExistsError(output)
    if args.record_dir is not None and (args.record_dir / name).exists():
        raise FileExistsError(args.record_dir / name)
    runs = list(range(*args.seed_range)) if args.seed_range is not None else [args.seed]
    methods = ("ea", "random") if args.method == "both" else (args.method,)
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    target = {} if args.path_target is None else {"path_target": args.path_target}
    if args.domain in ("zelda-placement", "zelda-repair"):
        domain = zelda_placement_domain(tuple(args.enemy_range), **target) if args.domain == "zelda-placement" \
            else zelda_repair_domain(tuple(args.enemy_range), **target, cap=args.repair_cap,
                                     penalty=args.repair_penalty)
    elif args.domain == "maze":
        size = {} if args.size is None else {"size": args.size}
        if args.representation == "direct":
            domain = direct_maze_domain(**target, **size)
        else:
            domain = maze_domain(**target, **size, genotype_shape=genotype_shape)
    else:
        tiles = TILES if args.tiles == 8 else BENCHMARK_TILES
        if args.representation == "direct":
            domain = direct_zelda_domain(tiles, tuple(args.enemy_range), **target)
        else:
            domain = zelda_domain(tiles, tuple(args.enemy_range), **target, genotype_shape=genotype_shape)
    config = SearchConfig(population=args.population, generations=args.generations,
                          tournament=args.tournament, min_mutations=args.min_mutations,
                          max_mutations=args.max_mutations, std_reference=args.std_reference,
                          mutation_count_rule=args.mutation_count_rule, p_decay=args.p_decay,
                          p_min=args.p_min, p_max=args.p_max, p_adaptation_rule=args.p_adaptation_rule,
                          wfc=Config(pattern_size, args.input_periodic,
                              args.output_periodic, args.symmetry, args.max_steps), repeats=args.repeats,
                          cache_unchanged=args.cache_unchanged, tournament_replacement=args.tournament_replacement,
                          random_keep_best=args.random_keep_best)
    results = {m: [run(m, domain, seed=s, config=config) for s in runs] for m in methods}
    output.mkdir(parents=True)
    summary = {"name": name, "note": args.note, "started": started,
               "finished": datetime.now().astimezone().isoformat(timespec="seconds"),
               "command": shlex.join(["python", "-m", "Python.EA", *sys.argv[1:]]),
               "output": str(output.relative_to(ROOT) if output.is_relative_to(ROOT) else output), "git": git_state(),
               "domain": domain.name, "seeds": runs, "config": config.metadata(),
               "environment": {"python": platform.python_version(),
                               **{p: version(p) for p in ("numpy", "pillow", "pcg-benchmark")}},
               "methods": {m: method_summary(rs) for m, rs in results.items()}}
    if args.representation == "wfc" and genotype_shape != (4, 4):
        summary["genotype_shape"] = list(genotype_shape)
    for method, method_results in results.items():
        for result in method_results:
            save_run(result, output / method / f"seed_{result.seed}", domain)
    write_json(output / "summary.json", summary)
    curves = {m: s["curves"] for m, s in summary["methods"].items()}
    panels = [(f"Best so far, {len(runs)} seeds (line: mean, band: 25-75%)",
               {m: (c["best_so_far_mean"], (c["best_so_far_q25"], c["best_so_far_q75"]))
                for m, c in curves.items()}),
              ((f"Best so far, seed {runs[0]} (direct search)" if args.representation == "direct" else
                f"Best so far, seed {runs[0]} (single run, as paper Fig. {2 if args.domain == 'maze' else 3})"),
               {m: (c["best_so_far_seed0"], None) for m, c in curves.items()})]
    plot_curves(output / "curves.png", panels, args.generations)
    if args.record_dir is not None:
        archive_files(output, args.record_dir, name, "summary.json", "curves.png")
    headline = {LABELS[m]: {"final_best_mean": s["final_best"]["mean"], "final_best_median": s["final_best"]["median"],
                            "mean_success_rate": s["mean_success_rate"]}
                for m, s in summary["methods"].items()}
    print(json.dumps(headline, indent=2))


if __name__ == "__main__":
    main()
