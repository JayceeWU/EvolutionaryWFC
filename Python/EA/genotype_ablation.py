"""E30 compares genotype size and WFC pattern size at a matched 1,000-evaluation budget."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import os
from pathlib import Path
import shlex
import subprocess
import sys
from typing import NamedTuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .compare_repeats import bootstrap_mean_difference
from .final_quality import Panel
from .go_final_quality import prefetch_go
from .run_algorithms import PAPER, SEEDS, copy_shards, describe_runs, ensure_shard
from .common import ROOT, RUNS, archive_files, atomic_json, git_state, in_runs, read_json, stats, write_csv, write_json

DOMAINS = ("maze", "zelda")
SYMMETRIES = (1, 8)
SHAPES = (4, 6)
PATTERNS = (2, 3)
PANEL = tuple(range(30, 60))
REPAIR_CAP = 8


class Condition(NamedTuple):
    domain: str
    symmetry: int
    size: int
    pattern: int
    control: bool = False

    @property
    def name(self):
        return f"{self.domain}_s{self.symmetry}_{self.size}x{self.size}_n{self.pattern}" + ("_m2to11" if self.control else "")

    @property
    def methods(self):
        return ("ea",) if self.control else ("ea", "random")

    @property
    def domain_name(self):
        return "maze-path32" if self.domain == "maze" else "zelda-8tiles-enemies1to25-path128"

    @property
    def output(self):
        return RUNS / f"go_e30_{self.name}"

    @property
    def source(self):
        if (self.size, self.pattern) == (4, 2):
            historic = in_runs(PAPER[self.domain, f"wfc_symmetry{self.symmetry}"])
            if (historic / "summary.json").is_file():
                return historic
        return self.output

    def arguments(self, output, start, stop):
        """Go cmd/ea arguments for search seeds start..stop-1."""
        minimum, maximum = (2, 11) if self.control else (1, 5)
        options = {"domain": self.domain, "symmetry": self.symmetry, "genotype-size": self.size,
                   "pattern-size": self.pattern, "min-mutations": minimum, "max-mutations": maximum,
                   "population": 10, "generations": 100,
                   "method": "ea" if self.control else "both", "output": output, "seed-range": f"{start}:{stop}"}
        return [part for key, value in options.items() for part in ("-" + key, str(value))]


def conditions():
    main = [Condition(domain, sym, size, n) for domain in DOMAINS for sym in SYMMETRIES
            for size in SHAPES for n in PATTERNS]
    control = [Condition(domain, sym, 6, n, True) for domain in DOMAINS for sym in SYMMETRIES for n in PATTERNS]
    return main + control


def read_runs(condition, folder):
    """{method: [run.json, ...]} of one E30 search directory, in seed order."""
    return {method: [read_json(folder / method / f"seed_{seed}" / "run.json") for seed in SEEDS]
            for method in condition.methods}


def shard(condition, seeds, scratch, executable):
    """Run one block of seeds; a block already on disk is reused, so an interrupted E30 run resumes."""
    path = scratch / f"{condition.name}_{seeds.start}_{seeds.stop}"

    def run(output):
        command = [str(executable), *condition.arguments(output, seeds.start, seeds.stop)]
        subprocess.run(command, cwd=ROOT / "Go", env=os.environ | {"GOMAXPROCS": "1"}, check=True,
                       capture_output=True, text=True)

    return ensure_shard(path, condition.methods, run)


def publish(condition, shards):
    """Merge the seed blocks and write the completion summary last."""
    output = condition.output
    copy_shards(output, shards, condition.methods)
    summaries = [read_json(s / "summary.json") for s in shards]
    summary = dict(summaries[0], seeds=list(SEEDS), command="python -m Python.EA.genotype_ablation run",
                   shard_commands=[s["command"] for s in summaries])
    summary.pop("elapsed_seconds", None)
    summary["methods"] = {method: describe_runs(rows) for method, rows in read_runs(condition, output).items()}
    atomic_json(output / "summary.json", summary)


def run_searches(executable, workers, domain=None, symmetry=None, size=None):
    targets = [c for c in conditions() if ((domain is None or c.domain == domain)
               and (symmetry is None or c.symmetry == symmetry) and (size is None or c.size == size))]
    scratch = RUNS / "e30_search_shards"
    scratch.mkdir(parents=True, exist_ok=True)
    pending = [c for c in targets if not (c.source / "summary.json").is_file()]
    pending.sort(key=lambda c: (c.domain == "zelda", c.symmetry, c.size, -c.pattern, not c.control), reverse=True)
    print(f"E30: {len(pending)} conditions queued, {workers} Go workers", flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = {c: [pool.submit(shard, c, range(start, start + 3), scratch, executable)
                    for start in range(0, 30, 3)] for c in pending}
        for c, futures in jobs.items():
            publish(c, [f.result() for f in futures])
            print(c.output.relative_to(ROOT), flush=True)


def group_stats(rows):
    result = {metric: stats([r[metric] for r in rows]) for metric in
              ("search_fitness", "quality", "generation_success", "qualified")}
    if rows[0]["domain"] == "zelda":
        results = [cost for row in rows for cost in row["repair_costs"]]
        result["repair_pass_at_8"] = stats([r["repair_pass_at_8"] for r in rows])
        result["repair_cost_conditional"] = {"successful_repairs": len(results), "median": float(np.median(results)),
                                             "p90": float(np.quantile(results, .9))} if results else None
    return result


def contrasts(cells):
    output = []

    def add(kind, a, ma, b, mb):
        metrics = ["quality", "generation_success", "qualified"]
        if a.domain == "zelda":
            metrics.append("repair_pass_at_8")
        left, right = cells[a, ma], cells[b, mb]
        output.append({"comparison": kind, "left": f"{a.name}/{ma}", "right": f"{b.name}/{mb}",
                       "differences": {metric: bootstrap_mean_difference([r[metric] for r in left],
                                                                          [r[metric] for r in right])
                                       for metric in metrics}})

    for c in conditions():
        if c.control:
            add("mutation_control", c, "ea", c._replace(control=False), "ea")
            continue
        add("ea_minus_random", c, "ea", c, "random")
        for method in c.methods:
            if c.pattern == 3:
                add("n3_minus_n2", c, method, c._replace(pattern=2), method)
            if c.size == 6:
                add("6x6_minus_4x4", c, method, c._replace(size=4), method)
    return output


def plot_quality(path, groups):
    image = Image.new("RGB", (1120, 700), "white")
    draw = ImageDraw.Draw(image)
    font, title = ImageFont.load_default(14), ImageFont.load_default(18)
    palette = {"ea": "#1769a5", "random": "#737373", "control": "#268252"}
    for row, domain in enumerate(DOMAINS):
        relevant = [data["quality"] for (condition, _), data in groups.items() if condition.domain == domain]
        lo = min(.9, float(np.floor(10 * min(q["q25"] for q in relevant)) / 10))
        hi = min(1.0, max(lo + .1, float(np.ceil(10 * max(q["q75"] for q in relevant)) / 10)))
        for col, symmetry in enumerate(SYMMETRIES):
            x0, y0, x1, y1 = col * 560 + 62, row * 320 + 48, col * 560 + 530, row * 320 + 258
            draw.text(((x0 + x1) / 2, y0 - 24), f"{domain.title()} · symmetry {symmetry}",
                      fill="black", font=title, anchor="mm")

            def y(value):
                return y1 - (y1 - y0) * (value - lo) / (hi - lo)

            for v in np.arange(lo, hi + 1e-8, .1):
                draw.line((x0, y(v), x1, y(v)), fill="#e6e6e6")
                draw.text((x0 - 7, y(v)), f"{v:.1f}", fill="black", font=font, anchor="rm")
            draw.rectangle((x0, y0, x1, y1), outline="#999999")
            for k, (size, n) in enumerate((s, n) for s in SHAPES for n in PATTERNS):
                x = x0 + (x1 - x0) * (k + .5) / 4
                draw.text((x, y1 + 9), f"{size}x{size} · N={n}", fill="black", font=font, anchor="ma")
                for method, mark in (("ea", "ea"), ("random", "random"), ("ea", "control")):
                    condition = Condition(domain, symmetry, size, n, mark == "control")
                    if (condition, method) not in groups:
                        continue
                    quality = groups[condition, method]["quality"]
                    dx = {"ea": -16, "random": 0, "control": 16}[mark]
                    draw.line((x + dx, y(quality["q25"]), x + dx, y(quality["q75"])), fill=palette[mark], width=2)
                    ym = y(quality["median"])
                    draw.ellipse((x + dx - 4, ym - 4, x + dx + 4, ym + 4), fill=palette[mark])
    for i, (mark, label) in enumerate((("ea", "EA (1-5)"), ("random", "Random"), ("control", "EA control (2-11)"))):
        x = 255 + 210 * i
        draw.line((x, 634, x + 30, 634), fill=palette[mark], width=3)
        draw.text((x + 38, 634), label, fill="black", font=font, anchor="lm")
    draw.text((560, 671), "Median and interquartile range of final elite fitness · WFC seeds 30 to 59",
              fill="black", font=font, anchor="mm")
    image.save(path)


def compare(executable, output, record_dir, workers, command="Python API"):
    name = "e30_genotype_ablation"
    output.mkdir(parents=True)
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    panel, items = Panel(PANEL), []
    sources = {}
    for c in conditions():
        runs = read_runs(c, c.source)
        sources[c] = runs
        items.extend((c.domain_name, r["best"]["genotype"], r["config"]["wfc"])
                     for rows in runs.values() for r in rows)
    prefetch_go(panel, items, executable, workers, repair_cap=REPAIR_CAP)
    cells, groups = {}, {}
    for c, methods in sources.items():
        for method, runs in methods.items():
            rows = []
            for r in runs:
                q = panel.quality(c.domain_name, r["best"]["genotype"], r["config"]["wfc"])
                maze = c.domain == "maze"
                qualified = q["qualifications"]["connected" if maze else "solvable"]
                costs = [] if maze else q["repair"]["costs"]
                rows.append(c._asdict() | {"method": method, "search_seed": r["seed"],
                            "search_fitness": r["best"]["fitness"], "quality": q["mean"],
                            "generation_success": q["success_rate"], "qualified": qualified / len(PANEL),
                            "repair_pass_at_8": None if maze else len(costs) / len(PANEL), "repair_costs": costs})
            cells[c, method], groups[c, method] = rows, group_stats(rows)
    all_rows = [r for rows in cells.values() for r in rows]
    comparisons = contrasts(cells)
    write_csv(output / "per_run.csv", all_rows)
    plot_quality(output / "quality.png", groups)
    summary = {"name": name, "git": git_state(), "output": str(output.relative_to(ROOT)), "command": command,
               "started": started, "finished": datetime.now().astimezone().isoformat(timespec="seconds"),
               "note": "Fixed-budget genotype-size and pattern-size ablations with a mutation-scaling control",
               "search_seeds": list(SEEDS), "generation_seeds": list(PANEL), "repair_cap": REPAIR_CAP,
               "search_runs": len(all_rows), "raw_search_evaluations": 1000 * len(all_rows),
               "unique_elites_evaluated": len(panel.cache),
               "sources": [c._asdict() | {"folder": str(c.source.relative_to(ROOT)), "historical": c.source != c.output}
                           for c in sources],
               "groups": {f"{c.name}/{method}": data for (c, method), data in groups.items()},
               "comparisons": comparisons,
               "policy": {"elite": "selected during search; independent held-out panel, with generation failures zeroed",
                          "qualified": "Maze exactly one floor region; Zelda native static solvability before repair",
                          "repair": "Zelda runs only, at most eight changed cells. Pass denominator includes all generation "
                                    "attempts; conditional repair cost uses only passes, including zero edits.",
                          "inference": "Unpaired percentile bootstrap over search runs (10,000 draws, rng 2026)."}}
    write_json(output / "summary.json", summary)
    archive_files(output, record_dir, name, "summary.json", "per_run.csv", "quality.png")
    print(f"E30 compared {len(all_rows)} searches, {len(panel.cache)} distinct held-out scoring panels")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    execute, report = (modes.add_parser(name) for name in ("run", "compare"))
    execute.add_argument("--go-ea", type=Path, required=True)
    execute.add_argument("--domain", choices=DOMAINS)
    execute.add_argument("--symmetry", type=int, choices=SYMMETRIES)
    execute.add_argument("--size", type=int, choices=SHAPES)
    report.add_argument("--output", type=Path, required=True)
    report.add_argument("--record-dir", type=Path)
    report.add_argument("--go-scorer", type=Path, required=True)
    for cmd in (execute, report):
        cmd.add_argument("--workers", type=int, default=2)
    args = parser.parse_args(argv)
    if args.mode == "run":
        run_searches(args.go_ea.resolve(), args.workers, args.domain, args.symmetry, args.size)
    else:
        compare(args.go_scorer.resolve(), args.output.resolve(), args.record_dir, args.workers,
                shlex.join(["python", "-m", "Python.EA.genotype_ablation",
                            *(sys.argv[1:] if argv is None else argv)]))


if __name__ == "__main__":
    main()
