"""E45 Maze search with three objectives and independent paired held-out seed blocks."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess

import numpy as np

from .final_quality import Panel, genotype_key
from .go_final_quality import prefetch_go
from .reproduce_paper import CONFIG
from .common import git_state, ROOT, write_csv, write_json


ARMS = ("paper", "strict", "shaped")
CONFIG = replace(CONFIG, generations=20, repeats=5)
SEARCH_SEEDS = range(13000, 13060)
FIRST_GENERATION_SEED = 14000
ATTEMPTS = 200
COUNTS = ("connected", "path_16", "path_24", "path_32")


def build_tools(output):
    build = output / "build"
    build.mkdir()
    suffix = ".exe" if os.name == "nt" else ""
    tools = {name: build / f"{name}{suffix}" for name in ("mazequalification", "finalquality")}
    for name, executable in tools.items():
        subprocess.run(["go", "build", "-o", str(executable), f"./cmd/{name}"], cwd=ROOT / "Go", check=True)
    return tools


def go_search(executable, arm, seeds, config, workers):
    payload = {"objective": arm, "seeds": list(seeds), "generations": config.generations, "workers": workers}
    reply = subprocess.run([str(executable)], input=json.dumps(payload), stdout=subprocess.PIPE, check=True,
                           encoding="utf-8", env=os.environ | {"GOMAXPROCS": str(workers)})
    return json.loads(reply.stdout)


def heldout_block(runs, seed, scorer):
    lo = FIRST_GENERATION_SEED + ATTEMPTS * (seed - SEARCH_SEEDS.start)
    panel = Panel(range(lo, lo + ATTEMPTS))
    items = [("maze-path32", rec["run"]["best"]["genotype"], rec["run"]["config"]["wfc"])
             for rec in runs.values()]
    prefetch_go(panel, items, scorer, 1)
    rows = []
    for (arm, rec), item in zip(runs.items(), items, strict=True):
        quality = panel.quality(*item)
        trained = rec["run"]
        rows.append({"strategy": arm, "search_seed": seed, "genotype": genotype_key(item[1]),
                     "search_evaluations": trained["evaluations"], "training_hits": rec["training_hits"],
                     "search_fitness": trained["best"]["fitness"], "final_quality": quality["mean"],
                     "generation_seed_start": lo, "generation_seed_stop": lo + ATTEMPTS,
                     "generation_attempts": ATTEMPTS, "generated": round(quality["success_rate"] * ATTEMPTS),
                     **{key: quality["qualifications"][key] for key in COUNTS}})
    return rows


def summarize(rows):
    out = {}
    for arm in ARMS:
        group = [row for row in rows if row["strategy"] == arm]
        attempts = sum(row["generation_attempts"] for row in group)
        counts = {key: sum(row[key] for row in group) for key in ("generated", *COUNTS)}
        hit_blocks = sum(row["path_32"] > 0 for row in group)
        out[arm] = {"search_runs": len(group), "search_evaluations": sum(row["search_evaluations"] for row in group),
                    "training_hits": sum(row["training_hits"] for row in group), "generation_attempts": attempts,
                    "counts": counts, "rates": {key: value / attempts for key, value in counts.items()},
                    "elites_with_qualifying_map": hit_blocks,
                    "heldout_mean_paper_score": float(np.mean([row["final_quality"] for row in group]))}
        if hit_blocks == 0:
            out[arm]["any_hit_block_probability_upper95"] = 1 - 0.05 ** (1 / len(group))
    return out


def run_experiment(output, workers):
    output = Path(output).resolve()
    output.mkdir(parents=True)
    tools = build_tools(output)
    runs = {}
    for arm in ARMS:
        print(f"E45 search: {arm} ({len(SEARCH_SEEDS)} seeds)", flush=True)
        data = go_search(tools["mazequalification"], arm, SEARCH_SEEDS, CONFIG, workers)
        write_json(output / f"search_{arm}.json", data)
        runs[arm] = {rec["run"]["seed"]: rec for rec in data["records"]}
    print(f"E45 held-out: {len(SEARCH_SEEDS)} blocks × {ATTEMPTS} generations × {len(ARMS)} arms", flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        batches = pool.map(lambda seed: heldout_block({arm: runs[arm][seed] for arm in ARMS}, seed, tools["finalquality"]),
                           SEARCH_SEEDS)
        rows = [row for batch in batches for row in batch]
    groups = summarize(rows)
    manifest = {"search_config": CONFIG.metadata(), "search_seeds": list(SEARCH_SEEDS),
                "generation_seed_start": FIRST_GENERATION_SEED, "generation_attempts_per_elite": ATTEMPTS}
    summary = {"name": "e45_maze_qualification", "git": git_state(), "manifest": manifest,
               "primary": {"strategy": "shaped", "baseline": "paper", "metric": "path_32", "practical_difference": .01,
                           "observed_difference": groups["shaped"]["rates"]["path_32"] - groups["paper"]["rates"]["path_32"]},
               "groups": groups}
    write_csv(output / "per_seed.csv", rows)
    write_json(output / "summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    result = run_experiment(args.output, args.workers)
    print(json.dumps({arm: {"qualified": result["groups"][arm]["counts"]["path_32"],
                           "attempts": result["groups"][arm]["generation_attempts"]} for arm in ARMS}))


if __name__ == "__main__":
    main()
