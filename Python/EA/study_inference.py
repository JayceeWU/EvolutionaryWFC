"""Predeclared E44 audit and the two-test E45–E46 confirmation family."""

import argparse
from pathlib import Path

import numpy as np

from .curve_consistency import holm, p_value
from .common import read_csv, RECORDS, ROOT, write_csv, write_json


BOOTSTRAPS = 10000
PERMUTATIONS = 100000


def series(rows, metric, *, panel=range(30), **filters):
    matching = [row for row in rows if all(row[key] == str(value) for key, value in filters.items())]
    seed_key = "search_seed" if matching and "search_seed" in matching[0] else "group_seed"
    by_seed = {int(row[seed_key]): row for row in matching}
    return np.array([float(by_seed[seed][metric]) for seed in panel])


def boot_means(values, rng):
    return values[rng.integers(0, len(values), size=(BOOTSTRAPS, len(values)))].mean(axis=1)


def audit_test(name, a, b=None, *, margin=0, direction=1):
    rng = np.random.default_rng(2026)
    estimate = a.mean()
    draws = boot_means(a, rng)
    if b is not None:
        estimate -= b.mean()
        draws -= boot_means(b, rng)
    # A completely flat zero observed contrast gives no uncertainty information.
    raw = 1.0 if estimate == 0 and not draws.any() else p_value(direction * (draws - estimate), direction * (estimate - margin))
    return {"comparison": name, "estimate": float(estimate), "direction": "higher" if direction == 1 else "lower",
            "margin": margin, "nominal_ci95": np.quantile(draws, [.025, .975]).tolist(), "p_raw": raw}


def adjust(rows):
    for row, adjusted in zip(rows, holm([row["p_raw"] for row in rows]), strict=True):
        row["p_holm"] = adjusted
    return rows


def audit_e31(rows):
    tests = []
    domains = {"binary-large-v0": (1, 8), "sokoban-v0": (1, 8),
               "loderunnertile-v0": (1,), "smbtile-small-v0": (1,)}
    for domain, symmetries in domains.items():
        for symmetry in symmetries:
            condition = {"problem": domain, "input_size": 4, "symmetry": symmetry}
            label = f"{domain}/sym{symmetry}"
            if domain == "sokoban-v0":
                solved = series(rows, "diagnostic_pass", method="ea", **condition)
                tests.append(audit_test(f"{label}/ea_solved", solved, margin=.10, direction=-1))
            else:
                tests.append(audit_test(f"{label}/ea_minus_random_quality",
                                        series(rows, "quality", method="ea", **condition),
                                        series(rows, "quality", method="random", **condition), margin=.02))
            direction = -1 if domain in {"sokoban-v0", "loderunnertile-v0"} else 1
            tests.append(audit_test(f"{label}/ea_minus_random_pass",
                                    series(rows, "native_pass", method="ea", **condition),
                                    series(rows, "native_pass", method="random", **condition), margin=.05, direction=direction))
    return adjust(tests)


def audit_e32(rows):
    tests = []
    large, small = "binary-large-v0", "binary-v0"
    for symmetry in (1, 8):
        changes = []
        sizes = []
        for method in ("ea", "random"):
            condition = {"representation": "wfc", "symmetry": symmetry, "method": method}
            base = series(rows, "native_pass", problem=large, strategy="k1", **condition)
            changes.append(series(rows, "native_pass", problem=large, strategy="k5", **condition) - base)
            sizes.append(series(rows, "native_pass", problem=small, strategy="k1", **condition) - base)
        tests.append({**audit_test(f"sym{symmetry}/repeat5_gap_change", *changes), "practical_margin": .05})
        tests.append(audit_test(f"sym{symmetry}/size14_gap_change", *sizes))
    return adjust(tests)


def audit_e33(rows):
    raw, top, combined = (series(rows, "entry", group="4/ea", stage=stage) for stage in ("raw", "top4", "combined"))
    return adjust([audit_test("4x4_ea/top_minus_raw_entry", top - raw),
                   audit_test("4x4_ea/combined_minus_top_entry", combined - top)])


def historical(root=RECORDS, *, e31=None, e32=None, e33=None):
    return {"interpretation": "Post-hoc sensitivities on the original panels. Original preregistered decisions stand.",
            "bootstrap_draws": BOOTSTRAPS, "seed": 2026,
            "families": {"E31": audit_e31(read_csv(e31 or root / "e31_benchmark_domains/per_seed.csv")),
                         "E32": audit_e32(read_csv(e32 or root / "e32_binary_search/per_run.csv")),
                         "E33": audit_e33(read_csv(e33 or root / "e33_smb_diagnostic/per_seed.csv"))}}


def paired_rate_test(a, b, exposure_a, exposure_b):
    """Resample paired blocks and swap whole block observations for the directional p value."""
    def rate(count, exposure):
        return count.sum(axis=-1) / exposure.sum(axis=-1)

    a_rate, b_rate = rate(a, exposure_a), rate(b, exposure_b)
    estimate = a_rate - b_rate
    draws = np.random.default_rng(2026).integers(0, len(a), size=(BOOTSTRAPS, len(a)))
    boot = rate(a[draws], exposure_a[draws]) - rate(b[draws], exposure_b[draws])
    raw = 1.0
    if np.any(a != b) or np.any(exposure_a != exposure_b):
        swaps = np.random.default_rng(2045).integers(0, 2, size=(PERMUTATIONS, len(a)), dtype=np.int8).astype(bool)
        null = rate(np.where(swaps, b, a), np.where(swaps, exposure_b, exposure_a)) - rate(
            np.where(swaps, a, b), np.where(swaps, exposure_a, exposure_b))
        raw = p_value(null, estimate)
    return {"estimate": float(estimate), "treatment": float(a_rate), "control": float(b_rate),
            "nominal_ci95": np.quantile(boot, [.025, .975]).tolist(), "p_raw": raw}


def confirmation(maze_path, zelda_path):
    maze = read_csv(maze_path)
    maze_panel = range(13000, 13060)
    maze_count = {strategy: series(maze, "path_32", strategy=strategy, panel=maze_panel)
                  for strategy in ("paper", "strict", "shaped")}
    maze_attempts = {strategy: series(maze, "generation_attempts", strategy=strategy, panel=maze_panel)
                     for strategy in maze_count}
    maze_result = paired_rate_test(maze_count["shaped"], maze_count["paper"], maze_attempts["shaped"], maze_attempts["paper"])
    maze_result.update(comparison="E45/shaped_minus_paper", practical_margin=.01,
                       practical_effect=maze_result["estimate"], unit="strict pass rate difference")
    maze_result["maze_counts"] = {strategy: {"passes": int(count.sum()), "blocks_with_pass": int(np.count_nonzero(count)),
                                           "attempts": int(maze_attempts[strategy].sum()),
                                           "any_pass_upper_95_if_zero": 1 - .05 ** (1 / len(count)) if not count.any() else None}
                                  for strategy, count in maze_count.items()}

    zelda = read_csv(zelda_path)
    zelda_panel = range(27000, 27060)
    zelda_count = [series(zelda, "distinct_qualified", method=m, panel=zelda_panel) for m in ("racing", "single")]
    zelda_time = [series(zelda, "total_seconds", method=m, panel=zelda_panel) for m in ("racing", "single")]
    zelda_result = paired_rate_test(*zelda_count, *zelda_time)
    relative = zelda_result["estimate"] / zelda_result["control"] if zelda_result["control"] else None
    zelda_result.update(comparison="E46/racing_minus_single", practical_margin=.10, practical_effect=relative,
                        unit="distinct statically solvable maps per second")

    tests = adjust([maze_result, zelda_result])
    for row in tests:
        row["passed"] = row["p_holm"] <= .05 and row["practical_effect"] is not None and row["practical_effect"] >= row["practical_margin"]
    return {"interpretation": "Prespecified directional paired block swaps under exchangeability. Intervals are nominal.",
            "bootstrap_draws": BOOTSTRAPS, "bootstrap_seed": 2026, "permutation_draws": PERMUTATIONS,
            "permutation_seed": 2045, "family_alpha": .05, "comparisons": tests}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    audit = modes.add_parser("historical")
    audit.add_argument("--output", type=Path, required=True)
    audit.add_argument("--e31", type=Path, help="E31 per_seed.csv")
    audit.add_argument("--e32", type=Path, help="E32 per_run.csv")
    audit.add_argument("--e33", type=Path, help="E33 repair per_seed.csv")
    confirm = modes.add_parser("confirmation")
    confirm.add_argument("--output", type=Path, required=True)
    confirm.add_argument("--maze", type=Path, required=True)
    confirm.add_argument("--zelda", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if args.mode == "historical":
        if any((args.e31, args.e32, args.e33)) and not all((args.e31, args.e32, args.e33)):
            audit.error("supply --e31, --e32 and --e33 together, or omit all three to use the archive")
        summary = historical(e31=args.e31, e32=args.e32, e33=args.e33)
        rows = [{"family": family, **row, "practical_margin": row.get("practical_margin")}
                for family, tests in summary["families"].items() for row in tests]
    else:
        summary = confirmation(args.maze, args.zelda)
        rows = [{key: value for key, value in row.items() if key != "maze_counts"} for row in summary["comparisons"]]
    output.mkdir(parents=True)
    write_csv(output / "comparisons.csv", rows)
    write_json(output / "summary.json", summary)
    print(f"Wrote {len(rows)} comparisons to {output.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
