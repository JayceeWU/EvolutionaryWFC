"""E41: the paper's claims across the tested settings (a synthesis of earlier experiments).

Preregistered criteria in doc/E40-E43-preregistration.md. Settings with held-out records: symmetry 1 and 8 with
either input boundary (E34), output wrap (E28), and E36's confirmation with the default and frozen mutation rules
(search seeds 2000-2099, held-out seeds 3000-3029). E05/E06 enter claim 1 through their search endpoints only.
"""
import argparse
from datetime import datetime
from pathlib import Path
import shlex
import sys

import numpy as np

from .compare_repeats import bootstrap_mean_difference
from .common import read_csv, read_json, record, RECORDS, ROOT, write_csv
from .mutation_sweep import DEFAULT, RANDOM


NAME = "e41_robustness"
DRAWS, RNG = 10_000, 2026
E36 = ROOT / "runs" / "e36_mutation_sweep" / "confirm"


def settings(source_dir, e36_dir):
    """{label: {(domain, method): [{seed, terminal, heldout, qualification}]}} for every held-out setting."""
    out = {}
    for r in read_csv(source_dir / "e34_input_periodic" / "per_seed.csv"):
        label = f"symmetry {r['symmetry']}, input {'wraps' if r['input_periodic'] == 'True' else 'does not wrap'}"
        out.setdefault(label, {}).setdefault((r["domain"], r["method"]), []).append(row(r))
    for r in read_csv(source_dir / "e28_output_periodic" / "per_seed.csv"):
        if r["output_periodic"] == "True":
            label = f"symmetry {r['symmetry']}, output wraps"
            out.setdefault(label, {}).setdefault((r["domain"], r["method"]), []).append(row(r))
    candidate = read_json(e36_dir / "summary.json")["selection"]["candidate"]
    arm_labels = {DEFAULT: "symmetry 8, new seeds (E36 default)"}
    if candidate:
        arm_labels[candidate] = "symmetry 8, E36 frozen rule"
    terminal = {(r["arm"], r["domain"], r["search_seed"]): float(r["terminal"])
                for r in read_csv(e36_dir / "per_seed.csv")}
    for r in read_csv(e36_dir / "heldout_per_seed.csv"):
        r = dict(r, terminal=terminal[(r["arm"], r["domain"], r["search_seed"])])
        labels = arm_labels.values() if r["arm"] == RANDOM else (arm_labels[r["arm"]],)
        for label in labels:
            out.setdefault(label, {}).setdefault((r["domain"], r["method"]), []).append(row(r))
    for groups in out.values():
        for runs in groups.values():
            runs.sort(key=lambda x: x["seed"])
    return out


def row(r):
    return {"seed": int(r["search_seed"]), "terminal": float(r["terminal"]), "heldout": float(r["final_quality"]),
            "qualification": float(r["qualification_rate"])}


def values(runs, key):
    return np.array([r[key] for r in runs])


def mean_ci(x):
    rng = np.random.default_rng(RNG)
    means = rng.choice(x, (DRAWS, len(x))).mean(axis=1)
    return {"mean": float(np.mean(x)), "ci95": [float(np.quantile(means, .025)), float(np.quantile(means, .975))]}


def advantage_gap(groups):
    """Maze advantage minus Zelda advantage: EA - random paired by search seed within a domain, domains resampled
    independently."""
    adv = {}
    for d in ("maze", "zelda"):
        ea, rnd = groups[(d, "ea")], groups[(d, "random")]
        adv[d] = values(ea, "heldout") - values(rnd, "heldout")
    rng = np.random.default_rng(RNG)
    diffs = (rng.choice(adv["maze"], (DRAWS, len(adv["maze"]))).mean(axis=1)
             - rng.choice(adv["zelda"], (DRAWS, len(adv["zelda"]))).mean(axis=1))
    return {"difference": float(adv["maze"].mean() - adv["zelda"].mean()),
            "ci95": [float(np.quantile(diffs, .025)), float(np.quantile(diffs, .975))]}


def claims_for(groups):
    out = {}
    for d in ("maze", "zelda"):
        diff = bootstrap_mean_difference(values(groups[(d, "ea")], "heldout"), values(groups[(d, "random")], "heldout"))
        out[f"1/{d}"] = {**diff, "holds": diff["ci95"][0] > 0}
    gap = advantage_gap(groups)
    out["2"] = {**gap, "direction": gap["difference"] > 0, "holds": gap["ci95"][0] > 0}
    ea_rate, rnd_rate = values(groups[("maze", "ea")], "qualification"), values(groups[("maze", "random")], "qualification")
    diff = bootstrap_mean_difference(ea_rate, rnd_rate)
    out["3"] = {"ea_single_region": float(ea_rate.mean()), **diff, "better_than_random": diff["ci95"][0] > 0,
                "consistent": float(ea_rate.mean()) >= 0.9}
    for d in ("maze", "zelda"):
        for method in ("ea", "random"):
            over = mean_ci(values(groups[(d, method)], "terminal") - values(groups[(d, method)], "heldout"))
            out[f"5/{d}/{method}"] = {**over, "holds": over["ci95"][0] > 0}
    solvable = values(groups[("zelda", "ea")], "qualification")
    out["6"] = {"ea_static_solvable": float(solvable.mean()), "holds": float(solvable.mean()) <= 0.05}
    return out


def evaluations(source_dir):
    """Claim 8: racing minus single evaluation in E27, Maze, held-out seeds 30-59."""
    rows = read_csv(source_dir / "e27_adaptive_reevaluation" / "per_seed.csv")
    out = {}
    for sym in ("1", "8"):
        get = lambda s: np.array([float(r["final_quality"]) for r in rows
                                  if r["domain"] == "maze" and r["symmetry"] == sym and r["strategy"] == s])
        diff = bootstrap_mean_difference(get("racing"), get("k1"))
        out[f"symmetry {sym}"] = {**diff, "holds": diff["ci95"][0] > 0}
    return out


def placement(source_dir):
    """Claim 9: static solvability of EA elites' levels after placing the entities (E20)."""
    rows = read_csv(source_dir / "e20_zelda_global_processing" / "per_exemplar.csv")
    out = {}
    for sym in ("1", "8"):
        rates = [float(r["processed_solvable"]) for r in rows if r["pipeline"] == "placement" and r["group"] == "E" and r["symmetry"] == sym]
        out[f"symmetry {sym}"] = {"ea_solvable": float(np.mean(rates)), "elites": len(rates), "holds": float(np.mean(rates)) >= 0.9}
    return out


def zelda_variants(source_dir):
    """Claim 1 for the Zelda scoring variants that only kept search curves (symmetry 1, input wraps)."""
    out = {}
    for name, label in (("e05_zelda_enemies15to25", "Zelda enemies 15-25 (E05)"), ("e06_zelda_6tiles", "Zelda 6 tiles (E06)")):
        s = read_json(source_dir / name / "summary.json")
        med = {m: float(np.median(list(s["methods"][m]["per_seed_final_best"].values()))) for m in ("ea", "random")}
        out[label] = {"ea_median": med["ea"], "random_median": med["random"], "holds": med["ea"] > med["random"]}
    return out


def run(output, record_dir, command, *, source_dir=RECORDS, e36_dir=E36):
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    table = {label: claims_for(groups) for label, groups in settings(source_dir, e36_dir).items()}
    extra = {"8": evaluations(source_dir), "9": placement(source_dir), "1/zelda_search_only": zelda_variants(source_dir)}
    rows = []
    for label, claims in table.items():
        for claim, result in claims.items():
            rows.append({"setting": label, "claim": claim, **{k: v for k, v in result.items() if not isinstance(v, (list, dict))},
                         **({"ci_low": result["ci95"][0], "ci_high": result["ci95"][1]} if "ci95" in result else {})})
    output.mkdir(parents=True)
    write_csv(output / "claims.csv", rows)
    holds = lambda key, field="holds": [table[s][key][field] for s in table]
    robust = {"1/maze": all(holds("1/maze")), "1/zelda": all(holds("1/zelda")), "2_direction": all(holds("2", "direction")),
              "2_holds": all(holds("2")), "3_better": all(holds("3", "better_than_random")), "3_consistent": any(holds("3", "consistent")),
              "5/maze/random": all(holds("5/maze/random")), "5/zelda/random": all(holds("5/zelda/random")),
              "5/maze/ea": all(holds("5/maze/ea")), "6": all(holds("6")),
              "8": all(v["holds"] for v in extra["8"].values()), "9": all(v["holds"] for v in extra["9"].values()),
              "1/zelda_search_only": all(v["holds"] for v in extra["1/zelda_search_only"].values())}
    headline = "robust across tested settings: " + ", ".join(k for k, v in robust.items() if v) + \
        " | not robust: " + ", ".join(k for k, v in robust.items() if not v)
    return record(output, record_dir, NAME, {
        "started": started, "note": "The paper's claims across tested WFC and search settings (synthesis)",
        "output": output.resolve().relative_to(ROOT).as_posix(), "preregistration": "doc/E40-E43-preregistration.md",
        "headline": headline, "robust": robust, "settings": table, "single_setting_claims": extra}, ("claims.csv",), command)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--record-dir", type=Path)
    parser.add_argument("--source-dir", type=Path, default=RECORDS,
                        help="root of the E05, E06, E20, E27, E28 and E34 results")
    parser.add_argument("--e36-dir", type=Path, default=E36, help="E36 confirmation directory")
    args = parser.parse_args()
    summary = run(args.output, args.record_dir, shlex.join(["python", "-m", "Python.EA.robustness", *sys.argv[1:]]),
                  source_dir=args.source_dir, e36_dir=args.e36_dir)
    print(summary["headline"])


if __name__ == "__main__":
    main()
