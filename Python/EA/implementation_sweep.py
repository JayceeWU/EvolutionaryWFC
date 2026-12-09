"""E42: can untested search details explain the remaining gaps to the paper's curves?

Preregistered in doc/E40-E43-preregistration.md. Candidates keep E17's settings and change one search detail: fitness
caching for unchanged children (A), tournament entrants drawn with replacement (C), both (AC), or random search
carrying its best input with its recorded score (D1) or regenerated (D2). Screening (search seeds 9000-9029) ranks
candidates by the E40 discrepancy D of the paper's curves against each candidate's runs and freezes the best one per
method; confirmation (10000-10099) compares the frozen choices with the default, and frozen elites are regenerated on
WFC seeds 12000-12029.

    python -m Python.EA.implementation_sweep screen --output runs/e42_implementation_sweep
    python -m Python.EA.implementation_sweep confirm --output runs/e42_implementation_sweep \\
        --frozen Python/EA/experiments/e42_implementation_sweep/selection.json
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
import os
from pathlib import Path
import subprocess

import numpy as np

from .curve_consistency import discrepancy, leave_one_out, p_value, percentiles, snap
from .final_quality import Panel, load_source
from .go_final_quality import prefetch_go
from .mutation_sweep import DOMAINS, midrank_contribution
from .paper_analysis import paper_curves, trajectory_metrics
from .reproduce_paper import CONFIG
from .common import read_json, RECORDS, ROOT, stats, write_csv, write_json

SCREEN_SEEDS, CONFIRM_SEEDS, HELDOUT_SEEDS = range(9000, 9030), range(10000, 10100), range(12000, 12030)
SHARD, DRAWS, RNG = 5, 10_000, 2026
ZELDA_PRIMARY, ZELDA_SECONDARY, EARLY = 0.6942, 0.690, 27
# arm: (method, SearchConfig changes, Go flags)
ARMS = {
    "default-ea": ("ea", {}, ()),
    "A": ("ea", {"cache_unchanged": True}, ("-cache-unchanged",)),
    "C": ("ea", {"tournament_replacement": True}, ("-tournament-replacement",)),
    "AC": ("ea", {"cache_unchanged": True, "tournament_replacement": True}, ("-cache-unchanged", "-tournament-replacement")),
    "default-random": ("random", {}, ()),
    "D1": ("random", {"random_keep_best": "cached"}, ("-random-keep-best", "cached")),
    "D2": ("random", {"random_keep_best": "reevaluate"}, ("-random-keep-best", "reevaluate")),
}
CANDIDATES = {"ea": ("A", "C", "AC"), "random": ("D1", "D2")}
DEFAULTS = {"ea": "default-ea", "random": "default-random"}


def config(arm):
    return replace(CONFIG, **ARMS[arm][1])


def run_shard(root, executable, arm, domain, start, stop):
    folder = root / arm / domain / f"seeds{start}_{stop}"
    method = ARMS[arm][0]
    command = [str(executable), "-domain", domain, "-method", method, "-representation", "wfc",
               "-seed-range", f"{start}:{stop}", "-symmetry", "8", "-input-periodic=true", "-output-periodic=false",
               "-genotype-size", "4", "-pattern-size", "2", "-max-steps=-1", *DOMAINS[domain][0], *ARMS[arm][2],
               "-output", str(folder)]
    result = subprocess.run(command, cwd=ROOT / "Go", env=os.environ | {"GOMAXPROCS": "1"},
                            capture_output=True, encoding="utf-8")
    if result.returncode:
        raise ValueError(f"{folder}: Go EA failed: {result.stderr.strip()}")
    return load_source(folder, methods=(method,))[1][method]


def run_panel(root, executable, workers, arms, seeds):
    jobs = [(arm, domain, s, min(s + SHARD, seeds.stop)) for arm in arms for domain in DOMAINS
            for s in range(seeds.start, seeds.stop, SHARD)]
    runs = {(arm, domain): [] for arm in arms for domain in DOMAINS}
    print(f"{root.name}: {len(jobs)} Go shards, {workers} workers", flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(run_shard, root, executable, *job): job for job in jobs}
        for count, future in enumerate(as_completed(futures), 1):
            arm, domain = futures[future][:2]
            runs[arm, domain].extend(future.result())
            if count % 20 == 0 or count == len(jobs):
                print(f"{root.name}: {count}/{len(jobs)} shards", flush=True)
    for group in runs.values():
        group.sort(key=lambda run: run["seed"])
    return runs


def curves(group):
    return np.array([[h["best_so_far"] for h in run["history"]] for run in group])


def papers():
    return {domain: {method: snap(values, domain) for method, values in methods.items()}
            for domain, methods in paper_curves().items()}


def discrepancies(runs, arm, paper):
    method = ARMS[arm][0]
    return {domain: float(discrepancy(percentiles(curves(runs[arm, domain]), paper[domain][method]))) for domain in DOMAINS}


def search_metrics(runs, arm, paper):
    """E36's indicators: Zelda hits by paper generation 27, the paper's Maze endpoint percentile, early-area error."""
    method, out = ARMS[arm][0], {}
    for domain in DOMAINS:
        group = runs[arm, domain]
        rows = [trajectory_metrics([h["best_so_far"] for h in run["history"]]) for run in group]
        published = trajectory_metrics(paper[domain][method])
        out[domain] = {
            "runs": len(group), "wfc_calls": stats([run["evaluations"] for run in group]),
            "terminal": stats([r["terminal"] for r in rows]), "generation_27": stats([r["generation_27"] for r in rows]),
            "paper_terminal_midrank": float(np.mean([midrank_contribution(r["terminal"], paper[domain][method][-1]) for r in rows])),
            "paper_auc_error": abs(float(np.median([r["early_auc"] for r in rows])) - published["early_auc"])}
        if domain == "zelda":
            out[domain].update(hits_06942_by_27=sum(r["generation_27"] >= ZELDA_PRIMARY for r in rows),
                               hits_0690_by_27=sum(r["generation_27"] >= ZELDA_SECONDARY for r in rows))
    return out


def screen(output, executable, workers):
    runs = run_panel(output / "screen", executable, workers, list(ARMS), SCREEN_SEEDS)
    paper = papers()
    d = {arm: discrepancies(runs, arm, paper) for arm in ARMS}
    selection = {"screen_seeds": [SCREEN_SEEDS.start, SCREEN_SEEDS.stop - 1], "discrepancy": d, "candidate": {}}
    for method, names in CANDIDATES.items():
        totals = {arm: sum(d[arm].values()) for arm in (DEFAULTS[method], *names)}
        best = min(names, key=lambda arm: (totals[arm], names.index(arm)))
        selection["candidate"][method] = best if totals[best] < totals[DEFAULTS[method]] else None
        selection[f"S_{method}"] = totals
    selection["metrics"] = {arm: search_metrics(runs, arm, paper) for arm in ARMS}
    write_json(output / "selection.json", selection)
    print(f"E42 screening: frozen EA candidate {selection['candidate']['ea']}, random candidate {selection['candidate']['random']}")
    return selection


def paired_delta(cand, default, paper):
    """ΔS = S(candidate) - S(default) over the two domains, resampling search seeds jointly (paired)."""
    rng = np.random.default_rng(RNG)
    n = len(cand["maze"])
    deltas = np.empty(DRAWS)
    for b in range(DRAWS):
        idx = rng.integers(n, size=n)
        deltas[b] = sum(discrepancy(percentiles(cand[d][idx], paper[d])) - discrepancy(percentiles(default[d][idx], paper[d]))
                        for d in DOMAINS)
    observed = sum(discrepancy(percentiles(cand[d], paper[d])) - discrepancy(percentiles(default[d], paper[d])) for d in DOMAINS)
    return {"delta": float(observed), "upper95": float(np.quantile(deltas, 0.95)), "reduces": bool(np.quantile(deltas, 0.95) < 0)}


def curve_p(pool, paper):
    return p_value(discrepancy(leave_one_out(pool)), discrepancy(percentiles(pool, paper)))


def heldout(runs, scorer, workers):
    panel = Panel(HELDOUT_SEEDS)
    prefetch_go(panel, [(r["domain"], r["best"]["genotype"], r["config"]["wfc"]) for g in runs.values() for r in g], scorer, workers)
    rows, groups = [], {}
    for (arm, domain), group in runs.items():
        qualification = DOMAINS[domain][1]
        group_rows = []
        for run in group:
            q = panel.quality(run["domain"], run["best"]["genotype"], run["config"]["wfc"])
            group_rows.append({"arm": arm, "domain": domain, "method": run["method"], "search_seed": run["seed"],
                               "terminal": run["best"]["fitness"], "final_quality": q["mean"],
                               "generation_success": q["success_rate"],
                               "qualification_rate": q["qualifications"][qualification] / len(HELDOUT_SEEDS)})
        rows.extend(group_rows)
        groups.setdefault(arm, {})[domain] = {"qualification": qualification, **{
            m: stats([r[m] for r in group_rows]) for m in ("final_quality", "generation_success", "qualification_rate")}}
    return rows, groups


def confirm(output, executable, scorer, workers, frozen):
    selection = read_json(frozen)
    arms = [DEFAULTS["ea"], DEFAULTS["random"]] + [c for c in selection["candidate"].values() if c]
    runs = run_panel(output / "confirm", executable, workers, arms, CONFIRM_SEEDS)
    paper = papers()
    decisions = {}
    for method, cand in selection["candidate"].items():
        default = DEFAULTS[method]
        pools = {arm: {d: curves(runs[arm, d]) for d in DOMAINS} for arm in ([default, cand] if cand else [default])}
        entry = {"candidate": cand, "p": {arm: {d: curve_p(pools[arm][d], paper[d][method]) for d in DOMAINS} for arm in pools},
                 "discrepancy": {arm: {d: float(discrepancy(percentiles(pools[arm][d], paper[d][method]))) for d in DOMAINS}
                                 for arm in pools}}
        if cand:
            entry["paired"] = paired_delta({d: pools[cand][d] for d in DOMAINS}, {d: pools[default][d] for d in DOMAINS},
                                           {d: paper[d][method] for d in DOMAINS})
            entry["explains"] = bool(entry["paired"]["reduces"] and all(p >= 0.05 for p in entry["p"][cand].values()))
        decisions[method] = entry
    rows, groups = heldout(runs, scorer, workers)
    summary = {"selection": selection, "confirm_seeds": [CONFIRM_SEEDS.start, CONFIRM_SEEDS.stop - 1],
               "heldout_seeds": [HELDOUT_SEEDS.start, HELDOUT_SEEDS.stop - 1], "decisions": decisions,
               "metrics": {arm: search_metrics(runs, arm, paper) for arm in arms}, "heldout": groups}
    write_csv(output / "confirm_heldout_per_seed.csv", rows)
    write_json(output / "confirm_summary.json", summary)
    print("E42 confirmation:", {m: (e["candidate"], e.get("paired"), e.get("explains")) for m, e in decisions.items()})
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("stage", choices=("screen", "confirm"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--go-ea", type=Path, default=Path(".cache/ea.exe"))
    parser.add_argument("--go-scorer", type=Path, default=Path(".cache/finalquality.exe"))
    parser.add_argument("--frozen", type=Path, default=RECORDS / "e42_implementation_sweep" / "selection.json")
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args(argv)
    executable, output = args.go_ea.resolve(), args.output.resolve()  # Go runs from EWFC/Go
    if args.stage == "screen":
        screen(output, executable, args.workers)
    else:
        confirm(output, executable, args.go_scorer.resolve(), args.workers, args.frozen)


if __name__ == "__main__":
    main()
