"""E33: replay the E31 SMB panel and evaluate two preregistered static repairs."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import csv
from functools import lru_cache
import json
from math import floor
from pathlib import Path
from unittest.mock import patch

import numpy as np
from pcg_benchmark.probs.smbtile import problem as native
from PIL import Image, ImageDraw, ImageFont

from Python.WFC import Config
from .benchmark_domains import FINAL_SEEDS, SEARCH_SEEDS, GoGenerator, Job, environment
from .global_replay import paired_difference
from .common import read_json, ROOT, stats, write_csv, write_json


PROBLEM = "smbtile-small-v0"
SHAPE = (16, 50)
DEFAULT_SOURCE = ROOT / "runs/e31_benchmark_domains"
GROUPS = ((0, "ea"), (4, "ea"), (4, "random"), (6, "ea"), (6, "random"))
GATES = ("empty", "pipes", "noise", "enemies")
SPLIT = ("empty", "pipes", "top_noise", "lower_noise", "enemies")


@lru_cache(maxsize=1)
def noise_limits():
    limits = environment(PROBLEM)._problem._hnoise  # the same pinned values used by native info()
    width = SHAPE[1]
    rates = np.where(limits > 0, np.maximum(limits, 2 / (width - 1)), 0)
    possible = np.arange(width) / (width - 1)
    return rates, np.count_nonzero(possible <= rates[:, None], axis=1) - 1


def inspect_level(level):
    """Run pinned quality once, retaining the native gate values and the actual simulator result."""
    runs = []
    original = native.runLevel

    def capture(*args, **kwargs):
        result = original(*args, **kwargs)
        runs.append(result)
        return result

    with patch.object(native, "runLevel", capture):
        passed, quality, info = environment(PROBLEM).quality(np.asarray(level, dtype=int))
    noise = np.asarray(info["noise"], dtype=float)
    transitions = np.count_nonzero(level[:, 1:] != level[:, :-1], axis=1)
    _, count_limits = noise_limits()
    empty, pipes, enemies = float(info["empty"]), int(info["tube"]), float(info["fenemies"])
    gates = {"empty": empty > .5, "pipes": pipes == 0, "noise": noise.sum() == 0, "enemies": enemies < .1,
             "top_noise": noise[:4].sum() == 0, "lower_noise": noise[4:].sum() == 0}
    details = {"quality": float(quality), "native_pass": bool(passed), "empty_fraction": empty,
               "odd_pipe_runs": pipes, "noise_excess": float(noise.sum()), "floating_enemy_fraction": enemies,
               "top_transitions": int(transitions[:4].sum()),
               "simulator_entered": bool(runs), "completion": float(info["complete"]), "jumps": int(info["jumps"]),
               **{f"noise_row_{i}": float(value) for i, value in enumerate(noise)},
               **{f"transitions_row_{i}": int(value) for i, value in enumerate(transitions)},
               **{f"limit_row_{i}": int(value) for i, value in enumerate(count_limits)},
               **{f"pass_{k}": bool(v) for k, v in gates.items()}}
    if runs:
        result = runs[0]
        events = result.getAgentEvents()
        world = result._world  # the pinned engine exposes dimensions and fallback XY on its world
        x, y = (events[-1].getMarioX(), events[-1].getMarioY()) if events else (world.mario.x, world.mario.y)
        status = result.getGameStatus().name
        details.update(simulator_status=status, remaining_game_ms=result.getRemainingTime(),
                       final_x_pixels=float(x), final_y_pixels=float(y), map_x=float(x / 16 - 3),
                       map_y=float(y / 16), fell_below_level=status == "LOSE" and y > world.level.height + 32)
    return details


def e31_inputs(source):
    """(elite genotype, held-out level keys) for every archived E31 SMB search."""
    tasks = []
    for size, method in GROUPS:
        for seed in SEARCH_SEEDS:
            job = Job(PROBLEM, method, size, int(bool(size)), seed)
            item = read_json(source / "checkpoints" / f"{job.key}.json")
            keys = [{"input_size": size, "method": method, "search_seed": seed, "generation_seed": gen}
                    for gen in (FINAL_SEEDS if size else (None,))]
            tasks.append((item["search"]["best"]["genotype"], keys))
    return tasks


def replay_batch(tasks, executable):
    rows, maps = [], []
    with GoGenerator(executable) as generate:
        for sample, keys in tasks:
            exemplar = np.asarray(sample)
            for key in keys:
                if key["generation_seed"] is None:
                    level, status = exemplar, "success"
                else:
                    result = generate(exemplar, output_shape=SHAPE, seed=key["generation_seed"], config=Config())
                    level, status = result.grid, result.status
                metrics = (inspect_level(level) if status == "success" else
                           {"quality": 0.0, "native_pass": False})
                rows.append(key | {"status": status} | metrics)
                maps.append(np.asarray(level, dtype=np.uint8) if level is not None else np.zeros(SHAPE, dtype=np.uint8))
    return rows, np.asarray(maps)


def group_rows(rows):
    return {f"{size}/{method}": [r for r in rows if (r["input_size"], r["method"]) == (size, method)]
            for size, method in GROUPS}


def gate_counts(rows, gates):
    fails, isolated, patterns = Counter(), Counter(), Counter()
    for row in rows:
        failed = [gate for gate in gates if not row[f"pass_{gate}"]]
        fails.update(failed)
        if len(failed) == 1:
            isolated.update(failed)
        patterns["+".join(failed) or "none"] += 1
    return {"failures": {g: fails[g] for g in gates}, "only_failed": {g: isolated[g] for g in gates},
            "joint_failure_counts": dict(sorted(patterns.items()))}


def describe(rows):
    groups = {}
    for label, batch in group_rows(rows).items():
        generated = [r for r in batch if r["status"] == "success"]
        entered = [r for r in generated if r["simulator_entered"]]
        terminal = {}
        for status in sorted({r["simulator_status"] for r in entered}):
            same = [r for r in entered if r["simulator_status"] == status]
            sites = Counter((floor(r["map_y"]), floor(r["map_x"])) for r in same)
            terminal[status] = {"count": len(same), "map_x": stats([r["map_x"] for r in same]),
                                "map_y": stats([r["map_y"] for r in same]),
                                "remaining_game_ms": stats([r["remaining_game_ms"] for r in same]),
                                "most_common_cells": [{"row": y, "col": x, "count": n} for (y, x), n in sites.most_common(5)]}
        groups[label] = {"attempts": len(batch), "generated": len(generated),
                         "generation_status": dict(Counter(r["status"] for r in batch)),
                         "mean_quality": float(np.mean([r["quality"] for r in batch])),
                         "native_passes": sum(r["native_pass"] for r in batch),
                         "native_gates": gate_counts(generated, GATES), "split_noise_gates": gate_counts(generated, SPLIT),
                         "simulator_entries": len(entered), "completions": sum(r["completion"] >= 1 for r in entered),
                         "simulator_status": dict(Counter(r["simulator_status"] for r in entered)),
                         "completion_distribution_on_entry": stats([r["completion"] for r in entered]) if entered else None,
                         "terminal_sites_by_status": terminal,
                         "falls": sum(r["fell_below_level"] for r in entered)}
    return groups


def constraint_trigger(groups):
    primary = groups["4/ea"]
    isolated = primary["split_noise_gates"]["only_failed"]
    highest_other = max(v for g, v in isolated.items() if g != "top_noise")
    top = isolated["top_noise"]
    return {"launch": top >= 45 and top > highest_other, "top_only": top, "highest_other": highest_other,
            "minimum_top_only": 45, "primary_attempts": primary["attempts"], "isolated_counts": isolated}


PALETTE = ("#eef3f7", "#795542", "#9b6d52", "#c17139", "#e4af48", "#458063", "#cb951c", "#78548d",
           "#245b8d", "#ad4347")


def draw_level(draw, level, x0, y0, scale):
    for y, tiles in enumerate(level):
        for x, tile in enumerate(tiles):
            draw.rectangle((x0 + x * scale, y0 + y * scale, x0 + (x + 1) * scale - 1,
                            y0 + (y + 1) * scale - 1), fill=PALETTE[tile])
    draw.rectangle((x0, y0, x0 + SHAPE[1] * scale - 1, y0 + SHAPE[0] * scale - 1), outline="#8394a0")


def draw_endpoint(draw, row, x0, y0, scale):
    x, y = row["map_x"], row["map_y"]
    on_map = endpoint_on_map(row)
    if on_map:
        px, py = x0 + x * scale, y0 + y * scale
        draw.ellipse((px - 4, py - 4, px + 4, py + 4), fill="#e95048", outline="white", width=1)
    where = "Endpoint" if on_map else "Endpoint outside map"
    return f"{where} ({x:.2f}, {y:.2f})"


def endpoint_on_map(row):
    return 0 <= row["map_x"] < SHAPE[1] and 0 <= row["map_y"] < SHAPE[0]


def choose_examples(rows):
    choices = (("4x4 EA · Top-only blocker", lambda r: r["input_size"] == 4 and r["method"] == "ea"
                and not r["pass_top_noise"] and all(r[f"pass_{g}"] for g in SPLIT if g != "top_noise")),
               ("4x4 EA · Fell", lambda r: r["input_size"] == 4 and r.get("fell_below_level")),
               ("4x4 EA · Won", lambda r: r["input_size"] == 4 and r.get("simulator_status") == "WIN"),
               ("4x4 EA · Timed out", lambda r: r["input_size"] == 4 and r.get("simulator_status") == "TIME_OUT"),
               ("6x6 EA · Fell", lambda r: r["input_size"] == 6 and r.get("fell_below_level")),
               ("4x4 random · Typical", lambda r: r["input_size"] == 4 and r["method"] == "random"),
               ("Direct EA · Typical", lambda r: not r["input_size"]))
    selected = []
    for label, test in choices:
        eligible = [(i, r) for i, r in enumerate(rows) if r["status"] == "success" and test(r)]
        if eligible:
            median = np.median([r["quality"] for _, r in eligible])
            i, _ = min(eligible, key=lambda item: abs(item[1]["quality"] - median))
            selected.append((label, i))
    return selected


def plot_examples(path, examples, rows, maps):
    width, height, scale = 580, 205, 10
    image = Image.new("RGB", (2 * width, ((len(examples) + 1) // 2) * height + 40), "white")
    draw = ImageDraw.Draw(image)
    title, text = ImageFont.load_default(17), ImageFont.load_default(13)
    for i, (label, index) in enumerate(examples):
        row, level = rows[index], maps[index]
        ox, oy = (i % 2) * width + 40, (i // 2) * height + 33
        desc = f"search {row['search_seed']}" + (f" / WFC {row['generation_seed']}" if row['input_size'] else "")
        draw.text((ox, oy - 23), f"{label}  ({desc})", fill="#18242d", font=title)
        draw_level(draw, level, ox, oy, scale)
        if "map_x" in row:
            detail = f"{draw_endpoint(draw, row, ox, oy, scale)} · completion {row['completion']:.3f}"
        else:
            detail = "Failed gates · " + ", ".join(g for g in GATES if not row[f"pass_{g}"])
        draw.text((ox, oy + 165), detail, fill="#344650", font=text)
    for i, (color, label) in enumerate(zip(PALETTE, ("air", "ground", "solid", "brick", "block", "pipe", "coin",
                                                   "Goomba", "Koopa", "Spiny"), strict=True)):
        x = 40 + i * 107
        draw.rectangle((x, image.height - 26, x + 12, image.height - 14), fill=color, outline="#8796a1")
        draw.text((x + 17, image.height - 20), label, fill="#344650", font=text, anchor="lm")
    image.save(path)


def build_baseline(source, output, executable, workers):
    tasks = e31_inputs(source)
    if workers == 1:
        results = [replay_batch(tasks, executable)]
    else:
        # Give each process one Go stream and an isolated native simulator.
        stride = (len(tasks) + workers - 1) // workers
        batches = [tasks[i:i + stride] for i in range(0, len(tasks), stride)]
        with ProcessPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(replay_batch, batches, [executable] * len(batches)))
    rows = [r for batch, _ in results for r in batch]
    maps = np.concatenate([levels for _, levels in results])
    groups = describe(rows)
    rates, counts = noise_limits()
    summary = {"source": source.relative_to(ROOT).as_posix(), "groups": groups,
               "constraint_trigger": constraint_trigger(groups), "gate_counts_denominator": "generated maps only",
               "row_transition_rate_limits": rates.tolist(), "row_transition_count_limits": counts.tolist()}
    target = output / "baseline"
    target.mkdir(parents=True)
    write_csv(target / "per_level.csv", rows)
    np.savez_compressed(target / "maps.npz", levels=maps)
    write_json(target / "summary.json", summary)
    plot_examples(target / "map_examples.png", choose_examples(rows), rows, maps)
    print(f"E33 replayed {len(rows)} E31 levels")
    return summary


def clear_top(level):
    cleared = level.copy()
    cleared[:4] = 0
    return cleared


def fix_pipes_and_enemies(level):
    """After clearing the top, remove one tile per odd pipe run and all native floating enemies."""
    fixed = level.copy()
    for row in fixed:
        edges = np.flatnonzero(np.diff(np.r_[False, row == 5, False])).reshape(-1, 2)
        for start, end in edges:
            if (end - start) % 2:
                row[end - 1] = 0
    unsupported = np.ones(fixed.shape, dtype=bool)
    unsupported[:-1] = ~np.isin(fixed[1:], (1, 2, 3, 4, 5))
    fixed[(fixed >= 7) & unsupported] = 0
    return fixed


@lru_cache(maxsize=1024)
def inspect_encoded_level(encoded):
    return inspect_level(np.frombuffer(encoded, dtype=np.uint8).reshape(SHAPE))


def apply_repairs(rows, maps):
    conditions = {"top4": ([], []), "combined": ([], [])}
    for raw, level in zip(rows, maps, strict=True):
        generated = raw["status"] == "success"
        top4 = clear_top(level) if generated else level
        for condition, repaired in (("top4", top4),
                                    ("combined", fix_pipes_and_enemies(top4) if generated else level)):
            new_rows, new_maps = conditions[condition]
            if generated:
                metric = inspect_encoded_level(repaired.tobytes())
                keys = {name: raw[name] for name in ("input_size", "method", "search_seed", "generation_seed", "status")}
                edits = int(np.count_nonzero(repaired != level))
                new_rows.append(keys | metric | {"edits": edits})
            else:
                new_rows.append(raw | {"edits": None})
            new_maps.append(repaired)
    return {k: (rs, np.asarray(levels)) for k, (rs, levels) in conditions.items()}


def read_diagnostic_rows(path):
    rows = []
    integers = {"input_size", "search_seed", "generation_seed", "top_transitions", "odd_pipe_runs", "jumps",
                "remaining_game_ms", "edits"}
    booleans = {"native_pass", "simulator_entered", "fell_below_level"}
    strings = {"stage", "method", "status", "simulator_status"}
    with path.open(newline="", encoding="utf-8") as stream:
        for raw in csv.DictReader(stream):
            row = {"generation_seed": None}
            for k, value in raw.items():
                if value == "":
                    continue
                if k in integers or k.startswith(("transitions_row_", "limit_row_")):
                    row[k] = int(value)
                elif k in strings:
                    row[k] = value
                elif k in booleans or k.startswith("pass_"):
                    row[k] = value == "True"
                else:
                    row[k] = float(value)
            row.setdefault("edits", 0 if row["status"] == "success" else None)
            rows.append(row)
    return rows


def read_baseline(output):
    baseline = output / "baseline"
    rows = read_diagnostic_rows(baseline / "per_level.csv")
    with np.load(baseline / "maps.npz", allow_pickle=False) as data:
        maps = data["levels"]
    return rows, maps, read_json(baseline / "summary.json")


def repair_batches(rows, maps, workers):
    if workers == 1:
        return apply_repairs(rows, maps)
    stride = (len(rows) + workers - 1) // workers
    slices = [slice(i, i + stride) for i in range(0, len(rows), stride)]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        batches = list(pool.map(apply_repairs, [rows[s] for s in slices], [maps[s] for s in slices]))
    return {stage: ([r for result in batches for r in result[stage][0]],
                    np.concatenate([result[stage][1] for result in batches])) for stage in ("top4", "combined")}


def metric_values(row):
    return {"entry": bool(row.get("simulator_entered")), "completion": row.get("completion", 0) >= 1,
            "native_pass": row["native_pass"], "quality": row["quality"]}


def repair_stats(panels):
    by_stage = {stage: group_rows(rows) for stage, rows in panels.items()}
    per_seed, estimates, contrasts = [], {}, {}
    stats_by_seed = {}
    for stage, groups in by_stage.items():
        estimates[stage] = describe(panels[stage])
        for label, rows in groups.items():
            group = estimates[stage][label]
            group["entry_rate"] = group["simulator_entries"] / len(rows)
            group["completion_rate"] = group["completions"] / len(rows)
            edits = [r["edits"] for r in rows if r["edits"] is not None]
            group["edits"] = {"mean": float(np.mean(edits)), "median": float(np.median(edits)),
                              "q90": float(np.quantile(edits, .9))}
            group["edited_maps"] = sum(n > 0 for n in edits)
            for seed in SEARCH_SEEDS:
                batch = [r for r in rows if r["search_seed"] == seed]
                samples = [metric_values(r) for r in batch]
                record = {"stage": stage, "group": label, "search_seed": seed, "attempts": len(batch),
                          **{metric: float(np.mean([r[metric] for r in samples])) for metric in samples[0]},
                          "mean_edits_on_generated": float(np.mean(changes)) if (changes := [
                              r["edits"] for r in batch if r["edits"] is not None]) else None}
                per_seed.append(record)
                stats_by_seed.setdefault((stage, label), []).append(record)
    for stage, reference in (("top4", "raw"), ("combined", "raw"), ("combined", "top4")):
        compared = {}
        for label in by_stage[stage]:
            a, b = stats_by_seed[stage, label], stats_by_seed[reference, label]
            whole = [(metric_values(after), metric_values(before)) for after, before in
                     zip(by_stage[stage][label], by_stage[reference][label], strict=True)]
            transitions = {metric: {"gained": sum(p[metric] and not q[metric] for p, q in whole),
                                    "lost": sum(q[metric] and not p[metric] for p, q in whole)}
                           for metric in ("entry", "completion", "native_pass")}
            compared[label] = {"paired_difference": {metric: paired_difference(
                [r[metric] for r in a], [r[metric] for r in b]) for metric in ("entry", "completion", "native_pass", "quality")},
                               "map_transitions": transitions}
        contrasts[f"{stage}_minus_{reference}"] = compared
    return estimates, per_seed, contrasts


def plot_repair_examples(path, rows, maps):
    primary = [i for i, row in enumerate(rows["raw"]) if row["input_size"] == 4 and row["method"] == "ea"
               and row["status"] == "success"]
    selected = []
    for label, test in (("Entered after clearing the top", lambda i: not rows["raw"][i]["simulator_entered"]
                         and rows["top4"][i]["simulator_entered"]),
                        ("Entered after the combined edits", lambda i: not rows["top4"][i]["simulator_entered"]
                         and rows["combined"][i]["simulator_entered"]),
                        ("Lower rows still block the simulator", lambda i: not rows["combined"][i]["pass_lower_noise"])):
        eligible = [i for i in primary if test(i)]
        if eligible:
            median = np.median([rows["raw"][i]["quality"] for i in eligible])
            selected.append((label, min(eligible, key=lambda i: abs(rows["raw"][i]["quality"] - median))))
    timed_out = [i for i in primary if rows["combined"][i].get("simulator_status") == "TIME_OUT"
                 and endpoint_on_map(rows["combined"][i])]
    if timed_out:
        selected.append(("Timeout within the map", max(timed_out, key=lambda i: rows["combined"][i]["completion"])))
    width, height, scale = 440, 215, 8
    image = Image.new("RGB", (3 * width, height * len(selected) + 42), "white")
    draw = ImageDraw.Draw(image)
    title, font = ImageFont.load_default(17), ImageFont.load_default(13)
    for j, (label, i) in enumerate(selected):
        y = j * height + 26
        raw = rows["raw"][i]
        draw.text((20, y), f"{label} · search {raw['search_seed']} / WFC {raw['generation_seed']}", fill="#18242d", font=title)
        for k, (stage, tab) in enumerate((("raw", "Original"), ("top4", "Top four cleared"), ("combined", "Combined repair"))):
            x = k * width + 20
            row = rows[stage][i]
            draw_level(draw, maps[stage][i], x, y + 44, scale)
            for yy, xx in np.argwhere(maps[stage][i] != maps["raw"][i]):
                dx, dy = x + xx * scale, y + 44 + yy * scale
                draw.rectangle((dx + 1, dy + 1, dx + scale - 2, dy + scale - 2), outline="#bb287d")
            draw.text((x, y + 22), f"{tab} · {row['edits']} edits", fill="#344650", font=font)
            if row["simulator_entered"]:
                text = f"Simulator {row['simulator_status'].lower()} · completion {row['completion']:.3f}"
                draw.text((x, y + 192), draw_endpoint(draw, row, x, y + 44, scale), fill="#344650", font=font)
            else:
                text = "Failed gates · " + ", ".join(g for g in GATES if not row[f"pass_{g}"])
            draw.text((x, y + 174), text, fill="#344650", font=font)
    draw.text((20, image.height - 20), "Magenta outlines mark edited cells. The red dot marks an endpoint on the map.",
              fill="#344650", font=font)
    image.save(path)


def build_repair(output, workers):
    rows, maps, baseline = read_baseline(output)
    results = {"raw": (rows, maps)} | repair_batches(rows, maps, workers)
    by_stage = {stage: batch for stage, (batch, _) in results.items()}
    estimates, per_seed, contrasts = repair_stats(by_stage)
    summary = {"groups": estimates, "contrasts": contrasts, "constraint_trigger": baseline["constraint_trigger"],
               "confidence_intervals": "Paired 95% percentile bootstrap over search elites, 10,000 draws, RNG 2026",
               "edit_cost": "Final different cells from raw; statistics use generated maps only"}
    dest = output / "repair"
    dest.mkdir()
    write_csv(dest / "per_level.csv", [{"stage": stage} | row for stage, batch in by_stage.items() for row in batch])
    write_csv(dest / "per_seed.csv", per_seed)
    write_json(dest / "summary.json", summary)
    plot_repair_examples(dest / "repair_examples.png", by_stage, {k: m for k, (_, m) in results.items()})
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--go-generator", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--repair", action="store_true", help="apply the static repairs to the saved baseline maps")
    args = parser.parse_args()
    output, source = args.output.resolve(), args.source.resolve()
    if not args.repair and args.go_generator is None:
        parser.error("baseline replay requires --go-generator")
    summary = (build_repair(output, args.workers) if args.repair else
               build_baseline(source, output, args.go_generator.resolve(), args.workers))
    if args.repair:
        print(json.dumps({stage: {label: {m: group[m] for m in ("entry_rate", "completion_rate")}
                                  for label, group in groups.items()} for stage, groups in summary["groups"].items()}, indent=2))
    else:
        print(json.dumps(summary["constraint_trigger"], indent=2))


if __name__ == "__main__":
    main()
