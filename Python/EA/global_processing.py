"""E20 (Zelda) and E21 (Maze): can global processing make WFC levels meet the game's requirements cheaply?

Every exemplar (a 4x4 WFC input) generates one level per unseen generation seed 30-59, and each level is
checked, then processed:
  Zelda standard pipeline: bounded repair (Python.globalfix.repair, at most 32 changed cells);
  Zelda placement pipeline: walls/floor/enemies inputs, entities placed after generation (3 cells);
  Zelda repair-in-the-loop: elites searched with repair in their fitness, then repaired the same way;
  Maze: one connected floor region, by opening walls or by filling stray floor.
Exemplar groups: U uniform random inputs (no search), R random-search elites, E EA elites, T Maze enumeration
top 100 (ranked on seeds 0-29), D direct-map EA elites (deterministic levels, no WFC). Both symmetry 1 and 8.
Run from EWFC:

    python -m Python.EA.global_processing zelda --output runs/e20_zelda_global_processing
    python -m Python.EA.global_processing maze --output runs/e21_maze_repair
"""
import argparse
import json
import os
import shlex
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from Python.WFC import Config, generate
from Python.evaluation import score_maze, score_zelda
from Python.globalfix import PLACEMENT_TILES, check, pattern_set, place, repair, repair_maze, violations
from .compare_repeats import bootstrap_mean_difference
from .final_quality import load_source
from .heldout import read_enumeration
from .input_periodic import SOURCES
from .common import ROOT, in_runs, read_json, record, write_csv

SEEDS = list(range(30, 60))
UNIFORM = 300
CAP = 32
ZELDA_BUDGETS = (0, 2, 4, 8, 16, 32)
MAZE_BUDGETS = (0, 1, 2, 4, 8, 16)
ZELDA_SOURCES = {  # (pipeline, symmetry): run directory with EA and random elites
    **{("standard", s): f"runs/{SOURCES['zelda', s][0]}" for s in (1, 8)},
    ("placement", 1): "runs/go_e20_placement_symmetry1", ("placement", 8): "runs/go_e20_placement_symmetry8",
    ("repair_aware", 1): "runs/go_e20_repair_symmetry1", ("repair_aware", 8): "runs/go_e20_repair_symmetry8",
}
ZELDA_DIRECT = "runs/e11_direct_zelda"
MAZE_SOURCES = {s: f"runs/{SOURCES['maze', s][0]}" for s in (1, 8)}
MAZE_ENUMERATIONS = {1: "runs/maze_enumeration_path32_seeds_0_29", 8: "runs/maze_enumeration_path32_symmetry8_seeds_0_29"}
MAZE_DIRECT = "runs/e10_direct_maze"
COLORS = {"U": (127, 127, 127), "R": (255, 127, 14), "E": (31, 119, 180), "T": (44, 160, 44), "D": (148, 103, 189),
          "E repair-aware": (214, 39, 40)}


def default_workers():
    return max(1, (os.cpu_count() or 2) - 2)


# ----------------------------------------------------------------------------------------------- exemplars

def elites(folder, pipeline, symmetry):
    summary, runs = load_source(folder)
    out = []
    for method, group in (("ea", "E"), ("random", "R")):
        for run in runs[method]:
            out.append({"pipeline": pipeline, "symmetry": symmetry, "group": group, "index": run["seed"],
                        "genotype": run["best"]["genotype"], "wfc": run["config"]["wfc"],
                        "domain": summary["domain"], "search_best": run["best"]["fitness"]})
    return out


def uniform(pipeline, symmetry, tiles, seed, count=UNIFORM):
    rng = np.random.default_rng(seed)
    wfc = {"pattern_size": 2, "input_periodic": True, "output_periodic": False, "symmetry": symmetry, "max_steps": None}
    return [{"pipeline": pipeline, "symmetry": symmetry, "group": "U", "index": i,
             "genotype": rng.choice(np.asarray(tiles), size=(4, 4)).tolist(), "wfc": wfc, "domain": None,
             "search_best": None} for i in range(count)]


# ----------------------------------------------------------------------------------------------- per level

def zelda_row(ex, seed, level, status):
    """One generated Zelda level, checked and processed according to its pipeline."""
    row = {k: ex[k] for k in ("pipeline", "symmetry", "group", "index")} | {"gen_seed": seed, "status": status}
    if status != "success":
        return row | {"raw_score": 0.0, "raw_play": 0.0, "raw_solvable": False, "process": "failed", "cost": None,
                      "score": 0.0, "play": 0.0, "solvable": False, "violations": 0, "windows": 225}
    raw = score_zelda(level)
    row |= {"raw_score": raw.fitness, "raw_play": raw.play, "raw_solvable": check(level)["solvable"]}
    if ex["pipeline"] == "placement":
        placed = place(level)
        final, cost, process = placed.level, placed.cost if placed.status == "ok" else None, placed.status
    else:
        fixed = repair(level, CAP)
        final, cost, process = (fixed.level if fixed.status == "ok" else level), fixed.cost, fixed.status
    score = score_zelda(final)
    bad, windows = violations(final, ex["_patterns"]) if ex["_patterns"] is not None else (0, 225)
    return row | {"process": process, "cost": cost, "score": score.fitness, "play": score.play,
                  "solvable": check(final)["solvable"], "violations": bad, "windows": windows}


def evaluate_zelda_exemplar(ex):
    config = Config(**ex["wfc"])
    sample = np.asarray(ex["genotype"])
    ex = dict(ex, _patterns=pattern_set(sample, config))
    rows = []
    for seed in SEEDS:
        result = generate(sample, output_shape=(16, 16), seed=seed, config=config)
        rows.append(zelda_row(ex, seed, result.grid, result.status))
    return rows


def maze_row(ex, seed, level, status, patterns):
    row = {k: ex[k] for k in ("pipeline", "symmetry", "group", "index")} | {"gen_seed": seed, "status": status}
    if status != "success":
        return row | {"raw_score": 0.0, "regions": 0, "path": 0, "raw_pass": False, "carve_cost": None,
                      "fill_cost": None, "carve_score": 0.0, "fill_score": 0.0, "carve_violations": 0,
                      "fill_violations": 0, "windows": 49}
    raw = score_maze(level)
    fixed = repair_maze(level)
    carve = score_maze(fixed.carve_level).fitness if fixed.carve_cost is not None else raw.fitness
    fill = score_maze(fixed.fill_level).fitness if fixed.fill_cost is not None else raw.fitness
    cv = violations(fixed.carve_level, patterns)[0] if patterns is not None else 0
    fv = violations(fixed.fill_level, patterns)[0] if patterns is not None else 0
    return row | {"raw_score": raw.fitness, "regions": raw.regions, "path": raw.path, "raw_pass": raw.regions == 1,
                  "carve_cost": fixed.carve_cost, "fill_cost": fixed.fill_cost, "carve_score": carve,
                  "fill_score": fill, "carve_violations": cv, "fill_violations": fv, "windows": 49}


def evaluate_maze_exemplar(ex):
    config = Config(**ex["wfc"])
    sample = np.asarray(ex["genotype"])
    patterns = pattern_set(sample, config)
    rows = []
    for seed in SEEDS:
        result = generate(sample, output_shape=(8, 8), seed=seed, config=config)
        rows.append(maze_row(ex, seed, result.grid, result.status, patterns))
    return rows


def direct_rows(folder, domain):
    """Direct-map EA elites: one deterministic level each, no WFC patterns to preserve."""
    _, runs = load_source_direct(folder)
    rows = []
    for run in runs:
        ex = {"pipeline": "standard", "symmetry": 0, "group": "D", "index": run["seed"], "_patterns": None}
        level = np.asarray(run["best"]["genotype"])
        rows.append(zelda_row(ex, None, level, "success") if domain == "zelda" else
                    maze_row(ex, None, level, "success", None))
    return rows


def load_source_direct(folder):
    folder = Path(folder)
    summary = read_json(folder / "summary.json")
    return summary, [read_json(folder / "ea" / f"seed_{s}" / "run.json") for s in summary["seeds"]]


# ----------------------------------------------------------------------------------------------- statistics

def fraction(values):
    return float(np.mean(values)) if len(values) else None


def quantiles(costs):
    """Median and 90% quantile of a cost list where None means 'over the cap'."""
    if not costs:
        return {"median": None, "q90": None}
    values = np.array([np.inf if c is None else c for c in costs], dtype=float)
    q = lambda p: (None if not np.isfinite(v := np.quantile(values, p, method="lower")) else float(v))
    return {"median": q(0.5), "q90": q(0.9), "over_cap_share": float(np.mean(~np.isfinite(values)))}


def per_exemplar(rows, passed):
    """{(group, index): pass rate} for one condition, and summary of expected retries 1/p."""
    groups = {}
    for r in rows:
        groups.setdefault((r["group"], r["index"]), []).append(passed(r))
    return {key: float(np.mean(v)) for key, v in groups.items()}


def retries(rates):
    p = np.asarray(list(rates), dtype=float)
    expected = np.where(p > 0, 1 / np.maximum(p, 1e-12), np.inf)
    finite = expected[np.isfinite(expected)]
    return {"exemplars": len(p), "median_pass_rate": float(np.median(p)), "mean_pass_rate": float(p.mean()),
            "share_never": float(np.mean(p == 0)), "share_at_least_half": float(np.mean(p >= 0.5)),
            "median_expected_tries": float(np.median(expected)) if np.isfinite(np.median(expected)) else None,
            "mean_expected_tries_finite": float(finite.mean()) if len(finite) else None}


def zelda_group_stats(rows):
    costs = [r["cost"] for r in rows]
    changed = [r["violations"] / r["windows"] for r in rows if r["cost"] not in (None, 0)]
    out = {"levels": len(rows), "generation_success": fraction([r["status"] == "success" for r in rows]),
           "raw_solvable": fraction([r["raw_solvable"] for r in rows]),
           "raw_play_positive": fraction([r["raw_play"] > 0 for r in rows]),
           "raw_score_mean": fraction([r["raw_score"] for r in rows]),
           "processed_solvable": fraction([r["solvable"] for r in rows]),
           "processed_play_positive": fraction([r["play"] > 0 for r in rows]),
           "processed_score_mean": fraction([r["score"] for r in rows]),
           "processed_score_median": float(np.median([r["score"] for r in rows])),
           "cost": quantiles(costs),
           "broken_windows_share_median": float(np.median(changed)) if changed else None,
           "broken_windows_share_mean": float(np.mean(changed)) if changed else None}
    if rows[0]["pipeline"] != "placement":
        out["pass_at_budget"] = {str(b): fraction([c is not None and c <= b for c in costs]) for b in ZELDA_BUDGETS}
    return out


def maze_group_stats(rows):
    out = {"levels": len(rows), "generation_success": fraction([r["status"] == "success" for r in rows]),
           "raw_pass": fraction([r["raw_pass"] for r in rows]),
           "raw_score_mean": fraction([r["raw_score"] for r in rows]),
           "path_at_least": {str(t): fraction([r["raw_pass"] and r["path"] >= t for r in rows]) for t in (16, 24, 32)}}
    for strategy in ("carve", "fill"):
        costs = [r[f"{strategy}_cost"] for r in rows]
        changed = [r[f"{strategy}_violations"] / r["windows"] for r in rows if r[f"{strategy}_cost"] not in (None, 0)]
        out[strategy] = {"pass_at_budget": {str(b): fraction([c is not None and c <= b for c in costs])
                                            for b in MAZE_BUDGETS},
                         "cost": quantiles(costs), "score_mean": fraction([r[f"{strategy}_score"] for r in rows]),
                         "broken_windows_share_median": float(np.median(changed)) if changed else None}
    return out


def comparisons(rates, metric):
    """Mean per-exemplar difference E - U and E - R with unpaired bootstrap intervals."""
    out = {}
    for other in ("U", "R", "T", "D"):
        a = [v for (g, _), v in rates.items() if g == "E"]
        b = [v for (g, _), v in rates.items() if g == other]
        if a and b:
            out[f"E_minus_{other}"] = bootstrap_mean_difference(a, b)
    return {"metric": metric, **out}


# ----------------------------------------------------------------------------------------------- figures

def plot_curves(path, panels, budgets, ylabel):
    """panels: [(title, {label: [pass rate per budget]})]."""
    w, h, m = 560, 420, 70
    image = Image.new("RGB", (w * len(panels), h + 40), "white")
    draw = ImageDraw.Draw(image)
    font, title = ImageFont.load_default(15), ImageFont.load_default(18)
    for k, (heading, series) in enumerate(panels):
        ox = k * w
        x0, y0, x1, y1 = ox + m, 50, ox + w - 20, h - 50
        sx = lambda i: x0 + (x1 - x0) * i / (len(budgets) - 1)
        sy = lambda v: y1 - (y1 - y0) * v
        for i, b in enumerate(budgets):
            draw.line((sx(i), y0, sx(i), y1), fill=(235, 235, 235))
            draw.text((sx(i), y1 + 6), str(b), font=font, fill="black", anchor="ma")
        for v in (0, 0.25, 0.5, 0.75, 1):
            draw.line((x0, sy(v), x1, sy(v)), fill=(235, 235, 235))
            draw.text((x0 - 6, sy(v)), f"{v:g}", font=font, fill="black", anchor="rm")
        for label, values in series.items():
            color = COLORS.get(label, (0, 0, 0))
            draw.line([(sx(i), sy(v)) for i, v in enumerate(values)], fill=color, width=3)
            for i, v in enumerate(values):
                draw.ellipse((sx(i) - 3, sy(v) - 3, sx(i) + 3, sy(v) + 3), fill=color)
        draw.rectangle((x0, y0, x1, y1), outline="black")
        draw.text(((x0 + x1) / 2, 22), heading, font=title, fill="black", anchor="mm")
        draw.text(((x0 + x1) / 2, y1 + 30), "modification budget (cells)", font=font, fill="black", anchor="mm")
        label = Image.new("RGB", (300, 20), "white")
        ImageDraw.Draw(label).text((150, 10), ylabel, font=font, fill="black", anchor="mm")
        image.paste(label.rotate(90, expand=True), (ox + 4, int((y0 + y1) / 2) - 150))
    labels = list(dict.fromkeys(l for _, s in panels for l in s))
    for k, label in enumerate(labels):
        x = 30 + k * 170
        draw.line((x, h + 20, x + 28, h + 20), fill=COLORS.get(label, (0, 0, 0)), width=3)
        draw.text((x + 34, h + 20), label, font=font, fill="black", anchor="lm")
    image.save(path)


# ----------------------------------------------------------------------------------------------- experiments

def run_parallel(function, exemplars, workers):
    rows = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for result in pool.map(function, exemplars, chunksize=4):
            rows += result
    return rows


def zelda_exemplars(uniform_count=UNIFORM):
    exemplars = []
    for symmetry in (1, 8):
        exemplars += uniform("standard", symmetry, tuple(range(8)), 2026, uniform_count)
        exemplars += uniform("placement", symmetry, PLACEMENT_TILES, 2027, uniform_count)
        for pipeline in ("standard", "placement", "repair_aware"):
            exemplars += elites(in_runs(ZELDA_SOURCES[pipeline, symmetry]), pipeline, symmetry)
    return exemplars


def zelda_experiment(output, *, record_dir=None, name="e20_zelda_global_processing", workers=None,
                     uniform_count=UNIFORM, command="Python API"):
    output = Path(output)
    output.mkdir(parents=True)
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    exemplars = zelda_exemplars(uniform_count)
    rows = run_parallel(evaluate_zelda_exemplar, exemplars, workers or default_workers())
    rows += direct_rows(in_runs(ZELDA_DIRECT), "zelda")
    conditions = sorted({(r["pipeline"], r["symmetry"], r["group"]) for r in rows})
    stats, reliability = {}, {}
    for pipeline, symmetry, group in conditions:
        sub = [r for r in rows if (r["pipeline"], r["symmetry"], r["group"]) == (pipeline, symmetry, group)]
        stats[f"{pipeline}/{symmetry}/{group}"] = zelda_group_stats(sub)
    for pipeline in ("standard", "placement", "repair_aware"):
        for symmetry in (1, 8):
            sub = [r for r in rows if r["pipeline"] == pipeline and r["symmetry"] in (symmetry, 0)]
            if pipeline != "standard":
                sub = [r for r in sub if r["group"] != "D"]
            if pipeline == "placement":
                rates = {"placed_and_solvable": per_exemplar(sub, lambda r: r["solvable"])}
            else:
                rates = {f"pass_at_{b}": per_exemplar(sub, lambda r, b=b: r["cost"] is not None and r["cost"] <= b)
                         for b in (0, 8, 32)}
            for metric, values in rates.items():
                key = f"{pipeline}/{symmetry}/{metric}"
                reliability[key] = {g: retries([v for (gg, _), v in values.items() if gg == g])
                                    for g in sorted({g for g, _ in values})}
                reliability[key]["comparisons"] = comparisons(values, metric)
    exemplar_rows = []
    for key in sorted({(r["pipeline"], r["symmetry"], r["group"], r["index"]) for r in rows}):
        sub = [r for r in rows if (r["pipeline"], r["symmetry"], r["group"], r["index"]) == key]
        exemplar_rows.append({"pipeline": key[0], "symmetry": key[1], "group": key[2], "index": key[3],
                              "levels": len(sub), "raw_solvable": fraction([r["raw_solvable"] for r in sub]),
                              "processed_solvable": fraction([r["solvable"] for r in sub]),
                              **{f"pass_at_{b}": fraction([r["cost"] is not None and r["cost"] <= b for r in sub])
                                 for b in ZELDA_BUDGETS},
                              "raw_score_mean": fraction([r["raw_score"] for r in sub]),
                              "processed_score_mean": fraction([r["score"] for r in sub])})
    write_csv(output / "per_level.csv", rows)
    write_csv(output / "per_exemplar.csv", exemplar_rows)
    panels = []
    for symmetry in (1, 8):
        series = {g: [stats[f"standard/{symmetry}/{g}"]["pass_at_budget"][str(b)] for b in ZELDA_BUDGETS]
                  for g in ("U", "R", "E")}
        series["E repair-aware"] = [stats[f"repair_aware/{symmetry}/E"]["pass_at_budget"][str(b)] for b in ZELDA_BUDGETS]
        series["D"] = [stats["standard/0/D"]["pass_at_budget"][str(b)] for b in ZELDA_BUDGETS]
        panels.append((f"Zelda, symmetry {symmetry}: solvable after repair", series))
    plot_curves(output / "pass_rate.png", panels, ZELDA_BUDGETS, "share of levels solvable within budget")
    headline = {k: {"processed_solvable": v["processed_solvable"], "processed_score_mean": v["processed_score_mean"]}
                for k, v in stats.items() if k.endswith("/E") or k.endswith("/U")}
    summary = {"note": "Zelda: checks, bounded repair, placement and repair-in-the-loop on unseen seeds 30-59",
               "started": started, "finished": datetime.now().astimezone().isoformat(timespec="seconds"),
               "output": str(output.resolve().relative_to(ROOT)), "generation_seeds": SEEDS, "cap": CAP,
               "uniform_exemplars": uniform_count, "sources": ZELDA_SOURCES | {("direct", 0): ZELDA_DIRECT},
               "groups": stats, "reliability": reliability, "headline": headline,
               "policy": {"requirement": "exactly one player, key and door; player->key avoids the door; key->door "
                                         "(the Benchmark's distances; enemies passable: static solvability)",
                          "repair": "fewest changed cells (Python.globalfix.repair), reported up to 32",
                          "placement": "3 cells on the largest open region (Python.globalfix.place)",
                          "broken_windows": "2x2 windows of the final level that are not patterns of the exemplar",
                          "comparisons": "per-exemplar pass rates, difference of means, unpaired 95% bootstrap"}}
    summary["sources"] = {f"{k[0]}/{k[1]}": in_runs(v).relative_to(ROOT).as_posix()
                          for k, v in summary["sources"].items()}
    return record(output, record_dir, name, summary, ("per_exemplar.csv", "pass_rate.png"), command)


def maze_exemplars(uniform_count=UNIFORM):
    exemplars = []
    for symmetry in (1, 8):
        exemplars += uniform("maze", symmetry, (0, 1), 2028, uniform_count)
        exemplars += elites(in_runs(MAZE_SOURCES[symmetry]), "maze", symmetry)
        table = read_enumeration(in_runs(MAZE_ENUMERATIONS[symmetry]))
        top =np.lexsort((np.arange(len(table["total"])), -table["total"]))[:100]
        wfc = {"pattern_size": 2, "input_periodic": True, "output_periodic": False, "symmetry": symmetry, "max_steps": None}
        exemplars += [{"pipeline": "maze", "symmetry": symmetry, "group": "T", "index": int(i),
                       "genotype": [[(int(i) >> (15 - 4 * y - x)) & 1 for x in range(4)] for y in range(4)],
                       "wfc": wfc, "domain": None, "search_best": None} for i in top]
    return exemplars


def maze_experiment(output, *, record_dir=None, name="e21_maze_repair", workers=None, uniform_count=UNIFORM,
                    command="Python API"):
    output = Path(output)
    output.mkdir(parents=True)
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    exemplars = maze_exemplars(uniform_count)
    rows = run_parallel(evaluate_maze_exemplar, exemplars, workers or default_workers())
    rows += [dict(r, pipeline="maze") for r in direct_rows(in_runs(MAZE_DIRECT), "maze")]
    stats, reliability = {}, {}
    for symmetry, group in sorted({(r["symmetry"], r["group"]) for r in rows}):
        stats[f"{symmetry}/{group}"] = maze_group_stats([r for r in rows if (r["symmetry"], r["group"]) == (symmetry, group)])
    for symmetry in (1, 8):
        sub = [r for r in rows if r["symmetry"] in (symmetry, 0)]
        rates = {"raw_pass": per_exemplar(sub, lambda r: r["raw_pass"]),
                 "carve_within_2": per_exemplar(sub, lambda r: r["carve_cost"] is not None and r["carve_cost"] <= 2),
                 "path_32": per_exemplar(sub, lambda r: r["raw_pass"] and r["path"] >= 32)}
        for metric, values in rates.items():
            key = f"{symmetry}/{metric}"
            reliability[key] = {g: retries([v for (gg, _), v in values.items() if gg == g])
                                for g in sorted({g for g, _ in values})}
            reliability[key]["comparisons"] = comparisons(values, metric)
    write_csv(output / "per_level.csv", rows)
    panels = [(f"Maze, symmetry {s}: one region after opening walls",
               {g: [stats[f"{s}/{g}"]["carve"]["pass_at_budget"][str(b)] for b in MAZE_BUDGETS]
                for g in ("U", "R", "E", "T")} | {"D": [stats["0/D"]["carve"]["pass_at_budget"][str(b)]
                                                       for b in MAZE_BUDGETS]}) for s in (1, 8)]
    plot_curves(output / "pass_rate.png", panels, MAZE_BUDGETS, "share of levels with one region")
    headline = {k: {"raw_pass": v["raw_pass"], "carve_cost_median": v["carve"]["cost"]["median"]} for k, v in stats.items()}
    summary = {"note": "Maze: one connected region, repaired by opening walls or filling stray floor, seeds 30-59",
               "started": started, "finished": datetime.now().astimezone().isoformat(timespec="seconds"),
               "output": str(output.resolve().relative_to(ROOT)), "generation_seeds": SEEDS,
               "uniform_exemplars": uniform_count,
               "sources": {"elites": {key: in_runs(path).relative_to(ROOT).as_posix() for key, path in MAZE_SOURCES.items()},
                           "enumerations": {key: in_runs(path).relative_to(ROOT).as_posix()
                                            for key, path in MAZE_ENUMERATIONS.items()},
                           "direct": in_runs(MAZE_DIRECT).relative_to(ROOT).as_posix()},
               "groups": stats, "reliability": reliability, "headline": headline,
               "policy": {"requirement": "one connected floor region (Benchmark flood fill)",
                          "carve": "repeatedly join the nearest region to the largest by opening the fewest walls",
                          "fill": "turn floor outside the largest region into walls",
                          "comparisons": "per-exemplar pass rates, difference of means, unpaired 95% bootstrap"}}
    return record(output, record_dir, name, summary, ("pass_rate.png",), command)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("domain", choices=("zelda", "maze"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--record-dir", type=Path)
    parser.add_argument("--name")
    parser.add_argument("--workers", type=int, default=None, help="parallel processes (default: CPU count - 2)")
    parser.add_argument("--uniform", type=int, default=UNIFORM, help="uniform random exemplars per condition")
    args = parser.parse_args(argv)
    run = zelda_experiment if args.domain == "zelda" else maze_experiment
    kwargs = {"record_dir": args.record_dir, "workers": args.workers, "uniform_count": args.uniform,
              "command": shlex.join(["python", "-m", "Python.EA.global_processing",
                                     *(sys.argv[1:] if argv is None else argv)])}
    if args.name:
        kwargs["name"] = args.name
    summary = run(args.output, **kwargs)
    print(json.dumps(summary["headline"], indent=2))


if __name__ == "__main__":
    main()
