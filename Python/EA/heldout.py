"""E16: do the conclusions drawn on generation seeds 0-29 hold on unseen seeds 30-59?

E08/E09, E12 and E15 all measure final quality on the same fixed WFC seeds 0-29. This re-scores the same
search elites (never reselected) on seeds 30-59, compares every conclusion on both panels, and compares
the exhaustive Maze enumerations on both panels (does the panel-0-29 optimum stay best?). Run from EWFC:

    python -m Python.EA.heldout --output runs/e16_heldout_seeds

The default E15 sources are the Go rebuilds runs/go_e13_maze_repeats<k> / go_e14_zelda_repeats<k>, which
match the committed Python E13/E14 records seed by seed.
"""
import argparse
import csv
import json
import shlex
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .compare_repeats import bootstrap_mean_difference
from .final_quality import METHODS, Panel, load_source
from .plot import COLORS, LABELS
from .common import archive_files, git_state, in_runs, read_csv, read_json, RECORDS, ROOT, stats, write_csv, write_json

PANELS = {"a": list(range(30)), "b": list(range(30, 60))}
REPEATS = (2, 5, 10)
CONDITIONS = {  # E12 condition: (domain, default source, enumeration setting or None)
    "Maze periodic": ("maze-path32", "runs/e02_maze_path32", "periodic"),
    "Maze nonperiodic": ("maze-path32", "runs/e03_maze_path32_nonperiodic_input",
                         "nonperiodic"),
    "Zelda": ("zelda-8tiles-enemies1to25-path128", "runs/e04_zelda", None),
}
REPEAT_DOMAINS = {"maze": ("maze-path32", "Maze periodic", "runs/go_e13_maze_repeats"),
                  "zelda": ("zelda-8tiles-enemies1to25-path128", "Zelda", "runs/go_e14_zelda_repeats")}
ENUMERATIONS = {"periodic": ("runs/maze_enumeration_path32_seeds_0_29", "runs/maze_enumeration_path32_seeds_30_59"),
                "nonperiodic": ("runs/maze_enumeration_path32_nonperiodic_seeds_0_29",
                                "runs/maze_enumeration_path32_nonperiodic_seeds_30_59")}
E12_CSV = RECORDS / "e12_representation_comparison" / "per_seed.csv"


def paired_bootstrap(differences, draws=10000, seed=2026):
    """Mean of paired differences with a 95% percentile bootstrap interval over elites."""
    rng = np.random.default_rng(seed)
    d = np.asarray(differences, dtype=float)
    means = rng.choice(d, (draws, len(d))).mean(axis=1)
    return {"difference": float(d.mean()), "ci95": [float(np.quantile(means, .025)), float(np.quantile(means, .975))]}


def average_ranks(values):
    """1-based ranks of ascending values, ties sharing their average rank (as scipy's rankdata)."""
    values = np.asarray(values)
    order = np.argsort(values, kind="mergesort")
    ordered = values[order]
    bounds = np.flatnonzero(np.r_[True, ordered[1:] != ordered[:-1], True])
    ranks = np.empty(len(values))
    for start, end in zip(bounds[:-1], bounds[1:]):
        ranks[order[start:end]] = (start + end - 1) / 2 + 1
    return ranks


def spearman(x, y):
    return float(np.corrcoef(average_ranks(x), average_ranks(y))[0, 1])


def read_enumeration(folder):
    """{"total", "mean"} arrays in id order from an enumeration's scores.csv, plus its WFC config."""
    folder = Path(folder)
    with (folder / "scores.csv").open(encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader)
        total, mean = header.index("total"), header.index("mean")
        rows = [(float(r[total]), float(r[mean])) for r in reader]
    total, mean = (np.array(v) for v in zip(*rows))
    return {"total": total, "mean": mean, "config": read_json(folder / "summary.json")["config"]}


def rank_of(total, index):
    """Competition rank by exact total: 1 + number of inputs with a strictly larger total."""
    return int(np.sum(total > total[index])) + 1


def top(total, n):
    return set(np.lexsort((np.arange(len(total)), -total))[:n].tolist())


def compare_enumerations(a, b):
    """How the panel-A optimum fares on panel B, and how similar the two panel rankings are."""
    n = len(a["total"])
    best_a = np.flatnonzero(a["total"] == a["total"].max())
    best_b = np.flatnonzero(b["total"] == b["total"].max())
    combined = (a["total"] + b["total"]) / (len(PANELS["a"]) + len(PANELS["b"]))
    best_c = np.flatnonzero(combined == combined.max())
    top10_a = sorted(top(a["total"], 10))
    describe = lambda i: {"id": int(i), "genotype": format(int(i), "016b"), "mean_a": float(a["mean"][i]),
                          "mean_b": float(b["mean"][i]), "rank_a": rank_of(a["total"], i), "rank_b": rank_of(b["total"], i),
                          "mean_60": float(combined[i]), "rank_60": rank_of(combined, i)}
    return {"inputs": n, "best_a": [describe(i) for i in best_a], "best_b": [describe(i) for i in best_b],
            "best_60": [describe(i) for i in best_c],
            "spearman_mean_a_vs_b": spearman(a["total"], b["total"]),
            "top_overlap": {str(k): len(top(a["total"], k) & top(b["total"], k)) for k in (10, 20, 100, 1000)},
            "top10_a_mean_on_a": float(np.mean(a["mean"][top10_a])),
            "top10_a_mean_on_b": float(np.mean(b["mean"][top10_a])),
            "quantiles_a": {q: float(np.quantile(a["mean"], float(q))) for q in ("0.5", "0.9", "0.99", "0.999")},
            "quantiles_b": {q: float(np.quantile(b["mean"], float(q))) for q in ("0.5", "0.9", "0.99", "0.999")}}


def maze_id(genotype):
    return int("".join(str(v) for v in np.asarray(genotype).flat), 2)


def elite_rows(experiment, condition, domain, k, runs, panels):
    rows = []
    for method in METHODS:
        for run in runs[method]:
            g, wfc = run["best"]["genotype"], run["config"]["wfc"]
            a, b = (panels[p].quality(domain, g, wfc) for p in ("a", "b"))
            rows.append({"experiment": experiment, "condition": condition, "domain": domain, "k": k,
                         "method": method, "search_seed": run["seed"],
                         "genotype": "".join(str(v) for row in g for v in row), "search_best": run["best"]["fitness"],
                         "mean_a": a["mean"], "mean_b": b["mean"], "std_b": b["std"], "success_rate_b": b["success_rate"],
                         "b_minus_a": b["mean"] - a["mean"]})
    return rows


def heldout(sources, output, *, e12_csv=E12_CSV, record_dir=None, name="e16_heldout_seeds", command="Python API"):
    output = Path(output)
    output.mkdir(parents=True)
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    panels = {p: Panel(seeds) for p, seeds in PANELS.items()}
    rows = []
    for condition, (domain, _, _) in CONDITIONS.items():
        rows += elite_rows("E12", condition, domain, 1, load_source(sources["e12"][condition])[1], panels)
    for d, (domain, condition, _) in REPEAT_DOMAINS.items():
        for k in REPEATS:
            rows += elite_rows("E15", condition, domain, k, load_source(sources["e15"][d][k])[1], panels)

    # Exhaustive Maze tables on both panels.
    enumerations, tables = {}, {}
    for setting, (folder_a, folder_b) in sources["enumeration"].items():
        a, b = read_enumeration(folder_a), read_enumeration(folder_b)
        tables[setting] = (a, b)
        enumerations[setting] = compare_enumerations(a, b)

    # Conclusions on each panel. Direct maps score deterministically, so their final quality is panel-free.
    direct = {}
    for r in read_csv(e12_csv):
        if r["method"].startswith("direct"):
            direct.setdefault((r["condition"], r["method"]), []).append(float(r["final_mean"]))
    pick = lambda **kw: [r for r in rows if all(r[k] == v for k, v in kw.items())]
    e12_summary = {}
    for condition, (_, _, setting) in CONDITIONS.items():
        group = {}
        for p in ("a", "b"):
            ea = [r[f"mean_{p}"] for r in pick(experiment="E12", condition=condition, method="ea")]
            rs = [r[f"mean_{p}"] for r in pick(experiment="E12", condition=condition, method="random")]
            entry = {"wfc_ea": stats(ea), "wfc_random": stats(rs), "ea_minus_random": bootstrap_mean_difference(ea, rs),
                     "direct_ea_minus_wfc_ea": bootstrap_mean_difference(direct[(condition, "direct_ea")], ea)}
            if setting is not None:
                best = float(tables[setting][0 if p == "a" else 1]["mean"].max())
                entry["panel_optimum"] = best
                entry["gap_to_panel_optimum_median"] = {m: float(np.median([best - r[f"mean_{p}"] for r in pick(
                    experiment="E12", condition=condition, method=m)])) for m in METHODS}
            group[f"panel_{p}"] = entry
        group["direct_ea"] = stats(direct[(condition, "direct_ea")])
        group["shift_b_minus_a"] = {m: paired_bootstrap([r["b_minus_a"] for r in pick(
            experiment="E12", condition=condition, method=m)]) for m in METHODS}
        e12_summary[condition] = group
    e15_summary = {}
    for d, (domain, condition, _) in REPEAT_DOMAINS.items():
        base = {m: pick(experiment="E12", condition=condition, method=m) for m in METHODS}
        groups = {}
        for k in REPEATS:
            for m in METHODS:
                subset = pick(experiment="E15", domain=domain, k=k, method=m)
                groups[f"k{k}_{m}"] = {f"panel_{p}": {"final_quality": stats([r[f"mean_{p}"] for r in subset]),
                                                      "vs_k1": bootstrap_mean_difference(
                                                          [r[f"mean_{p}"] for r in subset],
                                                          [r[f"mean_{p}"] for r in base[m]])} for p in ("a", "b")}
                groups[f"k{k}_{m}"]["shift_b_minus_a"] = paired_bootstrap([r["b_minus_a"] for r in subset])
        e15_summary[d] = groups

    write_csv(output / "per_elite.csv", rows)
    plot(output / "heldout.png", rows, tables["periodic"], enumerations["periodic"])
    summary = {"name": name, "command": command, "started": started,
               "finished": datetime.now().astimezone().isoformat(timespec="seconds"), "git": git_state(),
               "note": "Same elites and exhaustive Maze tables on unseen generation seeds 30-59",
               "panels": PANELS, "output": str(output.resolve().relative_to(ROOT)),
               "sources": json.loads(json.dumps(sources, default=lambda p: str(Path(p).resolve().relative_to(ROOT)))),
               "enumeration": enumerations, "e12": e12_summary, "e15": e15_summary,
               "policy": {"selection": "original search elites; never reselected by either panel",
                          "panels": "a = generation seeds 0-29 (E08/E12/E15), b = unseen seeds 30-59",
                          "differences": "between methods: difference of means, unpaired 95% percentile bootstrap; "
                                         "b - a shift: paired over elites; 10,000 draws, rng 2026",
                          "ranks": "enumeration ranks by exact 30-seed total; Spearman on totals with average ties"}}
    write_json(output / "summary.json", summary)
    archive_files(output, record_dir, name, "summary.json", "per_elite.csv", "heldout.png")
    return summary


def plot(path, rows, table, comparison):
    """Left: every Maze input's mean on both panels; right: every WFC elite's final quality on both panels."""
    size, margin = 560, 70
    image = Image.new("RGB", (2 * size, size + 40), "white")
    draw = ImageDraw.Draw(image)
    font, title = ImageFont.load_default(15), ImageFont.load_default(18)

    def frame(ox, lo, hi, heading, xlabel, ylabel):
        x0, y0, x1, y1 = ox + margin, 50, ox + size - 20, size - margin + 30
        sx = lambda v: x0 + (x1 - x0) * (v - lo) / (hi - lo)
        sy = lambda v: y1 - (y1 - y0) * (v - lo) / (hi - lo)
        for t in np.arange(lo, hi + 1e-9, 0.1):
            draw.line((sx(t), y0, sx(t), y1), fill=(235, 235, 235))
            draw.line((x0, sy(t), x1, sy(t)), fill=(235, 235, 235))
            draw.text((sx(t), y1 + 6), f"{t:.1f}", font=font, fill="black", anchor="ma")
            draw.text((x0 - 6, sy(t)), f"{t:.1f}", font=font, fill="black", anchor="rm")
        draw.line((sx(lo), sy(lo), sx(hi), sy(hi)), fill=(150, 150, 150), width=1)
        draw.rectangle((x0, y0, x1, y1), outline="black")
        draw.text(((x0 + x1) / 2, 22), heading, font=title, fill="black", anchor="mm")
        draw.text(((x0 + x1) / 2, y1 + 30), xlabel, font=font, fill="black", anchor="mm")
        label = Image.new("RGB", (300, 20), "white")
        ImageDraw.Draw(label).text((150, 10), ylabel, font=font, fill="black", anchor="mm")
        image.paste(label.rotate(90, expand=True), (ox + 4, int((y0 + y1) / 2) - 150))
        return sx, sy

    a, b = table
    sx, sy = frame(0, 0.0, 0.9, "Maze inputs, wrapped (65,536)", "mean on seeds 0-29", "mean on seeds 30-59")
    for x, y in zip(a["mean"], b["mean"]):
        draw.point((sx(x), sy(y)), fill=(170, 170, 170))
    for best, color, text in ((comparison["best_a"][0], (214, 39, 40), "best on 0-29"),
                              (comparison["best_b"][0], (31, 119, 180), "best on 30-59")):
        x, y = sx(best["mean_a"]), sy(best["mean_b"])
        draw.ellipse((x - 5, y - 5, x + 5, y + 5), outline=color, width=3)
        draw.text((x - 8, y), f"{best['id']} ({text})", font=font, fill=color, anchor="rm")
    sx, sy = frame(size, 0.2, 0.8, "Search elites (E12, E15)", "final quality on seeds 0-29",
                   "final quality on seeds 30-59")
    for r in rows:
        x, y, color = sx(r["mean_a"]), sy(r["mean_b"]), COLORS[r["method"]]
        if r["domain"].startswith("maze"):
            draw.ellipse((x - 3, y - 3, x + 3, y + 3), outline=color, width=1)
        else:
            draw.rectangle((x - 3, y - 3, x + 3, y + 3), outline=color, width=1)
    lx = size + margin + 10
    for k, (text, method, shape) in enumerate((("Maze EA", "ea", "o"), ("Maze random", "random", "o"),
                                               ("Zelda EA", "ea", "s"), ("Zelda random", "random", "s"))):
        y = 62 + 18 * k
        (draw.ellipse if shape == "o" else draw.rectangle)((lx, y - 4, lx + 8, y + 4), outline=COLORS[method], width=2)
        draw.text((lx + 14, y), text, font=font, fill="black", anchor="lm")
    draw.text((image.width / 2, size + 22), "Grey line: equal on both panels. Elites are never reselected; "
              f"{LABELS['ea']} and {LABELS['random']} elites from 30 search seeds each.", font=font,
              fill="black", anchor="mm")
    image.save(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for condition, (_, default, _) in CONDITIONS.items():
        parser.add_argument("--" + condition.lower().replace(" ", "-"), type=Path, default=in_runs(default),
                            help=f"complete E12 WFC source for {condition} (default {default})")
    for d, (_, _, prefix) in REPEAT_DOMAINS.items():
        parser.add_argument(f"--{d}-repeats-prefix", type=Path, default=in_runs(prefix),
                            help=f"E13/E14 sources are <prefix><k> for k = 2, 5, 10 (default {prefix}<k>)")
    for setting, (default_a, default_b) in ENUMERATIONS.items():
        parser.add_argument(f"--enumeration-{setting}", nargs=2, type=Path, metavar=("SEEDS_0_29", "SEEDS_30_59"),
                            default=(in_runs(default_a), in_runs(default_b)))
    parser.add_argument("--e12-csv", type=Path, default=E12_CSV, help="E12 per-seed results for the direct-map baseline")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--record-dir", type=Path)
    parser.add_argument("--name", default="e16_heldout_seeds")
    args = parser.parse_args(argv)
    sources = {"e12": {c: getattr(args, c.lower().replace(" ", "_")) for c in CONDITIONS},
               "e15": {d: {k: Path(f"{getattr(args, d + '_repeats_prefix')}{k}") for k in REPEATS}
                       for d in REPEAT_DOMAINS},
               "enumeration": {s: tuple(getattr(args, f"enumeration_{s}")) for s in ENUMERATIONS}}
    summary = heldout(sources, args.output, e12_csv=args.e12_csv, record_dir=args.record_dir, name=args.name,
                      command=shlex.join(["python", "-m", "Python.EA.heldout",
                                          *(sys.argv[1:] if argv is None else argv)]))
    print(json.dumps({c: {p: {m: round(g[f"panel_{p}"][f"wfc_{m}"]["median"], 4) for m in METHODS}
                          for p in ("a", "b")} for c, g in summary["e12"].items()}, indent=2))


if __name__ == "__main__":
    main()
