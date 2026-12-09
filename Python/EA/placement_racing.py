"""E46: benchmark single, fixed-five and racing Zelda placement search under equal budgets."""

import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
import platform
import subprocess

import numpy as np

from Python.globalfix import check as check_zelda
from .adaptive import search_config
from .placement_increment import CONFIG, DOMAIN, WFC, method_summary, run_go, summarize_block
from .common import atomic_json, git_state, read_json, ROOT, write_csv


SEARCH_SEEDS = tuple(range(27000, 27060))
GENERATION_START = 28000
ATTEMPTS = 100
BUDGET = 1000
SEARCH_METHODS = ("single", "fixed5", "racing")
METHODS = (*SEARCH_METHODS, "uniform", "direct")


def configs(budget):
    return {"single": replace(CONFIG, generations=budget // 10),
            "fixed5": replace(CONFIG, generations=budget // 50, repeats=5),
            "racing": search_config(budget, WFC)}


def rotated(methods, seed):
    offset = seed % len(methods)
    return methods[offset:] + methods[:offset]


def search_blocks(folder, executable, seeds, budget):
    """Run the timed search blocks, skipping blocks already on disk so an interrupted run can resume."""
    folder.mkdir(exist_ok=True)
    blocks = {seed: read_json(folder / f"{seed}.json") for seed in seeds if (folder / f"{seed}.json").exists()}
    missing = [seed for seed in seeds if seed not in blocks]
    if not missing:
        return blocks
    command = [str(executable)]
    with subprocess.Popen(command, cwd=ROOT, env={**os.environ, "GOMAXPROCS": "1"}, encoding="utf-8",
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        try:
            process.stdin.write(json.dumps({"seeds": missing, "budget": budget}))
            process.stdin.close()
            for seed in missing:
                line = process.stdout.readline()
                if not line:
                    raise RuntimeError(f"search ended before seed {seed} (exit {process.wait()})")
                block = json.loads(line)
                atomic_json(folder / f"{seed}.json", block)
                blocks[seed] = block
                if len(blocks) % 5 == 0 or len(blocks) == len(seeds):
                    print(f"Completed {len(blocks)}/{len(seeds)} search blocks", flush=True)
            if code := process.wait():
                raise subprocess.CalledProcessError(code, command)
        except BaseException:
            if process.poll() is None:
                process.terminate()
            raise
    return blocks


def tasks(blocks, seeds, generation_start, attempts):
    for index, seed in enumerate(seeds):
        first = generation_start + index * attempts
        panel = list(range(first, first + attempts))
        selected = {row["method"]: row["run"] for row in blocks[seed]["searches"]}
        for method in rotated(METHODS, seed):
            selection = {}
            if method == "uniform":
                task = {"uniform_seed": seed, "seeds": panel}
            elif method == "direct":
                task = {"direct": True, "seeds": panel}
            else:
                run = selected[method]
                genotype = run["best"]["genotype"]
                task = {"genotype": genotype, "seeds": panel}
                selection = {"genotype": genotype, "search_fitness": run["best"]["fitness"],
                             "setup_seconds": run["elapsed_seconds"], "search_evaluations": run["evaluations"]}
            yield (method, seed), task, selection


def path_stats(values):
    if not values:
        return None
    p10, median, p90 = np.quantile(values, [.1, .5, .9]).tolist()
    return {"mean": float(np.mean(values)), "median": median, "p10": p10, "p90": p90}


def summarize(task_list, results):
    groups = {method: [] for method in METHODS}
    paths = {method: {"player_key": [], "key_door": []} for method in METHODS}
    attempts = []
    for (key, _, selection), rows in zip(task_list, results, strict=True):
        group, audit = summarize_block(key, rows, selection)
        method, _ = key
        lengths = {path: [] for path in paths[method]}
        for attempt, row in zip(audit, rows, strict=True):
            info = check_zelda(row["placed"]) if row["solvable"] else None
            for path in lengths:
                attempt[path] = info[path] if info is not None else None
                if info is not None:
                    lengths[path].append(info[path])
        for path, values in lengths.items():
            group[f"{path}_mean"] = float(np.mean(values)) if values else None
            paths[method][path].extend(values)
        groups[method].append(group)
        attempts.extend(audit)
    for group in groups.values():
        group.sort(key=lambda row: row["group_seed"])
    methods = {method: {**method_summary(groups[method]),
                        "path_lengths_qualified_only": {path: path_stats(values) for path, values in paths[method].items()}}
               for method in METHODS}
    return groups, methods, attempts


def comparisons(groups, methods):
    draws = np.random.default_rng(2026).integers(0, len(groups["single"]), size=(10000, len(groups["single"])))
    rates = {}
    for method, rows in groups.items():
        counts = np.array([row["distinct_qualified"] for row in rows])
        times = np.array([row["total_seconds"] for row in rows])
        rates[method] = counts[draws].sum(axis=1) / times[draws].sum(axis=1)
    baseline = methods["single"]["unique_per_second"]
    return {method: {"difference": methods[method]["unique_per_second"] - baseline,
                     "relative_improvement": methods[method]["unique_per_second"] / baseline - 1 if baseline else None,
                     "ci95": np.quantile(rates[method] - rates["single"], [.025, .975]).tolist()}
            for method in ("fixed5", "racing")}


def experiment(output, go_search, go_panel, *, seeds=SEARCH_SEEDS,
               generation_start=GENERATION_START, attempts=ATTEMPTS, budget=BUDGET):
    output, go_search, go_panel = (Path(path).resolve() for path in (output, go_search, go_panel))
    output.mkdir(parents=True, exist_ok=True)
    metadata = {"search_seeds": list(seeds), "first_generation_seed": generation_start,
                "attempts_per_group": attempts, "search_budget": budget, "domain": DOMAIN,
                "search_config": {method: config.metadata() for method, config in configs(budget).items()},
                "search_order": "cyclic rotation by search seed modulo three",
                "deployment_order": "cyclic rotation by search seed modulo five"}
    manifest = output / "manifest.json"
    if not manifest.exists():
        version = subprocess.run(["go", "version"], capture_output=True, check=True, encoding="utf-8").stdout.strip()
        atomic_json(manifest, {"experiment": metadata, "git": git_state(), "go": version,
                               "platform": platform.platform(), "processor": platform.processor(),
                               "logical_cpu_count": os.cpu_count(), "GOMAXPROCS": 1})
    blocks = search_blocks(output / "search", go_search, seeds, budget)
    task_list = list(tasks(blocks, seeds, generation_start, attempts))
    replay = output / "panel.json"
    if not replay.exists():
        print(f"Generating {len(task_list) * attempts:,} deployment maps", flush=True)
        pending = replay.with_suffix(".tmp")
        with pending.open("w", encoding="utf-8") as stream:
            run_go([str(go_panel)], input=json.dumps([task for _, task, _ in task_list]), stdout=stream)
        pending.replace(replay)
    print("Timed search and deployment complete. Summarizing results.", flush=True)
    groups, methods, rows = summarize(task_list, read_json(replay))
    result = {"name": "e46_zelda_placement_racing", "methods": methods,
              "contrasts_vs_single": comparisons(groups, methods),
              "primary": "racing minus single, D4-distinct statically solvable maps per second including search",
              "practical_threshold_relative": .10,
              "interval_note": "Nominal paired 95% group-bootstrap intervals (10,000 draws, RNG 2026)"}
    write_csv(output / "per_group.csv", [row for method in METHODS for row in groups[method]])
    write_csv(output / "attempts.csv", rows)
    atomic_json(output / "summary.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--go-search", type=Path, required=True)
    parser.add_argument("--go-panel", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = experiment(args.output, args.go_search, args.go_panel)
    for method, row in result["methods"].items():
        print(f"{method}: {row['qualified']}/{row['attempts']} qualified, {row['unique_per_second']:.2f} per second with preparation")


if __name__ == "__main__":
    main()
