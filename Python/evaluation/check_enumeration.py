"""Check a Go Maze enumeration (go run ./cmd/enumerate) against the Python implementation.

Every row and all summary result fields are reconstructed from scores.csv, including distributions
and full-enumeration shift classes. A sample of genotypes (the tied best, the top list and random IDs)
is regenerated with Python.evaluation.evaluate_maze. Invalid inputs produce a failed report with
skip_reason instead of attempting unsafe regeneration.

Usage: python -m Python.evaluation.check_enumeration --go runs/maze_enumeration_path32_seeds_0_29
       --output runs/maze_enumeration_path32_check
"""
import argparse
import csv
import hashlib
import json
import math
import platform
import sys
from functools import lru_cache
from pathlib import Path
from time import perf_counter

import numpy as np

from Python.WFC import Config
from .maze import MAZE_SIZE, evaluate_maze, maze_domain_name, maze_quality

ROOT = Path(__file__).resolve().parents[2]
MAX_LISTED_DIFFERENCES = 200
SUMMARY_ATOL = 1e-12


class InputError(ValueError):
    def __init__(self, path, message):
        super().__init__(message)
        self.path = path


def parse_json(data):
    def reject(value):
        raise ValueError(f"non-finite JSON number: {value}")
    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            reject(value)
        return number
    return json.loads(data.decode("utf-8"), parse_constant=reject, parse_float=finite_float)


def required(value, fields, path):
    if not isinstance(value, dict):
        raise InputError(path, "expected an object")
    missing = set(fields) - value.keys()
    if missing:
        raise InputError(path, "missing fields: " + ", ".join(sorted(missing)))


def validate_summary(summary):
    required(summary, ("seeds", "id_range", "config", "path_target", "top"), "summary")
    seeds = summary["seeds"]
    if (not isinstance(seeds, list) or not seeds
            or any(type(s) is not int or not 0 <= s < 2**64 for s in seeds)
            or len(set(seeds)) != len(seeds)):
        raise InputError("summary.seeds", "expected unique nonnegative uint64 seeds")
    span = summary["id_range"]
    if (not isinstance(span, list) or len(span) != 2 or any(type(v) is not int for v in span)
            or not 0 <= span[0] < span[1] <= 2**16):
        raise InputError("summary.id_range", "expected 0 <= START < STOP <= 65536")
    if summary["top"] is not None and not isinstance(summary["top"], list):
        raise InputError("summary.top", "expected a list or null")
    if "level_metrics" in summary and summary["level_metrics"] != "metrics.csv":
        raise InputError("summary.level_metrics", "expected metrics.csv")
    required(summary["config"], ("pattern_size", "input_periodic", "output_periodic", "symmetry", "max_steps"),
             "summary.config")
    try:
        config = Config(**summary["config"])
        size = summary.get("size", MAZE_SIZE)
        if config.pattern_size > min(4, size):
            raise ValueError("pattern_size must fit the 4x4 input and output")
    except (TypeError, ValueError) as error:
        raise InputError("summary.config", str(error)) from error


def genotype(genotype_id):
    """Row-major grid of format(id, "016b"): bit 15 is cell (0, 0), bit 0 is cell (3, 3)."""
    return np.array([int(bit) for bit in format(genotype_id, "016b")]).reshape(4, 4)


@lru_cache(maxsize=1)
def shift_classes():
    """Smallest ID among the 16 cyclic shifts of every genotype, and the number of distinct shifts."""
    ids = np.arange(2**16)
    grids = (ids[:, None] >> np.arange(15, -1, -1)) & 1
    grids = grids.reshape(-1, 4, 4)
    weights = 1 << np.arange(15, -1, -1)
    shifted = np.stack([(np.roll(grids, (-dy, -dx), axis=(1, 2)).reshape(-1, 16) * weights).sum(axis=1)
                        for dy in range(4) for dx in range(4)], axis=1)
    return shifted.min(axis=1), np.array([len(set(row)) for row in shifted.tolist()])


class Check:
    def __init__(self):
        self.differences = []
        self.count = 0

    def expect(self, condition, path, expected=None, actual=None):
        if not condition:
            self.count += 1
            if len(self.differences) < MAX_LISTED_DIFFERENCES:
                self.differences.append({"path": path, "expected": expected, "actual": actual})

    def compare(self, expected, actual, path, atol=0):
        if isinstance(expected, dict) and isinstance(actual, dict):
            for key, value in expected.items():
                if key not in actual:
                    self.expect(False, f"{path}.{key}", value, "missing field")
                else:
                    self.compare(value, actual[key], f"{path}.{key}", atol)
        elif isinstance(expected, list) and isinstance(actual, list):
            self.expect(len(expected) == len(actual), path + ".length", len(expected), len(actual))
            for i, (left, right) in enumerate(zip(expected, actual)):
                self.compare(left, right, f"{path}[{i}]", atol)
        elif isinstance(expected, float) and isinstance(actual, (int, float)) and type(actual) is not bool:
            self.expect(abs(expected - actual) <= atol, path, expected, actual)
        else:
            same_type = (type(expected) is type(actual) or
                         (type(expected) is int and type(actual) is float))
            self.expect(same_type and expected == actual, path, expected, actual)


def read_rows(path, seeds):
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        expected = ["id", "genotype", "rank", "class", "class_size", "mean", "std", "total", "success_rate",
                    "failed_seeds"] + [f"seed_{s}" for s in seeds]
        if header != expected:
            raise InputError("scores.csv.header", "empty file or unexpected header")
        rows = []
        for line, fields in enumerate(reader, 2):
            where = f"scores.csv.line_{line}"
            if len(fields) != len(expected):
                raise InputError(where, f"expected {len(expected)} columns, got {len(fields)}")
            try:
                row = {"id": int(fields[0]), "genotype": fields[1], "rank": int(fields[2]), "class": int(fields[3]),
                       "class_size": int(fields[4]), "mean": float(fields[5]), "std": float(fields[6]),
                       "total": float(fields[7]), "success_rate": float(fields[8]),
                       "failed": [int(s) for s in fields[9].split()],
                       "scores": np.array([float(v) for v in fields[10:]], dtype=float)}
            except ValueError as error:
                raise InputError(where, f"invalid numeric value: {error}") from error
            if not all(math.isfinite(float(v)) for v in (*row["scores"], row["mean"], row["std"], row["total"], row["success_rate"])):
                raise InputError(where, "all numeric values must be finite")
            if np.any((row["scores"] < 0) | (row["scores"] > 1)):
                raise InputError(where + ".scores", "Maze fitness must be in [0,1]")
            if len(set(row["failed"])) != len(row["failed"]) or any(s not in seeds for s in row["failed"]):
                raise InputError(where + ".failed_seeds", "failed seeds must be unique members of summary.seeds")
            rows.append(row)
    return rows


def describe(row):
    return {"id": row["id"], "genotype": format(row["id"], "016b"), "grid": genotype(row["id"]).tolist(),
            **{k: row[k] for k in ("rank", "class", "class_size", "mean", "std", "total", "success_rate")},
            "failed_seeds": row["failed"], "scores": row["scores"].tolist()}


def summarize_classes(rows, best, seed_count):
    groups = {}
    for row in rows:
        groups.setdefault(row["class"], []).append(row)
    stats, ranges = {}, []
    for key, members in groups.items():
        means = [r["mean"] for r in members]
        stats[key] = {"class": key, "size": len(members),
                      "pooled_mean": math.fsum(v for r in members for v in r["scores"]) / (len(members) * seed_count),
                      "member_means": means, "member_ids": [r["id"] for r in members],
                      "member_ranks": [r["rank"] for r in members],
                      "member_mean_range": max(means) - min(means),
                      "best_member_rank": min(r["rank"] for r in members)}
        if len(members) > 1:
            ranges.append(stats[key]["member_mean_range"])
    order = sorted(stats, key=lambda key: (-stats[key]["pooled_mean"], key))
    best_classes = list(dict.fromkeys(r["class"] for r in best))
    return {"classes": len(stats), "classes_of_best": [stats[key] for key in best_classes],
            "top_classes_by_pooled_mean": [stats[key] for key in order[:10]],
            "member_mean_range_quantiles": {f"{q:g}": float(np.quantile(ranges, q)) for q in (0.5, 0.9, 1)},
            "classes_with_several_members": len(ranges)}


def check_rows(summary, rows, check):
    """Derive all result fields from raw scores; return safe regeneration IDs or None."""
    seeds = summary["seeds"]
    start, stop = summary["id_range"]
    if [r["id"] for r in rows] != list(range(start, stop)):
        check.expect(False, "scores.csv.ids", [start, stop],
                     {"rows": len(rows), "unique_ids": len({r["id"] for r in rows})})
        return None
    canonical, sizes = shift_classes()
    derived = []
    for row in rows:
        scores = row["scores"]
        r = {**row, "genotype": format(row["id"], "016b"), "class": int(canonical[row["id"]]),
             "class_size": int(sizes[row["id"]]), "mean": float(np.mean(scores)),
             "std": float(np.std(scores)), "total": math.fsum(scores),
             "success_rate": (len(seeds) - len(row["failed"])) / len(seeds)}
        check.expect(all(scores[seeds.index(s)] == 0 for s in row["failed"]),
                     f"scores.csv.id_{row['id']}.failed_seeds", "failed seeds score 0", row["failed"])
        derived.append(r)
    order = sorted(derived, key=lambda r: (-r["total"], r["id"]))
    for pos, row in enumerate(order):
        row["rank"] = order[pos - 1]["rank"] if pos and row["total"] == order[pos - 1]["total"] else pos + 1
    for actual, expected in zip(rows, derived):
        for key in ("genotype", "rank", "class", "class_size", "mean", "std", "total", "success_rate"):
            check.compare(expected[key], actual[key], f"scores.csv.id_{actual['id']}.{key}")
    best = [r for r in order if r["total"] == order[0]["total"]]
    top = order[:len(summary["top"] or [])]
    wanted_best = {"count": len(best), "mean": best[0]["mean"], "total": best[0]["total"],
                   "genotypes": [describe(r) for r in best]}
    check.compare(wanted_best, summary.get("best"), "summary.best")
    check.compare([describe(r) for r in top], summary["top"] or [], "summary.top")
    failures = sum(len(r["failed"]) for r in rows)
    generations = len(rows) * len(seeds)
    check.compare(len(rows), summary.get("genotypes"), "summary.genotypes")
    check.compare(generations, summary.get("generations"), "summary.generations")
    check.compare(maze_domain_name(summary["path_target"], summary.get("size", MAZE_SIZE)),
                  summary.get("domain"), "summary.domain")
    check.compare(0, summary.get("failure_fitness"), "summary.failure_fitness")
    means = [r["mean"] for r in derived]
    distribution = {"mean_of_means": math.fsum(means) / len(means),
                    "mean_quantiles": {f"{q:g}": float(np.quantile(means, q))
                                       for q in (0, 0.25, 0.5, 0.75, 0.9, 0.99, 0.999, 1)},
                    "zero_total_genotypes": sum(r["total"] == 0 for r in derived),
                    "perfect_genotypes": sum(r["total"] == len(seeds) for r in derived),
                    "success_rate": (generations - failures) / generations,
                    "genotypes_with_failures": sum(bool(r["failed"]) for r in rows),
                    "genotypes_all_failed": sum(len(r["failed"]) == len(seeds) for r in rows)}
    check.compare(distribution, summary.get("distribution"), "summary.distribution", SUMMARY_ATOL)
    classes = None
    if summary["config"]["input_periodic"] and (start, stop) == (0, 2**16):
        classes = summarize_classes(derived, best, len(seeds))
    if "shift_classes" not in summary:
        check.expect(False, "summary.shift_classes", classes, "missing field")
    else:
        check.compare(classes, summary["shift_classes"], "summary.shift_classes", SUMMARY_ATOL)
    return list(dict.fromkeys(r["id"] for r in best + top))


def validate_outputs(outputs, seeds):
    if not isinstance(outputs, list):
        raise InputError("best_outputs", "expected a list")
    seen = set()
    for item in outputs:
        required(item, ("id", "genotype", "grid", "outputs"), "best_outputs")
        key = item["id"]
        if type(key) is not int or not 0 <= key < 2**16 or key in seen:
            raise InputError("best_outputs.ids", "expected unique genotype IDs in [0,65536)")
        seen.add(key)
        if not isinstance(item["outputs"], list) or len(item["outputs"]) != len(seeds):
            raise InputError(f"best_outputs.id_{key}.outputs", "expected one output per seed")
        for i, value in enumerate(item["outputs"]):
            where = f"best_outputs.id_{key}.outputs[{i}]"
            required(value, ("seed", "status", "fitness", "regions", "path", "grid"), where)
            if type(value["seed"]) is not int or not 0 <= value["seed"] < 2**64:
                raise InputError(where + ".seed", "expected a uint64 seed")


def read_metrics(path, summary, rows, ids, check):
    """Check all recorded regions and paths against the score formula; retain Python recheck IDs."""
    seeds, size = summary["seeds"], summary.get("size", MAZE_SIZE)
    expected = ["id", *(f"{metric}_{seed}" for seed in seeds for metric in ("regions", "path"))]
    wanted = set(ids)
    sampled = {}

    @lru_cache(maxsize=None)
    def fitness(regions, length):
        return maze_quality({"regions": regions, "path": length}, summary["path_target"], size)

    with path.open(newline="", encoding="utf-8") as stream:
        reader = csv.reader(stream)
        if next(reader, None) != expected:
            raise InputError("metrics.csv.header", "expected one ordered regions/path pair per seed")
        for row, fields in zip(rows, reader, strict=True):
            genotype_id = row["id"]
            where = f"metrics.csv.id_{genotype_id}"
            if len(fields) != len(expected) or fields[0] != str(genotype_id):
                raise InputError(where, "ID or metric columns do not match scores.csv")
            failed = set(row["failed"])
            pairs = []
            for index, (seed, a, b) in enumerate(zip(seeds, fields[1::2], fields[2::2], strict=True)):
                if seed in failed:
                    if a or b:
                        raise InputError(f"{where}.seed_{seed}", "failed generation must have blank metrics")
                    pairs.append((None, None))
                    continue
                regions, length = int(a), int(b)
                if not 0 <= regions <= size * size or not 0 <= length < size * size or (regions == 0 and length != 0):
                    raise InputError(f"{where}.seed_{seed}", "invalid region count or path length")
                actual = float(row["scores"][index])
                expected_score = fitness(regions, length)
                if actual != expected_score:
                    check.expect(False, f"{where}.seed_{seed}.fitness", expected_score, actual)
                pairs.append((regions, length))
            if genotype_id in wanted:
                sampled[genotype_id] = pairs
    return sampled


def recheck_with_python(summary, rows, outputs, ids, check, metrics=None):
    config, seeds, target = Config(**summary["config"]), summary["seeds"], summary["path_target"]
    size = summary.get("size", MAZE_SIZE)
    by_id = {r["id"]: r for r in rows}
    maps = {o["id"]: o for o in outputs}
    maximum = max(math.fsum(r["scores"]) for r in rows)
    best_ids = [r["id"] for r in rows if math.fsum(r["scores"]) == maximum]
    check.compare(best_ids, sorted(maps), "best_outputs.ids")
    for key, item in maps.items():
        check.compare({"genotype": format(key, "016b"), "grid": genotype(key).tolist()}, item,
                      f"best_outputs.id_{key}")
    for genotype_id in ids:
        row = by_id[genotype_id]
        for i, seed in enumerate(seeds):
            e = evaluate_maze(genotype(genotype_id), seed=seed, config=config, path_target=target, size=size)
            where = f"id_{genotype_id}.seed_{seed}"
            check.expect(row["scores"][i] == e.fitness, where + ".fitness", e.fitness, float(row["scores"][i]))
            check.expect((seed in row["failed"]) == (e.status != "success"), where + ".status", e.status,
                         "failed" if seed in row["failed"] else "success")
            if metrics is not None:
                check.compare([e.regions, e.path], list(metrics[genotype_id][i]), where + ".metrics")
            if genotype_id in maps:
                o = maps[genotype_id]["outputs"][i]
                grid = None if e.wfc.grid is None else e.wfc.grid.tolist()
                check.expect(o["seed"] == seed and o["status"] == e.status and o["fitness"] == e.fitness
                             and o["regions"] == e.regions and o["path"] == e.path and o["grid"] == grid,
                             f"best_outputs.{where}", {"status": e.status, "regions": e.regions, "path": e.path},
                             {key: o[key] for key in ("status", "regions", "path")})
    return len(ids) * len(seeds)


def check_enumeration(folder, sample=200, sample_seed=2026):
    started = perf_counter()
    folder = Path(folder)
    summary_path = folder / "summary.json"
    check = Check()
    rows, ids, evaluations, summary_hash, skip_reason = [], [], 0, None, None
    stage, metric_checks = "summary", {}
    try:
        summary_data = summary_path.read_bytes()
        summary_hash = hashlib.sha256(summary_data).hexdigest()
        summary = parse_json(summary_data)
        validate_summary(summary)
        stage = "scores.csv"
        rows = read_rows(folder / "scores.csv", summary["seeds"])
        named = check_rows(summary, rows, check)
        if named is None:
            skip_reason = "CSV IDs are incomplete, duplicated, out of range or out of order"
        else:
            stage = "best_outputs"
            outputs = parse_json((folder / "best_outputs.json").read_bytes())
            validate_outputs(outputs, summary["seeds"])
            pool = np.setdiff1d(np.arange(*summary["id_range"]), named)
            draw = np.random.default_rng(sample_seed)
            ids = named + sorted(int(i) for i in draw.choice(pool, min(sample, len(pool)), replace=False))
            metrics = None
            if "level_metrics" in summary:
                stage = "metrics.csv"
                metrics = read_metrics(folder / summary["level_metrics"], summary, rows, ids, check)
                metric_checks = {"metric_rows_checked": len(rows), "metric_evaluations_checked": len(rows) * len(summary["seeds"])}
            stage = "python_recheck"
            evaluations = recheck_with_python(summary, rows, outputs, ids, check, metrics)
    except (OSError, UnicodeError, ValueError, KeyError, TypeError, csv.Error, OverflowError, IndexError) as error:
        where = error.path if isinstance(error, InputError) else stage
        skip_reason = f"{where}: {error}"
        check.expect(False, where, "valid complete input", str(error))
        ids, evaluations = [], 0
    return {"passed": check.count == 0, "source": display_path(folder),
            "summary_sha256": summary_hash, "skip_reason": skip_reason,
            "rows_checked": len(rows), "python_genotypes": len(ids), "python_evaluations": evaluations,
            "sample": {"size": sample, "seed": sample_seed, "ids": ids}, "differences_found": check.count,
            "differences": check.differences, "elapsed_seconds": perf_counter() - started,
            "environment": {"python": platform.python_version(), "numpy": np.__version__}, **metric_checks}


def display_path(path):
    path = path.resolve()
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--go", type=Path, required=True, dest="go_dir", help="cmd/enumerate output directory")
    parser.add_argument("--output", type=Path, required=True, help="new directory for report.json")
    parser.add_argument("--sample", type=int, default=200, help="random genotypes regenerated with Python")
    parser.add_argument("--sample-seed", type=int, default=2026)
    args = parser.parse_args(argv)
    if args.sample < 0:
        parser.error("--sample must not be negative")
    args.output.mkdir(parents=True)
    report = check_enumeration(args.go_dir, args.sample, args.sample_seed)
    report["command"] = " ".join(["python -m Python.evaluation.check_enumeration",
                                  *(sys.argv[1:] if argv is None else argv)])
    (args.output / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("passed", "rows_checked", "python_genotypes",
                                                    "python_evaluations", "differences_found")}))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
