"""E32 full 4x4 Binary enumeration at the native 28x28 Benchmark objective."""
import argparse
import csv
import json
import os
import subprocess
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import numpy as np

from .benchmark_domains import Job, environment
from .heldout import maze_id, rank_of
from .common import ROOT, RUNS, archive_files, git_state, read_json, stats, write_csv, write_json

NAME = "e32_native_binary_enumeration"
PROBLEM = "binary-large-v0"
SIZE, TARGET, GENOTYPES = 28, 56, 1 << 16
SYMMETRIES, STARTS, METHODS = (1, 8), (0, 30), ("ea", "random")
PANEL_SIZE = 30
PILOT_SIZE, PILOT_SEED = 32, 2060
E31 = RUNS / "e31_benchmark_domains"


def label(symmetry, start):
    return f"sym{symmetry}_seeds{start}_{start + PANEL_SIZE - 1}"


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def e31_jobs(folder, seeds=range(PANEL_SIZE)):
    for symmetry in SYMMETRIES:
        for method in METHODS:
            for seed in seeds:
                job = Job(PROBLEM, method, 4, symmetry, seed)
                yield read_json(folder / "checkpoints" / f"{job.key}.json")


def run_tables(output, executable, workers, *, symmetries=SYMMETRIES, starts=STARTS):
    """Enumerate the four tables, skipping tables already on disk; the enumerator resumes from its checkpoints."""
    for sym in symmetries:
        for start in starts:
            tag = label(sym, start)
            table, checkpoint = output / tag, output / "checkpoints" / tag
            if (table / "summary.json").is_file():
                continue
            print(f"[{now()}] Enumerating {tag} with {workers} Go workers", flush=True)
            subprocess.run([str(executable), "-size", str(SIZE), "-path-target", str(TARGET),
                            "-symmetry", str(sym), "-seed-range", f"{start}:{start + PANEL_SIZE}", "-metrics",
                            "-workers", str(workers), "-checkpoint-dir", str(checkpoint), "-output", str(table)],
                           check=True, cwd=ROOT, env=os.environ | {"GOMAXPROCS": str(workers)})


@lru_cache(maxsize=None)
def native_metrics(regions, path):
    qualified, score, _ = environment(PROBLEM).quality({"regions": regions, "path": path})
    return bool(qualified), float(score)


@dataclass
class Table:
    scores: np.ndarray
    totals: np.ndarray
    successful: np.ndarray
    connected: np.ndarray
    passes: np.ndarray


def read_native_table(folder, start):
    scores = np.empty((GENOTYPES, PANEL_SIZE), dtype=float)
    totals = np.empty(GENOTYPES, dtype=float)
    successful = np.empty((GENOTYPES, PANEL_SIZE), dtype=bool)
    connected = np.empty(GENOTYPES, dtype=int)
    passes = np.empty(GENOTYPES, dtype=int)
    seeds = range(start, start + PANEL_SIZE)
    with (folder / "scores.csv").open(encoding="utf-8", newline="") as scores_stream, \
            (folder / "metrics.csv").open(encoding="utf-8", newline="") as metrics_stream:
        score_rows, metric_rows = csv.reader(scores_stream), csv.reader(metrics_stream)
        next(score_rows), next(metric_rows)
        for index, row, metric in zip(range(GENOTYPES), score_rows, metric_rows, strict=True):
            failures, joined, passed = set(map(int, row[9].split())), 0, 0
            values = [float(x) for x in row[10:]]
            for j, (seed, region_text, path_text) in enumerate(zip(seeds, metric[1::2], metric[2::2])):
                successful[index, j] = seed not in failures
                if seed in failures:
                    continue
                regions = int(region_text)
                joined += regions == 1
                passed += native_metrics(regions, int(path_text))[0]
            scores[index], totals[index] = values, float(row[7])
            connected[index], passes[index] = joined, passed
    return Table(scores, totals, successful, connected, passes)


def summarize_table(table):
    counts = np.bincount(table.passes, minlength=PANEL_SIZE + 1)
    return {"ever_native_pass": int(np.count_nonzero(table.passes)),
            "always_native_pass": int(counts[PANEL_SIZE]), "pass_count_histogram": counts.tolist(),
            "full_space_mean_native_pass": float(table.passes.mean() / PANEL_SIZE),
            "full_space_mean_quality": float(table.totals.mean() / PANEL_SIZE),
            "one_region_frequency": float(table.connected.mean() / PANEL_SIZE),
            "generation_success_rate": float(table.successful.mean())}


def ranks(table, genotype):
    return {"quality_rank": rank_of(table.totals, genotype), "qualification_rank": rank_of(table.passes, genotype),
            "quality_tie_count": int(np.count_nonzero(table.totals == table.totals[genotype])),
            "qualification_tie_count": int(np.count_nonzero(table.passes == table.passes[genotype]))}


def describe(table, genotype):
    return {"genotype_id": int(genotype), "quality": float(table.totals[genotype] / PANEL_SIZE),
            "native_pass_count": int(table.passes[genotype]), "native_pass_rate": float(table.passes[genotype] / PANEL_SIZE),
            **ranks(table, genotype)}


def most_qualified(table):
    tied = np.flatnonzero(table.passes == table.passes.max())
    return tied, min(tied, key=lambda i: (-table.totals[i], int(i)))


def ceiling(train, test):
    tied, selected = most_qualified(train)
    test_ties, test_observed = most_qualified(test)
    return {"training_qualification_tied_ids": tied.tolist(), "train": describe(train, selected),
            "heldout": describe(test, selected), "heldout_pass_of_training_ties": stats(test.passes[tied] / PANEL_SIZE),
            "heldout_observed_maximum": {"qualification_tied_ids": test_ties.tolist(),
                                         "representative": describe(test, test_observed)},
            "ever_native_pass_across_both_panels": int(np.count_nonzero((train.passes > 0) | (test.passes > 0))),
            "always_native_pass_across_both_panels": int(np.count_nonzero((train.passes == PANEL_SIZE) & (test.passes == PANEL_SIZE)))}


def no_search(table, ids):
    return {"attempts": len(ids) * PANEL_SIZE, "native_pass": stats(table.passes[ids] / PANEL_SIZE),
            "quality": stats(table.totals[ids] / PANEL_SIZE),
            "generation_success_rate": float(table.successful[ids].mean())}


def archived_elites(tables, source):
    rows = []
    for record in e31_jobs(source):
        job = record["job"]
        train, table = tables[job["symmetry"], 0], tables[job["symmetry"], 30]
        genotype = maze_id(record["search"]["best"]["genotype"])
        train_metrics = {f"train_{key}": value for key, value in describe(train, genotype).items() if key != "genotype_id"}
        rows.append({"symmetry": job["symmetry"], "method": job["method"], "search_seed": job["seed"],
                     **describe(table, genotype), **train_metrics})
    metrics = ("quality", "native_pass_rate", "quality_rank", "qualification_rank")
    fields = (*metrics, *(f"train_{field}" for field in metrics))
    grouped = {}
    for sym in SYMMETRIES:
        for method in METHODS:
            subset = [row for row in rows if (row["symmetry"], row["method"]) == (sym, method)]
            grouped[f"sym{sym}/{method}"] = {field: stats([row[field] for row in subset]) for field in fields}
    return rows, grouped


def compare(input_path, output, record_dir, e31_path):
    tables, conditions = {}, {}
    for sym in SYMMETRIES:
        for start in STARTS:
            tag = label(sym, start)
            folder = input_path / tag
            raw = read_json(folder / "summary.json")
            tables[sym, start] = read_native_table(folder, start)
            conditions[tag] = {**summarize_table(tables[sym, start]), "source": folder.relative_to(ROOT).as_posix(),
                               "timing": raw["timing"], "checkpoint": raw["checkpoint"]}
    pilot = np.random.default_rng(PILOT_SEED).integers(2, size=(PILOT_SIZE, 4, 4))
    ids = [maze_id(grid) for grid in pilot]
    elites, groups = archived_elites(tables, e31_path)
    selected = {str(sym): ceiling(tables[sym, 0], tables[sym, 30]) for sym in SYMMETRIES}
    heldout = [row["heldout"]["native_pass_rate"] for row in selected.values()]
    summary = {"name": NAME, "finished": now(), "git": git_state(), "conditions": conditions,
               "training_selected_qualification_ceiling": selected,
               "preregistered_prediction": {"target": 0.30, "target_met": max(heldout) >= 0.30,
                                             "attenuating_threshold": 0.25,
                                             "both_at_or_below_attenuating_threshold": max(heldout) <= 0.25},
               "uniform_no_search_pilot": {"rng_seed": PILOT_SEED, "ids_in_draw_order": ids,
                                           "heldout": {str(sym): no_search(tables[sym, 30], ids) for sym in SYMMETRIES}},
               "e31": {"source": e31_path.relative_to(ROOT).as_posix(), "elites": len(elites), "groups": groups},
               "policy": {"native_pass": "successful, exactly one walkable region, and native path at least 56",
                          "selection": "training pass count, then exact fitness total, then ascending genotype ID",
                          "rank": "competition rank, ties share rank; score ranks use exact summed fitness",
                          "e31_rank": "held-out primary; generation seeds 0–29 are descriptive for the already frozen E31 elites",
                          "heldout_maximum": "description of the full held-out table, separate from the training-selected ceiling",
                          "pilot": "fixed E31 uniform 4x4 inputs, read from exhaustive seeds 30–59 without search"}}
    output.mkdir(parents=True)
    write_json(output / "summary.json", summary)
    write_csv(output / "e31_elite_ranks.csv", elites)
    archive_files(output, record_dir, NAME, "summary.json", "e31_elite_ranks.csv")
    print(json.dumps({"output": output.relative_to(ROOT).as_posix(), "tables": len(tables),
                      "generated_levels": len(tables) * GENOTYPES * PANEL_SIZE, "e31_elites": len(elites)}))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    children = parser.add_subparsers(dest="action", required=True)
    run = children.add_parser("run", help="run four 65,536-ID native Binary tables")
    run.add_argument("--enumerator", required=True, type=Path)
    run.add_argument("--workers", type=int, default=10)
    run.add_argument("--output", required=True, type=Path)
    run.add_argument("--symmetry", choices=SYMMETRIES, type=int)
    run.add_argument("--start", choices=STARTS, type=int, help="first seed in the 30-seed panel")
    summary = children.add_parser("compare", help="summarize the complete E32 tables")
    summary.add_argument("--tables", required=True, type=Path)
    summary.add_argument("--e31", type=Path, default=E31)
    summary.add_argument("--output", required=True, type=Path)
    summary.add_argument("--record-dir", type=Path)
    args = parser.parse_args(argv)
    output = args.output.resolve()
    if args.action == "run":
        run_tables(output, args.enumerator.resolve(), args.workers,
                   symmetries=SYMMETRIES if args.symmetry is None else (args.symmetry,),
                   starts=STARTS if args.start is None else (args.start,))
    else:
        compare(args.tables.resolve(), output, args.record_dir, args.e31.resolve())


if __name__ == "__main__":
    main()
