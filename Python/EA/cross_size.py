"""E25: evaluate fixed 8x8 Maze inputs on larger maps using held-out WFC seeds.

Build the Go evaluator from Go/ with `go build -o ../.cache/maze-panel.exe ./cmd/maze-panel`.
Then run from EWFC: `python -m Python.EA.cross_size --go .cache/maze-panel.exe --output runs/e25_maze_cross_size`.
The direct and exhaustive input folders below follow the E25 commands in doc/EXPERIMENTS.md.
"""
import argparse
import json
import math
import shlex
import subprocess
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from Python.evaluation import score_maze
from .compare_repeats import bootstrap_mean_difference
from .exhaustive_size import table_name
from .global_processing import MAZE_DIRECT, MAZE_ENUMERATIONS, MAZE_SOURCES, SEEDS, elites, uniform
from .heldout import maze_id, paired_bootstrap, rank_of, read_enumeration, spearman, top
from .landscape import SETTINGS, grid_of
from .common import ROOT, RUNS, archive_files, git_state, in_runs, read_json, stats, write_csv, write_json

SIZES = (8, 16, 32)
SYMMETRIES = (1, 8)
GENOTYPES = 1 << 16
RANK_SAMPLE_SIZE = 512
RANK_SAMPLE_RNG = 2026
COLORS = {"U": (100, 105, 110), "R": (230, 130, 0), "E": (31, 119, 180), "T": (44, 145, 44),
          "direct": (155, 70, 165), "upscaled": (160, 96, 42)}


def load_inputs():
    exemplars, panels, training = [], [], {}
    for symmetry in SYMMETRIES:
        table = read_enumeration(in_runs(MAZE_ENUMERATIONS[symmetry]))
        cfg = table["config"]
        training[symmetry] = table
        current = uniform("maze", symmetry, (0, 1), 2028)
        current += elites(in_runs(MAZE_SOURCES[symmetry]), "maze", symmetry)
        current += [{"group": "T", "index": i, "genotype": grid_of(i)} for i in sorted(top(table["total"], 100))]
        for ex in current:
            exemplars.append({"symmetry": symmetry, "group": ex["group"], "index": ex["index"],
                              "id": maze_id(ex["genotype"])})
        ids = sorted({maze_id(ex["genotype"]) for ex in current})
        panels += [{"size": size, "wfc": cfg, "ids": ids, "seeds": SEEDS} for size in SIZES]
    return exemplars, panels, training


def evaluate_panels(binary, panels, output, workers):
    with output.open("w", encoding="utf-8") as stream:
        subprocess.run([str(binary), "-workers", str(workers)], input=json.dumps(panels), text=True,
                       stdout=stream, cwd=ROOT, check=True)


def read_panels(output):
    """{(symmetry, size, id, seed): level} from maze-panel JSONL output."""
    with output.open(encoding="utf-8") as stream:
        return {tuple(row[k] for k in ("symmetry", "size", "id", "seed")): row for row in map(json.loads, stream)}


def summarize_exemplar(ex, size, maps):
    paths = [m["path"] for m in maps if m["path"] is not None]
    target = size * size // 2
    return {**ex, "size": size, "levels": len(maps), "mean_fitness": float(np.mean([m["fitness"] for m in maps])),
            "failure_rate": float(np.mean([m["status"] != "success" for m in maps])),
            "connected_rate": float(np.mean([m["regions"] == 1 for m in maps])),
            "target_met_rate": float(np.mean([m["regions"] == 1 and m["path"] >= target for m in maps])),
            "mean_path_over_target_success": float(np.mean(paths) / target) if paths else None}


def direct_rows():
    source_dirs, rows, original = {}, [], {}
    for size in SIZES:
        folder = in_runs(MAZE_DIRECT) if size == 8 else RUNS / f"e25_direct_maze_size{size}"
        source_dirs[size] = folder.relative_to(ROOT).as_posix()
        for seed in read_json(folder / "summary.json")["seeds"]:
            level = np.asarray(read_json(folder / "ea" / f"seed_{seed}" / "run.json")["best"]["genotype"])
            scored = score_maze(level, size=size)
            rows.append(summarize_exemplar({"symmetry": 0, "group": "direct", "index": seed, "id": None}, size,
                                           [{"status": "success", **vars(scored)}]))
            if size == 8:
                original[seed] = level
                continue
            multiplier = size // 8
            enlarged = np.repeat(np.repeat(original[seed], multiplier, axis=0), multiplier, axis=1)
            scored = score_maze(enlarged, size=size)
            rows.append(summarize_exemplar({"symmetry": 0, "group": "upscaled", "index": seed, "id": None}, size,
                                           [{"status": "success", **vars(scored)}]))
    return rows, source_dirs


def heldout_rankings(panels, training, size16_tables=None):
    """Rank transfer from the 8x8 held-out table to each larger size with a complete held-out table."""
    complete, sources = {}, {}
    for panel in panels:
        symmetry, size = panel["wfc"]["symmetry"], panel["size"]
        if size == 8:
            folder = in_runs(SETTINGS[symmetry][1])
        elif size == 16 and size16_tables is not None:
            folder = size16_tables / table_name(16, symmetry, 30)
        else:
            folder = RUNS / f"e25_maze_size{size}_sym{symmetry}_seeds_30_59"
        if size == 32 and not folder.exists():
            continue
        summary = read_json(folder / "summary.json")
        complete[symmetry, size] = read_enumeration(folder) | {
            "generation_failure_rate": 1 - summary["distribution"]["success_rate"],
            "wall_seconds": summary["timing"]["wall_seconds"]}
        sources[f"{symmetry}/{size}"] = folder.relative_to(ROOT).as_posix()

    rankings = {}
    for symmetry in SYMMETRIES:
        train = training[symmetry]["total"]
        test8 = complete[symmetry, 8]["total"]
        best = np.flatnonzero(train == train.max())
        for size in SIZES:
            if (symmetry, size) not in complete:
                continue
            table = complete[symmetry, size]
            current = table["total"]
            rankings[f"{symmetry}/{size}"] = {"spearman_vs_8_heldout": spearman(test8, current),
                                              "top100_overlap_vs_8_heldout": len(top(test8, 100) & top(current, 100)),
                                              "genotypes": len(current),
                                              "generation_failure_rate": table["generation_failure_rate"],
                                              "wall_seconds": table["wall_seconds"],
                                              "best_8_training": [{"id": int(i), "heldout_rank": rank_of(current, i),
                                                                   "heldout_mean": float(current[i] / len(SEEDS))}
                                                                  for i in best]}
    return sources, rankings


def rank_panels(training, symmetries):
    rng = np.random.default_rng(RANK_SAMPLE_RNG)
    sample = set(rng.choice(GENOTYPES, RANK_SAMPLE_SIZE, replace=False).tolist())
    panels = []
    for symmetry in symmetries:
        table = training[symmetry]
        winners = set(np.flatnonzero(table["total"] == table["total"].max()).tolist())
        panels.append({"size": 32, "wfc": table["config"], "ids": sorted(sample | winners), "seeds": SEEDS})
    return sample, panels


def sampled_rankings(levels, panels, sample, trained):
    rankings, scores = {}, []
    for panel in panels:
        symmetry = panel["wfc"]["symmetry"]
        reference = read_enumeration(in_runs(SETTINGS[symmetry][1]))["total"]
        train = trained[symmetry]["total"]
        winners = set(np.flatnonzero(train == train.max()).tolist())
        totals = {}
        for i in panel["ids"]:
            maps = [levels[symmetry, 32, i, seed] for seed in SEEDS]
            totals[i] = math.fsum(m["fitness"] for m in maps)
            scores.append({"symmetry": symmetry, "id": i, "uniform_draw": i in sample, "training_winner": i in winners,
                           "mean_fitness_8": reference[i] / len(SEEDS), "mean_fitness_32": totals[i] / len(SEEDS),
                           "failure_rate_32": sum(m["status"] != "success" for m in maps) / len(SEEDS)})
        ids = sorted(sample)
        test = [totals[i] for i in ids]
        training_winners = []
        for i in sorted(winners):
            above, ties = sum(value > totals[i] for value in test), sum(value == totals[i] for value in test)
            training_winners.append({"id": i, "heldout_mean_32": totals[i] / len(SEEDS),
                                     "among_uniform_sample": i in sample,
                                     "sample_strictly_above": above, "sample_ties": ties,
                                     "estimated_percentile": 100 * (1 - above / len(test))})
        rankings[str(symmetry)] = {"sample_genotypes": len(ids), "rng_seed": RANK_SAMPLE_RNG,
                                   "spearman_vs_8_heldout": spearman(reference[ids], test),
                                   "best_8_training": training_winners}
    return rankings, scores


def runtime_pilot():
    out = {}
    for symmetry in SYMMETRIES:
        folders = sorted(RUNS.glob(f"e25_runtime_size32_sym{symmetry}_*"))
        if not folders:
            continue
        runs = [read_json(folder / "summary.json") for folder in folders]
        levels = sum(run["generations"] for run in runs)
        eval_time = sum(run["timing"]["evaluation_seconds"] for run in runs)
        out[str(symmetry)] = {"evaluations": levels, "seconds_per_evaluation": eval_time / levels,
                              "projected_exhaustive_seconds_at_4_workers": eval_time / levels * GENOTYPES * len(SEEDS) / 4,
                              "id_ranges": [run["id_range"] for run in runs], "seeds": runs[0]["seeds"]}
    return out


def summarize(rows):
    by_group = defaultdict(list)
    for row in rows:
        by_group[row["symmetry"], row["size"], row["group"]].append(row)
    groups, deltas = {}, {}
    for (symmetry, size, group), group_rows in by_group.items():
        scores = [row["mean_fitness"] for row in group_rows]
        key = f"{symmetry}/{size}/{group}"
        groups[key] = {"exemplars": len(scores), "fitness": stats(scores)}
        for metric in ("failure_rate", "connected_rate", "target_met_rate", "mean_path_over_target_success"):
            values = [row[metric] for row in group_rows if row[metric] is not None]
            groups[key][metric] = stats(values) if values else None
        if group in ("R", "E", "T"):
            baseline = [r["mean_fitness"] for r in by_group[symmetry, size, "U"]]
            deltas[key + "_minus_U"] = bootstrap_mean_difference(scores, baseline)
        if size > 8 and group != "upscaled":
            paired = {r["index"]: r["mean_fitness"] for r in by_group[symmetry, 8, group]}
            if group == "direct":
                deltas[key + "_minus_size8"] = bootstrap_mean_difference(scores, list(paired.values()))
            else:
                deltas[key + "_minus_size8"] = paired_bootstrap([r["mean_fitness"] - paired[r["index"]] for r in group_rows])
    return groups, deltas


def plot(path, groups):
    image = Image.new("RGB", (1080, 445), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(17)
    for column, symmetry in enumerate(SYMMETRIES):
        offset = column * 540
        x0, y0, x1, y1 = offset + 65, 57, offset + 500, 360
        x = lambda size: x0 + 35 + SIZES.index(size) * (x1 - x0 - 70) / 2
        y = lambda fitness: y1 - fitness * (y1 - y0)
        draw.text(((x0 + x1) / 2, 26), f"Symmetry {symmetry}", font=font, anchor="mm", fill="black")
        for score in np.linspace(0, 1, 6):
            draw.line((x0, y(score), x1, y(score)), fill=(220, 225, 230))
            draw.text((x0 - 8, y(score)), f"{score:.1f}", font=font, anchor="rm", fill="black")
        for size in SIZES:
            draw.text((x(size), y1 + 13), f"{size} x {size}", font=font, anchor="mt", fill="black")
        for group, color in COLORS.items():
            group_symmetry = 0 if group in ("direct", "upscaled") else symmetry
            points = [(x(size), y(groups[f"{group_symmetry}/{size}/{group}"]["fitness"]["median"]))
                      for size in SIZES if f"{group_symmetry}/{size}/{group}" in groups]
            draw.line(points, fill=color, width=3)
            for px, py in points:
                draw.ellipse((px - 4, py - 4, px + 4, py + 4), fill=color)
    draw.text((530, 398), "Median held-out fitness across exemplars", font=font, anchor="mm", fill="black")
    for i, (group, color) in enumerate(COLORS.items()):
        x = 260 + i * 94
        draw.line((x, 426, x + 18, 426), fill=color, width=3)
        draw.text((x + 23, 426), group, font=font, anchor="lm", fill="black")
    image.save(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    panel_source = parser.add_mutually_exclusive_group(required=True)
    panel_source.add_argument("--go", type=Path, help="compiled maze-panel command")
    panel_source.add_argument("--panel", type=Path, help="reuse an existing maze-panel JSONL output")
    parser.add_argument("--rank-panel", type=Path, help="reuse existing maze-panel JSONL for the 32x32 rank sample")
    parser.add_argument("--size16-tables", type=Path, help="reuse the E29 16x16 held-out enumerations")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--record-dir", type=Path)
    args = parser.parse_args(argv)
    output = args.output.resolve()
    output.mkdir(parents=True)
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    exemplars, panels, training = load_inputs()
    panel_path = args.panel or output / "per_level.jsonl"
    if args.go is not None:
        evaluate_panels(args.go.resolve(), panels, panel_path, args.workers)
    levels = read_panels(panel_path)
    rows = [summarize_exemplar(ex, size, [levels[ex["symmetry"], size, ex["id"], seed] for seed in SEEDS])
            for ex in exemplars for size in SIZES]
    direct, direct_sources = direct_rows()
    rows += direct
    enum_sources, rankings = heldout_rankings(panels, training,
                                             args.size16_tables.resolve() if args.size16_tables else None)
    incomplete = [symmetry for symmetry in SYMMETRIES if f"{symmetry}/32" not in enum_sources]
    rank_sample, rank_rows = {}, []
    if incomplete:
        sample, requests = rank_panels(training, incomplete)
        rank_path = args.rank_panel or output / "rank_levels.jsonl"
        if args.rank_panel is None:
            evaluate_panels(args.go.resolve(), requests, rank_path, args.workers)
        rank_sample, rank_rows = sampled_rankings(read_panels(rank_path), requests, sample, training)
    groups, comparisons = summarize(rows)
    summary = {"started": started, "finished": datetime.now().astimezone().isoformat(timespec="seconds"),
               "command": shlex.join(["python", "-m", "Python.EA.cross_size", *(sys.argv[1:] if argv is None else argv)]),
               "git": git_state(), "generation_seeds": SEEDS, "sizes": SIZES,
               "targets": {size: size * size // 2 for size in SIZES}, "groups": groups,
               "mean_fitness_deltas_95pct_bootstrap": comparisons, "ranking": rankings,
               "size32_runtime_pilot": runtime_pilot(), "size32_sampled_ranking": rank_sample,
               "sources": {"wfc_elites": {key: in_runs(path).relative_to(ROOT).as_posix()
                                          for key, path in MAZE_SOURCES.items()},
                           "training_enumerations": {key: in_runs(path).relative_to(ROOT).as_posix()
                                                     for key, path in MAZE_ENUMERATIONS.items()},
                           "heldout_enumerations": enum_sources, "direct": direct_sources},
               "policy": {"path": "path lengths are normalized to each size's target; path means omit generation failures",
                          "fitness": "generation failures score zero; group statistics summarize exemplar means",
                          "rank": "same seeds 30–59 across sizes; 8x8 optima chosen using seeds 0–29; missing full 32x32 "
                                  "tables use a fixed uniform sample, with percentile equal to one minus the share strictly better",
                          "direct": "1,000 scores per size and search seed; nearest neighbor repeats each 8x8 tile",
                          "uniform": "the same random training-independent 4x4 inputs across sizes (NumPy seed 2028)"}}
    write_csv(output / "per_exemplar.csv", rows)
    write_json(output / "summary.json", summary)
    plot(output / "cross_size.png", groups)
    files = ["summary.json", "per_exemplar.csv", "cross_size.png"]
    if rank_rows:
        write_csv(output / "rank_sample.csv", rank_rows)
        files.append("rank_sample.csv")
    archive_files(output, args.record_dir, "e25_maze_cross_size", *files)
    print(f"{output.relative_to(ROOT)}: {len(rows)} exemplar-size rows, {len(levels)} distinct WFC levels")


if __name__ == "__main__":
    main()
