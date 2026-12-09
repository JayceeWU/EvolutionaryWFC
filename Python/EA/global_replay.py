"""E20–E22 supplements from the original held-out panels.

Replay only over-budget Zelda levels without a repair cap, attach repaired path lengths to every
Maze row, and compute reliability using the exemplar as the sampling unit.
"""
import argparse
import csv
import json
import shlex
import subprocess
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

from . import global_processing as gp
from .common import ROOT, RUNS, in_runs, record, write_csv


FIELDS = ("pipeline", "symmetry", "group", "index")


def read_levels(path):
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        for field in row:
            if field in ("symmetry", "index", "gen_seed", "windows", "regions") or field.endswith(
                    ("cost", "violations", "path")):
                row[field] = int(row[field]) if row[field] else None
            elif field.endswith(("score", "play")):
                row[field] = float(row[field])
            elif field == "raw_pass" or field.endswith("solvable"):
                row[field] = row[field] == "True"
    return rows


def case_key(record):
    return tuple(record[field] for field in FIELDS)


def cases(domain, exemplars, direct_folder):
    out = {case_key(ex): {k: ex[k] for k in ("genotype", "wfc")} | {"domain": domain}
           for ex in exemplars}
    for run in gp.load_source_direct(in_runs(direct_folder))[1]:
        key = ("maze" if domain == "maze" else "standard", 0, "D", run["seed"])
        out[key] = {"level": run["best"]["genotype"], "domain": domain}
    return out


def replay(executable, workers, sources, rows, selected):
    """Regenerate the selected rows with the Go globalcheck command; yield (row, result) pairs."""
    groups = defaultdict(list)
    for row in rows:
        if selected(row):
            groups[case_key(row)].append(row)
    sent = [(sources[key] | {"seeds": [row["gen_seed"] for row in batch if row["gen_seed"] is not None]}, batch)
            for key, batch in groups.items()]
    process = subprocess.run([str(executable), "-workers", str(workers)], check=True, encoding="utf-8",
                             input=json.dumps([job for job, _ in sent]), stdout=subprocess.PIPE)
    for (_, batch), results in zip(sent, json.loads(process.stdout)):
        yield from zip(batch, results)


def by_condition(rows):
    conditions = defaultdict(list)
    for row in rows:
        conditions["/".join(map(str, case_key(row)[:3]))].append(row)
    return dict(sorted(conditions.items()))


def budget_stats(rows, budget):
    accepted = [row for row in rows if row["full_solvable"] and row["full_cost"] is not None and
                (budget is None or row["full_cost"] <= budget)]
    ids = {id(row) for row in accepted}
    return {
        "pass_rate": len(accepted) / len(rows),
        "play_positive": gp.fraction([(row["full_play"] if id(row) in ids else row["raw_play"]) > 0 for row in rows]),
        "score_mean": gp.fraction([row["full_score"] if id(row) in ids else row["raw_score"] for row in rows]),
        "cost_on_pass": gp.quantiles([row["full_cost"] for row in accepted]),
        "broken_window_share_on_edit": gp.fraction([row["full_violations"] / row["windows"]
                                                    for row in accepted if row["full_cost"] and row["symmetry"]]),
    }


def zelda_supplement(rows, executable, workers):
    sources = cases("zelda", gp.zelda_exemplars(), gp.ZELDA_DIRECT)
    for row in rows:
        row.update({f"full_{field}": row[field] for field in ("process", "cost", "score", "play", "solvable",
                                                              "violations")})
    count = 0
    for row, result in replay(executable, workers, sources, rows, lambda r: r["process"] == "over_budget"):
        row.update({f"full_{field}": result[field] for field in ("process", "cost", "score", "play", "solvable",
                                                               "violations")})
        count += 1
    return {
        "rows": len(rows), "replayed": count, "checked_seeds": gp.SEEDS,
        "groups": {key: {("unlimited" if b is None else str(b)): budget_stats(batch, b)
                         for b in (0, 2, 4, 8, 16, 32, None)}
                   for key, batch in by_condition(rows).items() if not key.startswith("placement/")},
    }


def maze_supplement(rows, executable, workers):
    sources = cases("maze", gp.maze_exemplars(), gp.MAZE_DIRECT)
    for row, result in replay(executable, workers, sources, rows, lambda r: True):
        row.update({field: result[field] for field in ("carve_path", "fill_path")})
    return {
        "rows": len(rows), "checked_seeds": gp.SEEDS,
        "groups": {
            key: {strategy: {
                "path_median_on_success": float(np.median(paths)) if (paths := [
                    row[f"{strategy}_path"] for row in batch if row[f"{strategy}_path"] is not None]) else None,
                "path_pass": {str(t): gp.fraction([row[f"{strategy}_path"] is not None and
                                                  row[f"{strategy}_path"] >= t for row in batch])
                              for t in (16, 24, 32)},
            } for strategy in ("carve", "fill")}
            for key, batch in by_condition(rows).items()
        },
    }


def paired_difference(values, baseline):
    diff = np.asarray(values) - np.asarray(baseline)
    draws = np.random.default_rng(2026).choice(diff, (10000, len(diff))).mean(axis=1)
    return {"difference": float(diff.mean()), "ci95": np.quantile(draws, [.025, .975]).tolist()}


def success_tests(pipeline):
    if pipeline == "maze":
        return {
            "connected": lambda row: row["raw_pass"],
            **{f"path_{t}": lambda row, t=t: row["raw_pass"] and row["path"] >= t for t in (16, 24, 32)},
            **{f"{strategy}_within_2": lambda row, strategy=strategy: row[f"{strategy}_cost"] is not None and
               row[f"{strategy}_cost"] <= 2 for strategy in ("carve", "fill")},
            **{f"{strategy}_path_{t}": lambda row, strategy=strategy, t=t: row[f"{strategy}_path"] is not None and
               row[f"{strategy}_path"] >= t for strategy in ("carve", "fill") for t in (16, 24, 32)},
        }
    if pipeline == "placement":
        return {"raw": lambda row: row["raw_solvable"], "placed": lambda row: row["solvable"]}
    return {
        "raw": lambda row: row["raw_solvable"],
        **{f"repair_{b}": lambda row, b=b: row["full_solvable"] and row["full_cost"] is not None and
           row["full_cost"] <= b for b in gp.ZELDA_BUDGETS},
        "repair_unlimited": lambda row: row["full_solvable"],
    }


def reliability(rows):
    conditions = {}
    exemplar_rows = []
    by_pipeline = defaultdict(list)
    for row in rows:
        by_pipeline[(row["pipeline"], row["symmetry"])].append(row)
    for (pipeline, symmetry), batch in sorted(by_pipeline.items()):
        counts = defaultdict(int)
        for row in batch:
            counts[row["group"], row["index"]] += 1
        baseline = None
        for name, passed in success_tests(pipeline).items():
            rates = gp.per_exemplar(batch, passed)
            if baseline is None:
                baseline = rates
            groups = sorted({group for group, _ in rates})
            summaries = {}
            for group in groups:
                keys = sorted(key for key in rates if key[0] == group)
                p = [rates[key] for key in keys]
                summaries[group] = gp.retries(p)
                if name not in ("raw", "connected"):
                    summaries[group]["minus_raw"] = paired_difference(p, [baseline[key] for key in keys])
                exemplar_rows += [{"pipeline": pipeline, "symmetry": symmetry, "metric": name,
                                   "group": g, "index": i, "attempts": counts[g, i], "p": rates[g, i],
                                   "expected_attempts": 1 / rates[g, i] if rates[g, i] else None}
                                  for g, i in keys]
            conditions[f"{pipeline}/{symmetry}/{name}"] = {
                "groups": summaries, "comparisons": gp.comparisons(rates, name)}
    return {"groups": conditions, "exemplar_metrics": len(exemplar_rows)}, exemplar_rows


def run(output, executable, workers, record_dir, zelda_source, maze_source, command):
    names = ("e20_zelda_unlimited", "e21_maze_repair_paths", "e22_reliability")
    names_and_dirs = [(name, output / name) for name in names]
    for _, folder in names_and_dirs:
        folder.mkdir(parents=True)
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    zelda_rows = read_levels(zelda_source / "per_level.csv")
    maze_rows = read_levels(maze_source / "per_level.csv")
    zelda = zelda_supplement(zelda_rows, executable, workers)
    maze = maze_supplement(maze_rows, executable, workers)
    rel, exemplars = reliability(zelda_rows + maze_rows)
    artifacts = (
        (zelda, zelda_rows, "per_level.csv", (), "Uncapped Zelda repair on the original E20 panel"),
        (maze, maze_rows, "per_level.csv", (), "Post-repair Maze paths on the original E21 panel"),
        (rel, exemplars, "per_exemplar.csv", ("per_exemplar.csv",), "E22 per-exemplar qualification and retries"),
    )
    for (name, folder), (summary, rows, table, files, note) in zip(names_and_dirs, artifacts):
        write_csv(folder / table, rows)
        record(folder, record_dir, name, summary | {
            "note": note, "started": started, "finished": datetime.now().astimezone().isoformat(timespec="seconds"),
            "output": folder.resolve().relative_to(ROOT).as_posix(),
            "sources": [p.resolve().relative_to(ROOT).as_posix() for p in (zelda_source, maze_source)],
        }, files, command)
    print(f"Replayed {zelda['replayed']:,} Zelda levels and {len(maze_rows):,} Maze levels. "
          f"Computed {len(exemplars):,} per-exemplar reliability records.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--go", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--record-dir", type=Path)
    parser.add_argument("--zelda-source", type=Path, default=RUNS / "e20_zelda_global_processing")
    parser.add_argument("--maze-source", type=Path, default=RUNS / "e21_maze_repair")
    args = parser.parse_args()
    command = shlex.join(["python", "-m", "Python.EA.global_replay", *sys.argv[1:]])
    run(args.output, args.go.resolve(), args.workers, args.record_dir, args.zelda_source, args.maze_source, command)


if __name__ == "__main__":
    main()
