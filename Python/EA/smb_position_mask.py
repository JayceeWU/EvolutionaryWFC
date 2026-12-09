"""E47 pilot of output tile masks on the first ten frozen E31 SMB elites."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from importlib.metadata import version
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from Python.WFC import Config, generate
from Python.WFC.core import build_catalog
from .benchmark_domains import Job
from .smb_diagnostics import DEFAULT_SOURCE, PROBLEM, SHAPE, SPLIT, clear_top, fix_pipes_and_enemies, inspect_encoded_level, noise_limits
from .common import read_json, write_csv, write_json


CONFIG = Config()
ELITES = range(10)
BLOCK = 20
START = 37000
ARMS = ("baseline", "mask")
AIR, GROUND = 0, 1
TOP_ROWS, GROUND_EDGE = 4, 4


def position_mask():
    h, w = SHAPE
    sky = {(y, x): (AIR,) for y in range(TOP_ROWS) for x in range(w)}
    ground = {(h - 1, x): (GROUND,) if x < GROUND_EDGE or x >= w - GROUND_EDGE else (AIR, GROUND)
              for x in range(w)}
    return sky | ground


def freeze_inputs(source):
    rows = []
    for seed in ELITES:
        job = Job(PROBLEM, "ea", 4, 1, seed)
        checkpoint = source / "checkpoints" / f"{job.key}.json"
        rows.append({"search_seed": seed, "genotype": read_json(checkpoint)["search"]["best"]["genotype"],
                     "checkpoint": checkpoint.relative_to(source).as_posix()})
    return {"problem": PROBLEM, "shape": list(SHAPE), "wfc": asdict(CONFIG), "elites": rows}


def catalog_audit(frozen):
    """Check the necessary horizontal overlap for either fixed-ground edge."""
    rows = []
    for elite in frozen["elites"]:
        patterns = build_catalog(elite["genotype"], CONFIG).patterns
        transitions = sorted({(int(p[0, 0]), int(p[0, 1])) for p in patterns if np.all(p[1] == GROUND)})
        reachable = {left for left, _ in transitions}
        for _ in range(GROUND_EDGE - 1):
            reachable = {right for left, right in transitions if left in reachable}
        rows.append({"search_seed": elite["search_seed"], "uniform_air_pattern": bool(np.any(np.all(patterns == AIR, axis=(1, 2)))),
                     "tiles_above_ground_pairs": [list(pair) for pair in transitions],
                     "ground_edge_supported": bool(reachable)})
    return {"scope": "Descriptive catalog check after the pilot",
            "criterion": "A four-ground edge needs three adjacent bottom-ground windows with matching upper tiles at each overlap.",
            "elites": rows}


def evaluate_elite(elite, seeds=None):
    search_seed = elite["search_seed"]
    if seeds is None:
        start = START + BLOCK * search_seed
        seeds = range(start, start + BLOCK)
    mask = position_mask()
    rows = []
    for seed in seeds:
        for arm in ARMS:
            result = generate(elite["genotype"], output_shape=SHAPE, seed=seed, config=CONFIG,
                              output_mask=mask if arm == "mask" else None)
            row = {"arm": arm, "search_seed": search_seed, "generation_seed": seed, "status": result.status,
                   "steps": result.steps, "wfc_seconds": result.elapsed_seconds,
                   "simulator_entered": False, "completed": False, "native_pass": False, "quality": 0.0}
            if result.grid is not None:
                raw = result.grid
                repaired = fix_pipes_and_enemies(clear_top(raw)).astype(np.uint8)
                inspected = inspect_encoded_level(repaired.tobytes())
                row.update(inspected, completed=inspected["simulator_entered"] and inspected["completion"] >= 1,
                           edits=int(np.count_nonzero(raw != repaired)),
                           raw_mask_violations=sum(raw[cell] not in tiles for cell, tiles in mask.items()))
            rows.append(row)
    return rows


def totals(rows):
    generated = [row for row in rows if row["status"] == "success"]
    attempts = len(rows)
    counts = dict(Counter(row["status"] for row in rows))
    entered = sum(row["simulator_entered"] for row in rows)
    completed = sum(row["completed"] for row in rows)
    row_failures = [sum(row[f"noise_row_{i}"] > 0 for row in generated) for i in range(SHAPE[0])]
    return {"attempts": attempts, "generated": len(generated), "generation_status": counts,
            "simulator_entries": entered, "completions": completed, "entry_rate": entered / attempts,
            "completion_rate": completed / attempts, "contradiction_rate": counts.get("contradiction", 0) / attempts,
            "native_passes": sum(row["native_pass"] for row in rows),
            "failed_gates": {g: sum(not row[f"pass_{g}"] for row in generated) for g in SPLIT},
            "native_transition_limit_failures_by_row": row_failures,
            "simulator_status": dict(Counter(row["simulator_status"] for row in generated if row["simulator_entered"]))}


def gate(rows):
    def by_seed(arm):
        return {(row["search_seed"], row["generation_seed"]): row for row in rows if row["arm"] == arm}

    control, candidate = (by_seed(arm) for arm in ARMS)
    pairs = [(candidate[key], control[key]) for key in control]
    changes = {metric: {"gained": sum(a[metric] and not b[metric] for a, b in pairs),
                        "lost": sum(b[metric] and not a[metric] for a, b in pairs)}
               for metric in ("simulator_entered", "completed")}
    new_elites = sorted({a["search_seed"] for a, b in pairs if a["completed"] and not b["completed"]})
    entry = changes["simulator_entered"]["gained"] - changes["simulator_entered"]["lost"]
    completion = changes["completed"]["gained"] - changes["completed"]["lost"]
    contradiction = sum(int(a["status"] == "contradiction") - int(b["status"] == "contradiction") for a, b in pairs)
    attempts = len(pairs)
    # Integer comparisons put an exact difference at a boundary on the intended side of the gate.
    conditions = {"entry_gain_at_least_5pp": entry * 100 >= attempts * 5,
                  "completion_gain_at_least_1pp": completion * 100 >= attempts,
                  "new_completions_from_at_least_two_elites": len(new_elites) >= 2,
                  "contradiction_increase_at_most_5pp": contradiction * 100 <= attempts * 5}
    return {"passed": all(conditions.values()), "conditions": conditions,
            "entry_change_pp": 100 * entry / attempts, "completion_change_pp": 100 * completion / attempts,
            "contradiction_change_pp": 100 * contradiction / attempts,
            "paired_transitions": changes, "search_seeds_with_new_completions": new_elites}


def run(frozen, output, workers=1):
    start = perf_counter()
    if workers == 1:
        blocks = [evaluate_elite(elite) for elite in frozen["elites"]]
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            blocks = list(pool.map(evaluate_elite, frozen["elites"]))
    rows = [row for block in blocks for row in block]
    grouped = {arm: totals([row for row in rows if row["arm"] == arm]) for arm in ARMS}
    per_seed = []
    for elite, panel in zip(ELITES, blocks, strict=True):
        for arm in ARMS:
            counts = totals([row for row in panel if row["arm"] == arm])
            per_seed.append({"arm": arm, "search_seed": elite,
                             **{name: counts[name] for name in ("attempts", "generated", "simulator_entries",
                                                               "completions", "contradiction_rate")},
                             "lower_noise_failures": counts["failed_gates"]["lower_noise"]})
    summary = {"wfc": asdict(CONFIG), "pcg_benchmark": version("pcg-benchmark"),
               "output_shape": list(SHAPE), "search_seeds": list(ELITES),
               "generation_seeds": [START, START + len(ELITES) * BLOCK - 1], "generation_attempts_per_elite": BLOCK,
               "mask": {"top_rows_air": TOP_ROWS, "bottom_edge_ground": GROUND_EDGE, "bottom_center_allowed": [AIR, GROUND]},
               "output_repair": "E33 combined in both arms", "gate_denominator": "all attempts",
               "row_failure_denominator": "successful WFC generations only, after repair",
               "native_row_transition_count_limits": noise_limits()[1].tolist(), "groups": grouped,
               "pilot_gate": gate(rows), "elapsed_seconds": perf_counter() - start}
    output.mkdir(parents=True)
    write_csv(output / "per_level.csv", rows)
    write_csv(output / "per_seed.csv", per_seed)
    write_json(output / "frozen_inputs.json", frozen)
    write_json(output / "summary.json", summary)
    write_json(output / "catalog_audit.json", catalog_audit(frozen))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--source", type=Path, help="E31 output directory (default: runs/e31_benchmark_domains)")
    inputs.add_argument("--frozen-inputs", type=Path, help="reuse archived E31 champion genotypes")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    frozen = (read_json(args.frozen_inputs) if args.frozen_inputs else
              freeze_inputs((args.source or DEFAULT_SOURCE).resolve()))
    summary = run(frozen, args.output.resolve(), args.workers)
    print(json.dumps(summary["pilot_gate"], indent=2))


if __name__ == "__main__":
    main()
