"""E26: same-machine timing and expected cost per qualified level at a 1,000-call search budget."""
import argparse
import json
import math
import os
import platform
import shlex
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import global_processing as gp
from .compare_algorithms import direct_requirements
from .final_quality import Panel, load_source
from .global_replay import by_condition, case_key, cases, read_levels
from .go_final_quality import prefetch_go
from .run_algorithms import SEEDS, read_runs, searches
from .common import ROOT, RUNS, record, write_csv, write_json


MAZE_METRICS = ("connected", "path_16", "path_24", "path_32")
VOLUMES = (1, 10, 100, 1000, 10000)
SEARCH_SEEDS = (0, 6, 12, 18, 24)
GENERATE_SEEDS = (30, 44, 59)
ENUMERATION_SAMPLE = sorted(np.random.default_rng(2026).choice(65536, 256, replace=False).tolist())


@dataclass
class Condition:
    name: str
    domain: str
    symmetry: int
    levels: list
    rates: dict
    method: str = "ea"
    population: int = 10
    repeats: int = 1
    preset: str = "standard"
    pipeline: str = "raw"

    @property
    def search_key(self):
        return f"{self.domain}/s{self.symmetry}/{self.preset}/{self.method}/p{self.population}/k{self.repeats}"

    @property
    def direct_key(self):
        method = self.method if self.method not in ("uniform", "enumerate") else "ea"
        return f"{self.domain}/s0/standard/{method}/p{self.population}/k1"


def pass_rates(level_rows, metric_tests):
    return {metric: gp.per_exemplar(level_rows, test) for metric, test in metric_tests.items()}


def maze_tests(pipeline):
    if pipeline == "raw":
        return {"connected": lambda row: row["raw_pass"],
                **{f"path_{t}": lambda row, t=t: row["raw_pass"] and row["path"] >= t for t in (16, 24, 32)}}
    return {"connected": lambda row: row[f"{pipeline}_cost"] is not None,
            **{f"path_{t}": lambda row, t=t: row[f"{pipeline}_path"] is not None and row[f"{pipeline}_path"] >= t
               for t in (16, 24, 32)}}


def zelda_test(pipeline):
    if pipeline == "placement":
        return lambda row: row["solvable"]
    if pipeline == "repair8":
        return lambda row: row["full_solvable"] and row["full_cost"] is not None and row["full_cost"] <= 8
    return lambda row: row["raw_solvable"]


def processed_conditions(replay_dir):
    inputs = (
        ("maze", "e21_maze_repair_paths", gp.maze_exemplars, gp.MAZE_DIRECT),
        ("zelda", "e20_zelda_unlimited", gp.zelda_exemplars, gp.ZELDA_DIRECT),
    )
    for domain, source, exemplars, direct in inputs:
        sources = cases(domain, exemplars(), direct)
        rows = read_levels(replay_dir / source / "per_level.csv")
        for group_name, level_rows in by_condition(rows).items():
            preset, symmetry, group = group_name.split("/")
            symmetry = int(symmetry)
            if symmetry == 0:
                continue
            levels = {row["index"]: sources[case_key(row)]["genotype"] for row in level_rows}
            ids = sorted(levels)
            method = {"E": "ea", "R": "random", "U": "uniform", "T": "enumerate"}[group]
            if domain == "maze":
                pipelines = ("raw", "carve", "fill")
                preset = "standard"
            else:
                pipelines = {"standard": ("raw", "repair8"), "placement": ("placement",),
                             "repair_aware": ("repair8",)}[preset]
            for pipeline in pipelines:
                rates = pass_rates(level_rows, maze_tests(pipeline) if domain == "maze" else
                                   {"solvable": zelda_test(pipeline)})
                yield Condition(f"{domain}/{group_name}/{pipeline}", domain, symmetry, [levels[i] for i in ids],
                                {metric: [table[group, i] for i in ids] for metric, table in rates.items()},
                                method=method, preset=preset, pipeline=pipeline)


def direct_rates(domain, runs):
    outcomes = [direct_requirements(domain, r) for r in runs]
    if domain == "zelda":
        return {"solvable": [float(ok) for ok, _ in outcomes]}
    return {"connected": [float(ok) for ok, _ in outcomes],
            **{f"path_{t}": [float(ok and path >= t) for ok, path in outcomes] for t in (16, 24, 32)}}


def search_conditions(scorer, workers):
    inputs = []
    for search in searches():
        if search.budget == 1000:
            summary, methods = read_runs(search, search.folder, SEEDS)
            symmetry = 0 if search.representation == "direct" else search.symmetry
            for method, runs in methods.items():
                inputs.append((search.domain, symmetry, method, search.population, 1, summary, runs))
    for domain in ("maze", "zelda"):
        for repeats in (2, 5, 10):
            summary, methods = load_source(RUNS / f"go_e23_{domain}_symmetry8_repeats{repeats}")
            for method, runs in methods.items():
                inputs.append((domain, 8, method, 10, repeats, summary, runs))
    panel = Panel(gp.SEEDS)
    prefetch_go(panel, [(summary["domain"], r["best"]["genotype"], r["config"]["wfc"])
                        for _, symmetry, _, _, _, summary, runs in inputs if symmetry for r in runs], scorer, workers)
    for domain, symmetry, method, pop, repeats, summary, runs in inputs:
        genotypes = [run["best"]["genotype"] for run in runs]
        if symmetry:
            metrics = MAZE_METRICS if domain == "maze" else ("solvable",)
            counts = [panel.quality(summary["domain"], g, r["config"]["wfc"])["qualifications"]
                      for g, r in zip(genotypes, runs)]
            rates = {m: [c[m] / len(panel.seeds) for c in counts] for m in metrics}
        else:
            rates = direct_rates(domain, runs)
        condition = Condition("", domain, symmetry, genotypes, rates, method, pop, repeats)
        condition.name = condition.search_key
        yield condition


def sample_levels(condition):
    picks = np.linspace(0, len(condition.levels) - 1, min(12, len(condition.levels)), dtype=int)
    return [{"level": condition.levels[i], "seed": seed}
            for i in picks for seed in (GENERATE_SEEDS if condition.symmetry else (0,))]


def timing_jobs(conditions):
    jobs = {}
    for c in conditions:
        common = {"domain": c.domain, "symmetry": c.symmetry, "preset": c.preset, "method": c.method,
                  "population": c.population, "budget": 1000, "repeats": c.repeats}
        if c.method == "enumerate":
            key = f"{c.search_key}/setup"
            jobs.setdefault(key, {"name": key, "stage": "enumerate", "ids": ENUMERATION_SAMPLE,
                                  "seeds": list(range(30)), **common})
        elif c.method != "uniform":
            key = f"{c.search_key}/setup"
            jobs.setdefault(key, {"name": key, "stage": "search", "search_seeds": SEARCH_SEEDS, **common})
        stages = ("score", "attempt") if c.symmetry else ("score",)
        for stage in stages:
            key = f"{c.name}/{stage}"
            jobs[key] = {"name": key, "stage": stage, "samples": sample_levels(c), "pipeline": c.pipeline, **common}
    return list(jobs.values())


def measure(executable, jobs, timings):
    """Seconds per call for every job; jobs already in the timings file are not rerun, so a run resumes."""
    unique, aliases = {}, {}
    for job in jobs:
        if job["stage"] in ("score", "attempt"):
            operation = "preset" if job["stage"] == "score" else "pipeline"
            key = json.dumps([job[field] for field in ("stage", "domain", "symmetry", "samples", operation)],
                             sort_keys=True)
        else:
            key = job["name"]
        aliases[job["name"]] = unique.setdefault(key, job)["name"]
    observed = {}
    if timings.exists():
        with timings.open(encoding="utf-8") as stream:
            observed = {row["name"]: row for row in map(json.loads, stream)}
    queued = [job for job in unique.values() if job["name"] not in observed]
    if queued:
        env = os.environ | {"GOMAXPROCS": "1"}
        with timings.open("a", encoding="utf-8") as stream:
            subprocess.run([str(executable), "-repetitions", "5"], input=json.dumps(queued), text=True,
                           encoding="utf-8", stdout=stream, check=True, env=env)
        with timings.open(encoding="utf-8") as stream:
            observed = {row["name"]: row for row in map(json.loads, stream)}
    measured = {name: float(np.mean(row["seconds"])) / row["calls_per_pass"] for name, row in observed.items()}
    return {name: measured[actual] for name, actual in aliases.items()}, len(unique)


def per_success(attempt, rate):
    return attempt / rate if rate else None


def amortize(setup, attempt, direct):
    """One-time setup plus repeated attempts for a fixed eligible WFC exemplar."""
    volumes = {str(n): setup / n + attempt if attempt is not None else None for n in VOLUMES}
    beats_direct = max(1, math.ceil(setup / (direct - attempt))) if (
        direct is not None and attempt is not None and direct > attempt) else None
    return volumes, beats_direct


def analyze(conditions, times):
    baselines = {}
    for c in conditions:
        if c.symmetry == 0:
            elapsed = times[f"{c.search_key}/setup"]
            baselines[c.search_key] = {m: per_success(elapsed, np.mean(rates)) for m, rates in c.rates.items()}
    rows, exemplars, costs = [], [], {}
    for c in conditions:
        setup = 0.0 if c.method == "uniform" else times[f"{c.search_key}/setup"]
        if c.method == "enumerate":
            setup *= 65536
        attempt = times[f"{c.name}/attempt"] if c.symmetry else setup
        for metric, rates in c.rates.items():
            direct = baselines[c.direct_key][metric]
            fields = {"condition": c.name, "domain": c.domain, "symmetry": c.symmetry,
                      "method": c.method, "metric": metric, "pipeline": c.pipeline,
                      "setup_seconds": setup if c.symmetry else 0.0, "attempt_seconds": attempt,
                      "score_seconds": times[f"{c.name}/score"], "direct_seconds_per_qualified": direct}
            support = [p for p in rates if p > 0]
            if c.symmetry:
                values = []
                for index, p in enumerate(rates):
                    volumes, n = amortize(setup, per_success(attempt, p), direct)
                    values.append((volumes, n))
                    exemplars.append(fields | {"exemplar_order": index, "estimated_pass_rate": p,
                                               "break_even_n": n, **{f"seconds_at_{k}": v for k, v in volumes.items()}})
                finite = [n for _, n in values if n is not None]
                by_volume = {str(k): float(np.median(v)) if (v := [
                    levels[str(k)] for levels, _ in values if levels[str(k)] is not None]) else None for k in VOLUMES}
                costs[c.name, metric] = by_volume
            else:
                finite = []
                by_volume = {str(n): direct for n in VOLUMES}
            rows.append(fields | {"mean_pass_rate": float(np.mean(rates)), "observed_support_share": len(support)/len(rates),
                                  "finite_break_even_share": len(finite)/len(rates) if c.symmetry else None,
                                  "median_finite_break_even_n": float(np.median(finite)) if finite else None,
                                  **{f"seconds_at_{k}": v for k, v in by_volume.items()}})
    return rows, exemplars, costs


def plot(path, rows, costs):
    image = Image.new("RGB", (1120, 520), "white")
    draw = ImageDraw.Draw(image)
    font, title = ImageFont.load_default(15), ImageFont.load_default(19)
    palette = ((24, 97, 160), (189, 76, 33), (44, 125, 73))
    for col, (domain, metric) in enumerate((("maze", "connected"), ("zelda", "solvable"))):
        names = ((f"{domain}/maze/8/E/raw", f"{domain}/maze/8/E/carve", f"{domain}/maze/8/E/fill")
                 if domain == "maze" else
                 (f"{domain}/standard/8/E/repair8", f"{domain}/placement/8/E/placement",
                  f"{domain}/repair_aware/8/E/repair8"))
        labels = ("Raw WFC", "WFC + carve", "WFC + fill") if domain == "maze" else (
            "WFC + repair up to 8 edits", "WFC + placement", "Repair-aware EA + repair up to 8 edits")
        direct = next(r["direct_seconds_per_qualified"] for r in rows if r["condition"] == names[0] and r["metric"] == metric)
        data = [costs[name, metric] for name in names]
        shown = [v for line in data for v in line.values() if v is not None and v > 0]
        if direct:
            shown.append(direct)
        low, high = math.floor(math.log10(min(shown))), math.ceil(math.log10(max(shown)))
        high = max(low + 1, high)
        x0, y0, x1, y1 = col * 560 + 83, 65, (col + 1) * 560 - 35, 345
        x = lambda n: x0 + math.log10(n) * (x1-x0) / 4
        y = lambda q: y1 - (math.log10(q)-low) * (y1-y0) / (high-low)
        for exp in range(low, high + 1):
            draw.line((x0, y(10**exp), x1, y(10**exp)), fill=(229, 229, 229))
            draw.text((x0 - 10, y(10**exp)), f"{10**exp:g}", font=font, fill="black", anchor="rm")
        for n in VOLUMES:
            draw.text((x(n), y1+10), f"{n:,}", font=font, fill="black", anchor="mt")
        draw.rectangle((x0, y0, x1, y1), outline=(115, 115, 115))
        if direct:
            draw.line((x0, y(direct), x1, y(direct)), fill=(80, 80, 80), width=2)
        for i, (line, label, color) in enumerate(zip(data, labels, palette)):
            points = [(x(int(n)), y(cost)) for n, cost in line.items() if cost]
            if points:
                draw.line(points, fill=color, width=3)
            draw.text((x0, 401+i*24), label, font=font, fill=color)
        direct_label = "Direct EA · fresh search per attempt" if direct else "Direct EA · zero observed passes"
        draw.text((x0, 473), direct_label, font=font, fill=(80, 80, 80))
        draw.text(((x0+x1)/2, 35), domain.title() + " · seconds per qualified level", font=title, fill="black", anchor="mm")
        draw.text(((x0+x1)/2, 379), "Number of qualified levels", font=font, fill="black", anchor="mm")
    image.save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--go", type=Path, required=True)
    parser.add_argument("--go-scorer", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--replay", type=Path, default=RUNS / "e20_e22_replay")
    parser.add_argument("--record-dir", type=Path)
    parser.add_argument("--workers", type=int, default=4, help="preparation workers; timings run serially")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)  # reused on resume; result/ must be new
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    conditions = [*processed_conditions(args.replay), *search_conditions(args.go_scorer, args.workers)]
    jobs = timing_jobs(conditions)
    write_json(args.output / "jobs.json", jobs)
    times, timed_jobs = measure(args.go.resolve(), jobs, args.output / "timings.jsonl")
    rows, exemplars, costs = analyze(conditions, times)
    result = args.output / "result"
    result.mkdir()
    write_csv(result / "summary.csv", rows)
    write_csv(result / "per_exemplar.csv", exemplars)
    (result / "timings.jsonl").write_bytes((args.output / "timings.jsonl").read_bytes())
    plot(result / "amortization.png", rows, costs)
    summary = {
        "started": started, "note": "Go single-process timings and cost at the 1,000-call search budget",
        "output": result.resolve().relative_to(ROOT).as_posix(), "platform": platform.platform(),
        "cpu": platform.processor(), "timed_search_seeds": SEARCH_SEEDS, "timed_generation_seeds": GENERATE_SEEDS,
        "qualified_generation_seeds": gp.SEEDS, "repetitions": 5, "warmup_passes": 1, "budget": 1000,
        "search_setup": "mean of five search seeds; T extrapolates from 256 uniformly sampled genotype IDs (rng 2026)",
        "attempt_cost": "mean of five timed passes over fixed genotype and generation-seed samples",
        "expected_levels": "per fixed WFC exemplar: setup/N + mean attempt cost/p; direct: fresh search and check per attempt",
        "zero_success": "no finite point estimate; excluded from finite medians and counted in support share",
        "headline": {"condition_metrics": len(rows), "per_exemplar_metrics": len(exemplars), "timed_jobs": timed_jobs},
    }
    record(result, args.record_dir, "e26_cost_amortization", summary,
              ("summary.csv", "timings.jsonl", "amortization.png"),
              shlex.join(["python", "-m", "Python.EA.cost", *sys.argv[1:]]))
    print(f"E26: {len(rows)} condition/criterion combinations and {timed_jobs} timed operations.")


if __name__ == "__main__":
    main()
