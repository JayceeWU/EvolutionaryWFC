"""E29: exact Maze rank transfer and per-generation qualification across output sizes.

Run after the checkpointed `Go/cmd/enumerate -metrics` jobs:

    python -m Python.EA.exhaustive_size --tables runs/e29_exhaustive --output runs/e29_maze_cross_size
"""
import argparse
import csv
import json
import math
import shlex
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .heldout import rank_of, read_enumeration, spearman, top
from .landscape import SETTINGS
from .common import archive_files, git_state, in_runs, read_json, ROOT, write_csv, write_json

SIZES, SYMMETRIES, STARTS = (8, 16, 32), (1, 8), (0, 30)
PANEL_SEEDS = 30
TOP_K = (10, 20, 100, 1000)


def table_name(size, symmetry, start):
    return f"size{size}_sym{symmetry}_seeds{start}_{start + PANEL_SEEDS - 1}"


def metrics_summary(file, size, seeds=PANEL_SEEDS):
    """Count the outcomes of one metrics.csv over all its generations (`seeds` per genotype)."""
    area = size * size
    cutoffs = (area // 4, 3 * area // 8, area // 2)
    path_counts = np.zeros(area, dtype=np.int64)
    connected_paths = np.zeros(area, dtype=np.int64)
    with file.open(encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream)
        next(reader)
        count = 0
        for fields in reader:
            for regions, length in zip(fields[1::2], fields[2::2]):
                if not regions:  # failed generation
                    continue
                length = int(length)
                path_counts[length] += 1
                if regions == "1":
                    connected_paths[length] += 1
            count += 1
    denominator = count * seeds
    successes, connected = int(path_counts.sum()), int(connected_paths.sum())
    if successes:
        lengths = np.repeat(np.arange(area), path_counts)
        quantiles = {q: float(np.quantile(lengths, float(q))) for q in ("0.5", "0.9", "0.99", "1")}
    else:
        quantiles = None
    return {"generations": denominator, "successes": successes, "connected": connected,
            "failure_rate": (denominator - successes) / denominator, "connected_rate": connected / denominator,
            "path_quantiles_success": quantiles,
            "thresholds": {str(length): {"path_rate": int(path_counts[length:].sum()) / denominator,
                                         "connected_and_path_rate": int(connected_paths[length:].sum()) / denominator}
                           for length in cutoffs}}


def load_table(tables_path, size, symmetry, start):
    folder = tables_path / table_name(size, symmetry, start)
    summary = read_json(folder / "summary.json")
    counts = metrics_summary(folder / "metrics.csv", size)
    evidence = {"source": str(folder.relative_to(ROOT)),
                "checkpoint": summary.get("checkpoint"), "timing": summary["timing"],
                "target": summary["path_target"], "best_mean": summary["best"]["mean"],
                "best_ids": [record["id"] for record in summary["best"]["genotypes"]],
                "best_path": str((folder / "best_outputs.json").relative_to(ROOT)), "metrics": counts}
    return read_enumeration(folder), evidence


def cross_rankings(tables):
    rankings, transfers = {}, []
    for symmetry in SYMMETRIES:
        for start, size in ((0, 32), (30, 16), (30, 32)):
            base = tables[8, symmetry, start]["total"]
            current = tables[size, symmetry, start]["total"]
            key = f"sym{symmetry}/seeds{start}-{start + PANEL_SEEDS - 1}/8-vs-{size}"
            rankings[key] = {"spearman": spearman(base, current),
                             "top_k_overlap": {str(k): len(top(base, k) & top(current, k)) for k in TOP_K}}
        for src, dst in ((8, 32), (32, 8)):
            train = tables[src, symmetry, 0]["total"]
            src_test, dst_test = (tables[size, symmetry, 30]["total"] for size in (src, dst))
            for i in np.flatnonzero(train == train.max()):
                transfers.append({"symmetry": symmetry, "source_size": src, "target_size": dst, "id": int(i),
                                  "genotype": format(int(i), "016b"), "train_source_mean": float(train[i] / PANEL_SEEDS),
                                  "test_source_mean": float(src_test[i] / PANEL_SEEDS),
                                  "test_source_rank": rank_of(src_test, i),
                                  "test_target_mean": float(dst_test[i] / PANEL_SEEDS),
                                  "test_target_rank": rank_of(dst_test, i)})
    return rankings, transfers


def plot(path, evidence):
    image = Image.new("RGB", (1060, 420), "white")
    draw = ImageDraw.Draw(image)
    font, title = ImageFont.load_default(16), ImageFont.load_default(19)
    palette = {1: (31, 119, 180), 8: (189, 81, 25)}
    measurements = (("One walkable region", lambda e: e["metrics"]["connected_rate"]),
                    ("One region and half-area path", lambda e: e["metrics"]["thresholds"][str(e["target"])]
                                                              ["connected_and_path_rate"]))
    for panel, (label, measure) in enumerate(measurements):
        x0, x1, y0, y1 = 62 + 530 * panel, 500 + 530 * panel, 57, 322
        observed = [measure(evidence[table_name(size, symmetry, 30)]) for size in SIZES for symmetry in SYMMETRIES]
        upper = max(observed)
        unit = 10 ** math.floor(math.log10(upper)) if upper > 0 else 0.001
        ymax = min(1, math.ceil(2 * upper / unit) * unit / 2) if upper > 0 else unit
        sx = lambda size: x0 + 42 + SIZES.index(size) * (x1 - x0 - 84) / 2
        sy = lambda y: y1 - (y / ymax) * (y1 - y0)
        draw.text(((x0 + x1) / 2, 26), label, font=title, anchor="mm", fill="black")
        for y in np.linspace(0, ymax, 5):
            draw.line((x0, sy(y), x1, sy(y)), fill=(224, 227, 231))
            draw.text((x0 - 9, sy(y)), f"{100*y:.3g}%", font=font, anchor="rm", fill="black")
        for size in SIZES:
            draw.text((sx(size), y1 + 13), f"{size} x {size}", font=font, anchor="mt", fill="black")
        for symmetry, color in palette.items():
            points = [(sx(s), sy(measure(evidence[table_name(s, symmetry, 30)]))) for s in SIZES]
            draw.line(points, fill=color, width=3)
            for x, y in points:
                draw.ellipse((x - 4, y - 4, x + 4, y + 4), fill=color)
        if upper == 0:
            draw.text(((x0 + x1) / 2, (y0 + y1) / 2), "No maps met this condition", font=font,
                      anchor="mm", fill="black")
    for i, (symmetry, color) in enumerate(palette.items()):
        x, y = 232 + 130 * i, 382
        draw.line((x, y, x + 18, y), fill=color, width=3)
        draw.text((x + 23, y), f"symmetry {symmetry}", font=font, anchor="lm", fill="black")
    draw.text((610, 382), "Held-out generation seeds 30-59", font=font, anchor="lm", fill="black")
    image.save(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tables", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--record-dir", type=Path)
    args = parser.parse_args(argv)
    tables_path, output = args.tables.resolve(), args.output.resolve()
    output.mkdir(parents=True)
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    tables, evidence, training_8 = {}, {}, {}
    for symmetry in SYMMETRIES:
        source = in_runs(SETTINGS[symmetry][0])
        tables[8, symmetry, 0] = read_enumeration(source)
        training_8[str(symmetry)] = {"source": source.relative_to(ROOT).as_posix()}
    for size in SIZES:
        for symmetry in SYMMETRIES:
            for start in STARTS if size == 32 else (30,):
                name = table_name(size, symmetry, start)
                table, measurements = load_table(tables_path, size, symmetry, start)
                tables[size, symmetry, start] = table
                evidence[name] = measurements
    rank, transfer = cross_rankings(tables)
    summary = {"started": started, "finished": datetime.now().astimezone().isoformat(timespec="seconds"),
               "command": shlex.join(["python", "-m", "Python.EA.exhaustive_size", *(sys.argv[1:] if argv is None else argv)]),
               "git": git_state(), "conditions": evidence, "existing_8x8_training": training_8,
               "rankings": rank, "transfers": transfer,
               "policy": {"qualification": "all generations in denominators; failures have no region/path data",
                          "rank": "Spearman with average ranks for ties; top-k chooses IDs ascending among ties; transfers use competition rank",
                          "transfer": "all tied optima chosen on source-size seeds 0-29; test on seeds 30-59 at both sizes",
                          "path": "pinned Benchmark 4-neighbour longest-path heuristic; thresholds are 1/4, 3/8, and 1/2 of area"}}
    write_json(output / "summary.json", summary)
    write_csv(output / "optimum_transfer.csv", transfer)
    plot(output / "qualification.png", evidence)
    archive_files(output, args.record_dir, "e29_maze_exhaustive_cross_size",
                  "summary.json", "optimum_transfer.csv", "qualification.png")
    print(json.dumps({"experiment": str(output.relative_to(ROOT)), "new_tables": len(evidence),
                      "generations": sum(e["metrics"]["generations"] for e in evidence.values()),
                      "transfers": len(transfer)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
