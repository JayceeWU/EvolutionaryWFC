"""E40: is each published curve a plausible single run of our implementation?

Preregistered in doc/E40-E43-preregistration.md. For a curve (domain and method) and a pool of our runs with one
WFC setting, u(g) is the mid-rank percentile of the paper's best-so-far reading among the pool at generation g and
D = mean |u(g) - 50| / 50. The null distribution comes from leaving one run out: each run in turn plays the
paper against the others. Domain and four-curve totals add D over curves; their null draws one run per curve.
"""
import argparse
from datetime import datetime
from pathlib import Path
import shlex
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .final_quality import load_source
from .fit_confirmation import stem
from .input_periodic import SOURCES
from .mutation_sweep import DEFAULT, RANDOM
from .paper_comparison import TIE
from .paper_figures import FIGURES, read_curves
from .common import record, RECORDS, ROOT, RUNS, write_csv

NAME = "e40_curve_consistency"
GENERATIONS = 100
SNAP = 0.002  # first-point reading error of the paper's figures
DRAWS, RNG = 200_000, 2040
CURVES = (("maze", "ea"), ("maze", "random"), ("zelda", "ea"), ("zelda", "random"))
E36 = "e36_mutation_sweep/confirm/raw"


def e36_folders(arm, domain):
    """The 20 five-seed chunks of E36's confirmation (search seeds 2000-2099) for one arm and domain."""
    return [f"{E36}/{arm}/{domain}/seeds{s}_{s + 5}" for s in range(2000, 2100, 5)]


def pools():
    """{setting: {(domain, method): [run folders]}} as preregistered; the first folder sets the reference config."""
    out = {}
    for symmetry in (8, 1):
        for label, boundary in (("wrap", "periodic"), ("open", "open")):
            setting = f"sym{symmetry}/{label}"
            out[setting] = {}
            for domain, method in CURVES:
                folders = [SOURCES[domain, symmetry][label == "open"], f"{stem(domain, symmetry, boundary)}_go"]
                if setting == "sym8/wrap":
                    folders += e36_folders(DEFAULT if method == "ea" else RANDOM, domain)
                out[setting][(domain, method)] = folders
    return out


def load_pool(folders, method):
    """(N, 100) best-so-far curves, their search seeds and the first run's search config."""
    runs = [run for folder in folders for run in load_source(RUNS / folder, methods=(method,))[1][method]]
    curves = np.array([[h["best_so_far"] for h in run["history"]] for run in runs])
    return curves, [run["seed"] for run in runs], runs[0]["config"]


def snap(values, domain):
    """Maze best-so-far scores lie on (1 + k/32)/2; readings within SNAP of the grid take the grid value."""
    values = np.asarray(values, dtype=float)
    if domain != "maze":
        return values
    grid = (1 + np.round((2 * values - 1) * 32) / 32) / 2
    return np.where(np.abs(values - grid) <= SNAP, grid, values)


def percentiles(pool, x):
    """Mid-rank percentile of x[g] among pool[:, g] for every generation."""
    below = (pool < x - TIE).sum(axis=0)
    ties = (np.abs(pool - x) <= TIE).sum(axis=0)
    return 100 * (below + ties / 2) / len(pool)


def leave_one_out(pool):
    """(N, 100) percentile profiles of each run among the other N - 1 runs."""
    n = len(pool)
    below = (pool[None, :, :] < pool[:, None, :] - TIE).sum(axis=1)
    ties = (np.abs(pool[None, :, :] - pool[:, None, :]) <= TIE).sum(axis=1) - 1  # minus itself
    return 100 * (below + ties / 2) / (n - 1)


def discrepancy(u):
    return np.abs(np.asarray(u) - 50).mean(axis=-1) / 50


def sup(u):
    return np.abs(np.asarray(u) - 50).max(axis=-1) / 50


def p_value(null, observed):
    null = np.asarray(null)
    return float((1 + np.sum(null >= observed - 1e-12)) / (len(null) + 1))


def holm(ps):
    order = np.argsort(ps)
    adjusted, running = np.empty(len(ps)), 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(ps) - rank) * ps[i]))
        adjusted[i] = running
    return adjusted.tolist()


def analyse(papers, setting_pools):
    """Per-curve, per-domain and four-curve results for one WFC setting."""
    curves, nulls = {}, {}
    for domain, method in CURVES:
        pool, seeds, config = load_pool(setting_pools[(domain, method)], method)
        paper = snap(papers[domain][method], domain)
        u_paper, u_null = percentiles(pool, paper), leave_one_out(pool)
        d_null, s_null = discrepancy(u_null), sup(u_null)
        key = f"{domain}/{method}"
        curves[key] = {"runs": len(pool), "seed_range": [min(seeds), max(seeds)], "wfc": config["wfc"],
                       "D": float(discrepancy(u_paper)), "p": p_value(d_null, discrepancy(u_paper)),
                       "D_null_median": float(np.median(d_null)), "D_null_q95": float(np.quantile(d_null, 0.95)),
                       "sup": float(sup(u_paper)), "p_sup": p_value(s_null, sup(u_paper)),
                       "u_paper": np.round(u_paper, 2).tolist(),
                       "u_band": [np.round(np.quantile(u_null, q, axis=0), 2).tolist() for q in (0.05, 0.5, 0.95)]}
        nulls[key] = d_null
    for key, adjusted in zip(curves, holm([c["p"] for c in curves.values()])):
        curves[key]["p_holm"] = adjusted
    domains = {}
    for domain in ("maze", "zelda"):
        ea, rnd = nulls[f"{domain}/ea"], nulls[f"{domain}/random"]
        observed = curves[f"{domain}/ea"]["D"] + curves[f"{domain}/random"]["D"]
        domains[domain] = {"D": observed, "p": p_value((ea[:, None] + rnd[None, :]).ravel(), observed)}
    rng = np.random.default_rng(RNG)
    total_null = sum(rng.choice(nulls[key], size=DRAWS) for key in curves)
    observed = sum(c["D"] for c in curves.values())
    return {"curves": curves, "domains": domains, "total": {"D": observed, "p": p_value(total_null, observed)}}


def figure(results, path):
    """Paper percentile per generation (thick) against the leave-one-out 5-95% band, main setting."""
    w, h, pad = 520, 250, 46
    image = Image.new("RGB", (2 * w, 2 * h), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(13)
    main = results["sym8/wrap"]["curves"]
    for k, (domain, method) in enumerate(CURVES):
        c = main[f"{domain}/{method}"]
        ox, oy = (k % 2) * w, (k // 2) * h
        sx = lambda g: ox + pad + (w - pad - 14) * g / (GENERATIONS - 1)
        sy = lambda u: oy + h - 34 - (h - 34 - 26) * u / 100
        for u in (0, 50, 100):
            draw.line([(sx(0), sy(u)), (sx(99), sy(u))], fill=(225, 225, 225))
            draw.text((ox + pad - 6, sy(u)), str(u), fill=(90, 90, 90), font=font, anchor="rm")
        low, high = c["u_band"][0], c["u_band"][2]
        draw.polygon([(sx(g), sy(v)) for g, v in enumerate(high)] + [(sx(g), sy(v)) for g, v in reversed(list(enumerate(low)))],
                     fill=(214, 228, 240))
        draw.line([(sx(g), sy(v)) for g, v in enumerate(c["u_paper"])], fill=(31, 119, 180) if method == "ea" else (232, 115, 12), width=3)
        title = f"{domain.title()} {'EA' if method == 'ea' else 'random search'}: D = {c['D']:.3f}, p = {c['p']:.3f} (N = {c['runs']})"
        draw.text((ox + pad, oy + 8), title, fill=(30, 30, 30), font=font)
        draw.text((ox + w / 2, oy + h - 16), "generation (paper numbering)", fill=(90, 90, 90), font=font, anchor="mm")
    draw.text((8, 2 * h - 4), "Percentile of the paper's reading among our runs; band: 5-95% of leave-one-out runs",
              fill=(90, 90, 90), font=font, anchor="ld")
    image.save(path)


def run(output, record_dir, command):
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    papers = {domain: read_curves(RECORDS / FIGURES[figure][0], FIGURES[figure][1])
              for domain, figure in (("maze", "Fig. 2 Maze"), ("zelda", "Fig. 3 Zelda"))}
    results = {setting: analyse(papers, setting_pools) for setting, setting_pools in pools().items()}
    totals = {setting: r["total"]["p"] for setting, r in results.items()}
    predictions = {"P1": all(totals[s] < 0.05 for s in ("sym1/wrap", "sym1/open")),
                   "P2": max(totals, key=totals.get).startswith("sym8")}
    rows = [{"setting": s, "curve": key, **{k: c[k] for k in ("runs", "D", "p", "p_holm", "sup", "p_sup", "D_null_median", "D_null_q95")}}
            for s, r in results.items() for key, c in r["curves"].items()]
    output.mkdir(parents=True)
    write_csv(output / "per_curve.csv", rows)
    figure(results, output / "profiles.png")
    headline = "; ".join(f"{s} total p {p:.4f}" for s, p in totals.items()) + \
        f"; P1 {'holds' if predictions['P1'] else 'fails'}, P2 {'holds' if predictions['P2'] else 'fails'}"
    return record(output, record_dir, NAME, {
        "started": started, "note": "Preregistered curve-level consistency of the paper's curves with our single runs",
        "output": output.resolve().relative_to(ROOT).as_posix(), "preregistration": "doc/E40-E43-preregistration.md",
        "tie": TIE, "snap": SNAP, "draws": DRAWS, "rng": RNG, "headline": headline, "predictions": predictions,
        "results": results}, ("per_curve.csv", "profiles.png"), command)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--record-dir", type=Path)
    args = parser.parse_args()
    summary = run(args.output, args.record_dir, shlex.join(["python", "-m", "Python.EA.curve_consistency", *sys.argv[1:]]))
    print(summary["headline"])


if __name__ == "__main__":
    main()
